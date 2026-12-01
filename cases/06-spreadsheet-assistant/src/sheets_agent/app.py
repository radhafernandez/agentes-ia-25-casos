"""Definición del caso 6 para los runtimes.

Almacenamiento:
  workbooks/inbox/<archivo>.xlsx|csv             libros cargados por el usuario (nunca se modifican)
  workbooks/outputs/<archivo>/<ts>/              resultado.xlsx (copia con hojas nuevas), plan.json, respuesta.json
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import PurePosixPath

from agentkit import prompts
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import pipeline
from .engine import profile, read_workbook
from .render import output_workbook

AGENT_NAME = "spreadsheet-agent"
DESCRIPTION = "Analiza hojas de cálculo con planes verificables, escribe fórmulas validadas y genera tablas y gráficos."
APPROVAL_REQUIRED: set[str] = set()
INSTRUCTIONS = prompts.load(__file__, "chat")
_KEY = re.compile(r"^workbooks/inbox/[\w .()\-]{1,120}\.(xlsx|csv)$")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_session: dict = {}


def _key(key: str) -> str:
    if not _KEY.match(key or "") or ".." in key:
        raise ValueError("key debe ser workbooks/inbox/<archivo>.xlsx o .csv")
    return key


def _base(key: str) -> str:
    return f"workbooks/outputs/{PurePosixPath(key).stem}/{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}"


def run_profile(payload: dict, store: BlobStore | None = None) -> dict:
    """Perfila las hojas del libro (tipos, nulos, rangos) sin enviar datos completos al modelo."""
    store = store or get_store()
    key = _key(payload["key"])
    return {"key": key, "sheets": [p.model_dump() for p in profile(read_workbook(store.get(key), key))]}


def run_analyze(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Responde una pregunta sobre el libro: el modelo planifica, el código calcula y la respuesta se verifica contra el resultado."""
    store = store or get_store()
    key = _key(payload["key"])
    data = store.get(key)
    out = pipeline.analyze(data, key, payload["question"], llm or get_provider())
    base = _base(key)
    wb = output_workbook(None if key.endswith(".csv") else data, out["plan"], out["result"], out["answer"], payload["question"], out["sheets"])
    uri = store.put(f"{base}/resultado.xlsx", wb, XLSX)
    store.put(f"{base}/plan.json", out["plan"].model_dump_json(indent=2).encode(), "application/json")
    store.put(f"{base}/respuesta.json", out["answer"].model_dump_json(indent=2).encode(), "application/json")
    _session["key"] = key
    return {"answer": out["answer"].answer, "caveats": out["answer"].caveats, "rows": len(out["result"]),
            "preview": json.loads(out["result"].head(10).to_json(orient="records", date_format="iso", force_ascii=False)),
            "workbook": uri, "verified": not out["unsupported"], "retries": out["retries"]}


def run_formula(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Propone y valida una fórmula de Excel para la hoja indicada; si pasa la validación, entrega el libro con la fórmula."""
    store = store or get_store()
    key = _key(payload["key"])
    out = pipeline.formula(store.get(key), key, payload["sheet"], payload["question"], llm or get_provider())
    res = {"formula": out["formula"].formula, "target_cell": out["formula"].target_cell, "explanation": out["formula"].explanation,
           "problems": out["problems"], "workbook": None}
    if out["workbook"]:
        res["workbook"] = store.put(f"{_base(key)}/formula.xlsx", out["workbook"], XLSX)
    return res


# ------------------------------------------------------------------ herramientas
def list_workbooks() -> str:
    """Libros disponibles en workbooks/inbox/."""
    return json.dumps([k for k in get_store().list("workbooks/inbox/") if k.endswith((".xlsx", ".csv"))], ensure_ascii=False)


def open_workbook(key: str) -> str:
    """Abre un libro y devuelve su perfil (hojas, columnas, tipos, nulos, problemas de calidad). No devuelve todos los datos.

    Args:
        key: ruta, ej. workbooks/inbox/ventas.xlsx
    """
    _session["key"] = _key(key)
    return json.dumps(run_profile({"key": key}), ensure_ascii=False, default=str)


def ask_data(question: str, key: str = "") -> str:
    """Responde una pregunta sobre el libro con un plan verificable; genera una hoja de resultado y, si aplica, un gráfico.

    Args:
        question: pregunta en lenguaje natural (ej. 'ventas por región en 2025 con gráfico de barras').
        key: libro a usar; vacío para el último abierto.
    """
    key = key or _session.get("key", "")
    if not key:
        return "Primero abra un libro con open_workbook."
    return json.dumps(run_analyze({"key": key, "question": question}), ensure_ascii=False, default=str)


def write_formula(sheet: str, request: str, key: str = "") -> str:
    """Escribe una fórmula de Excel validada en una copia del libro.

    Args:
        sheet: hoja destino.
        request: qué debe calcular (ej. 'margen por fila en la primera columna libre').
        key: libro; vacío para el último abierto.
    """
    key = key or _session.get("key", "")
    if not key:
        return "Primero abra un libro con open_workbook."
    return json.dumps(run_formula({"key": key, "sheet": sheet, "question": request}), ensure_ascii=False)


TOOLS = [list_workbooks, open_workbook, ask_data, write_formula]
ADK_TOOLS = TOOLS
ACTIONS = {"profile": run_profile, "analyze": run_analyze, "formula": run_formula}


def prepare_session(payload: dict) -> None:
    if payload.get("key"):
        _session["key"] = _key(payload["key"])
