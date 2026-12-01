"""Herramientas del agente, como funciones Python simples.

Las mismas funciones se registran en los tres frameworks:
  - Strands (AWS):           Agent(tools=[...]) con el decorador @tool de strands
  - ADK (Google):            LlmAgent(tools=[...]) acepta funciones con docstring y tipos
  - Agent Framework (Azure): Agent(tools=[...]) acepta funciones o @tool de agent_framework
Por eso se escriben sin dependencias de framework, con tipos y docstrings claros.
"""

from __future__ import annotations

import json
import os
from contextvars import ContextVar

from agentkit.search import BM25Index

from .metrics import compute_all, metrics_table_markdown
from .schemas import ExtractedFinancials

# Índice del deal activo. Se fija por solicitud para aislar deals entre sí.
_active_index: ContextVar[BM25Index | None] = ContextVar("active_index", default=None)


def set_active_index(index: BM25Index) -> None:
    _active_index.set(index)


def search_data_room(query: str, top_k: int = 5) -> str:
    """Busca en los documentos del data room del deal activo.

    Args:
        query: términos de búsqueda en español o inglés.
        top_k: número máximo de fragmentos (1 a 10).

    Returns:
        JSON con una lista de fragmentos {doc_id, page, text}.
    """
    index = _active_index.get()
    if index is None:
        return json.dumps({"error": "No hay data room cargado para esta sesión."})
    hits = index.search(query, k=max(1, min(int(top_k), 10)))
    return json.dumps([{"doc_id": h.doc_id, "page": h.page, "text": h.text[:1500]} for h in hits], ensure_ascii=False)


def compute_metrics(financials_json: str) -> str:
    """Calcula métricas financieras (crecimiento, márgenes, conversión de caja, apalancamiento).

    Args:
        financials_json: JSON con el esquema ExtractedFinancials.

    Returns:
        Tabla en Markdown con las métricas por periodo.
    """
    fin = ExtractedFinancials.model_validate_json(financials_json)
    return metrics_table_markdown(compute_all(fin))


def market_data(query: str) -> str:
    """Consulta el proveedor de datos de mercado configurado (servidor MCP licenciado por la firma).

    Args:
        query: pregunta concreta, ej. "múltiplos EV/EBITDA de distribuidoras de alimentos en el Caribe 2025".

    Returns:
        JSON con resultados y fuente, o un aviso si el proveedor no está configurado.
    """
    url = os.getenv("MARKET_MCP_URL")
    tool = os.getenv("MARKET_MCP_TOOL", "search")
    if not url:
        return json.dumps({"configured": False, "message": "Proveedor de mercado no configurado (MARKET_MCP_URL)."})
    return _call_mcp_tool(url, tool, {"query": query})


def _call_mcp_tool(url: str, tool: str, arguments: dict) -> str:
    """Invoca una herramienta de un servidor MCP por HTTP (streamable HTTP) con token OAuth opcional."""
    import asyncio

    from mcp import ClientSession
    from mcp.client.streamable_http import streamablehttp_client

    from agentkit.secrets import get_secret

    headers = {}
    token = get_secret("MARKET_MCP_TOKEN", required=False)  # MARKET_MCP_TOKEN_SECRET_ID en la nube; la variable, solo en local
    if token:
        headers["Authorization"] = f"Bearer {token}"

    async def _run() -> str:
        async with streamablehttp_client(url, headers=headers) as (read, write, _), ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool(tool, arguments)
            return "\n".join(getattr(c, "text", "") for c in result.content)

    return asyncio.run(_run())


ALL_TOOLS = [search_data_room, compute_metrics, market_data]
