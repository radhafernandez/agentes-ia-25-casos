"""Runtime Azure: Microsoft Agent Framework con Foundry, servido como hosted agent.

El contenedor expone la Responses API (ResponsesHostServer) en el puerto 8088, que es el
contrato de los hosted agents de Foundry Agent Service. La identidad administrada del
contenedor autentica contra el proyecto de Foundry y el almacenamiento.

Ejecución local:  az login && python -m memo_agent.runtimes.azure_foundry
"""

from __future__ import annotations

from agent_framework import Agent, tool
from agent_framework.foundry import FoundryChatClient, ResponsesHostServer
from azure.identity import DefaultAzureCredential

from agentkit.config import get_settings
from agentkit.telemetry import setup

from .. import service
from ..pipeline import load_prompt
from ..tools import compute_metrics, market_data, search_data_room

setup("investment-memo-azure")
_settings = get_settings()


@tool(approval_mode="never_require")
def open_deal(deal_id: str) -> str:
    """Carga el data room del deal indicado (carpeta deals/<deal_id>/dataroom del contenedor)."""
    return f"Data room cargado: {len(service.open_deal(deal_id))} documentos."


@tool(approval_mode="never_require")
def generate_memo(deal_id: str, company: str, thesis: str) -> dict:
    """Genera el borrador del memo de inversión con citas, pendiente de aprobación del analista."""
    return service.generate_memo(deal_id, company, thesis)


def build_agent() -> Agent:
    _settings.require("foundry_endpoint", "model_id")
    client = FoundryChatClient(
        project_endpoint=_settings.foundry_endpoint,
        model=_settings.model_id,
        credential=DefaultAzureCredential(),
    )
    return Agent(
        client=client,
        name="investment-memo-agent",
        instructions=load_prompt("analyst_chat").replace("{deal_id}", "indicado por el usuario (llame primero a open_deal)"),
        tools=[open_deal, tool(search_data_room), tool(compute_metrics), tool(market_data), generate_memo],
    )


if __name__ == "__main__":
    ResponsesHostServer(agent=build_agent()).run(port=8088)
