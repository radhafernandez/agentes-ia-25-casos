"""Orquestación del caso 11 y contrato para runtimes, gateway web y evaluación.

Almacenamiento:
  support/kb/*.md|txt|pdf            centro de ayuda publicado
  support/backend/*.json             datos de demostración (sin BACKEND_URL)
  support/sessions/<fecha>/<id>.json conversaciones (PII enmascarada)
  support/handoff/<id>.json          traspasos pendientes con resumen para el agente humano
  support/reports/<fecha>.xlsx       contención, traspasos, temas sin respuesta, CSAT
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.request
import uuid
from datetime import UTC, datetime

from agentkit import prompts
from agentkit.config import get_settings
from agentkit.documents import load_any
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import bot
from .backend import get_backend
from .schemas import Session

AGENT_NAME = "support-agent"
DESCRIPTION = "Chatbot de atención al cliente: centro de ayuda con fuentes, pedidos y casos del cliente autenticado y traspaso a humano."
APPROVAL_REQUIRED: set[str] = set()
INSTRUCTIONS = prompts.load(__file__, "chat")
_SID = re.compile(r"^[a-f0-9-]{8,64}$")
_cache: dict = {}


def kb(store: BlobStore):
    if _cache.get("kb") is not None and time.time() - _cache["at"] < 600:
        return _cache["kb"]
    docs = [load_any(k, store.get(k)) for k in store.list("support/kb/") if k.lower().endswith((".md", ".txt", ".pdf"))]
    _cache.update(kb=docs, at=time.time())
    return docs


def _session_key(sid: str, day: str) -> str:
    return f"support/sessions/{day}/{sid}.json"


def load_session(store: BlobStore, sid: str | None, customer_id: str | None) -> tuple[Session, str]:
    if sid:
        if not _SID.match(sid):
            raise ValueError("session_id inválido")
        for key in store.list("support/sessions/"):
            if key.endswith(f"/{sid}.json"):
                s = Session.model_validate_json(store.get(key))
                if s.customer_id and customer_id and s.customer_id != customer_id:
                    raise PermissionError("La sesión pertenece a otro cliente")
                s.customer_id = s.customer_id or customer_id
                return s, key
    s = Session(id=str(uuid.uuid4()), customer_id=customer_id)
    return s, _session_key(s.id, f"{datetime.now(UTC):%Y-%m-%d}")


def _notify(url: str, payload: dict) -> None:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10):
        pass


def chat(payload: dict, store: BlobStore | None = None, llm=None, backend=None) -> dict:
    """payload: {session_id?, message, customer_id?}. customer_id debe venir de un token verificado por el gateway, nunca del texto."""
    store = store or get_store()
    message = (payload.get("message") or "").strip()[:2000]
    if not message:
        raise ValueError("mensaje vacío")
    s, key = load_session(store, payload.get("session_id"), payload.get("customer_id"))
    reply, summary = bot.respond(s, message, kb(store), backend or get_backend(store), llm or get_provider(), get_settings().fast_model_id)
    store.put(key, s.model_dump_json(indent=2).encode(), "application/json")
    if summary:
        item = {"session_id": s.id, "customer_id": s.customer_id, "reason": reply.handoff_reason, "language": s.language,
                **summary.model_dump(), "created_at": datetime.now(UTC).isoformat()}
        store.put(f"support/handoff/{s.id}.json", json.dumps(item, ensure_ascii=False, indent=2).encode(), "application/json")
        if os.getenv("HANDOFF_WEBHOOK"):
            try:
                _notify(os.environ["HANDOFF_WEBHOOK"], item)
            except Exception:
                pass
    return {"session_id": s.id, **reply.model_dump()}


def csat(payload: dict, store: BlobStore | None = None) -> dict:
    """Registra la calificación de satisfacción (1 a 5) de una sesión del cliente."""
    store = store or get_store()
    s, key = load_session(store, payload["session_id"], payload.get("customer_id"))
    score = int(payload["score"])
    if not 1 <= score <= 5:
        raise ValueError("score debe estar entre 1 y 5")
    s.csat = score
    store.put(key, s.model_dump_json(indent=2).encode(), "application/json")
    return {"ok": True}


def report(payload: dict, store: BlobStore | None = None) -> dict:
    """Indicadores del día: contención, motivos de traspaso, preguntas sin respuesta y CSAT."""
    from .render import report_xlsx

    store = store or get_store()
    from datetime import timedelta

    day = payload.get("date") or f"{datetime.now(UTC) - timedelta(days=1 if payload.get('yesterday') else 0):%Y-%m-%d}"
    sessions = [Session.model_validate_json(store.get(k)) for k in store.list(f"support/sessions/{day}/")]
    uri = store.put(f"support/reports/{day}.xlsx", report_xlsx(sessions, day), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    handed = sum(1 for s in sessions if s.status == "traspasada")
    scores = [s.csat for s in sessions if s.csat]
    return {"report": uri, "sessions": len(sessions), "containment": round(1 - handed / len(sessions), 4) if sessions else None,
            "csat": round(sum(scores) / len(scores), 2) if scores else None}


# ------------------------------------------------------------------ herramientas (runtimes administrados)
def help_center(question: str, language: str = "es") -> str:
    """Busca la respuesta en el centro de ayuda publicado y devuelve fuentes.

    Args:
        question: pregunta del cliente.
        language: es o en.
    """
    ans, sources = bot.kb_answer(question, language, kb(get_store()), get_provider())
    return json.dumps({"answer": ans.answer if ans.found else None, "sources": sources}, ensure_ascii=False)


def daily_report(yesterday: bool = True) -> str:
    """Genera los indicadores del día (contención, traspasos, preguntas sin respuesta y CSAT); por defecto, de ayer.

    Args:
        yesterday: true para el día anterior, false para hoy.
    """
    return json.dumps(report({"yesterday": bool(yesterday)}), ensure_ascii=False, default=str)


TOOLS = [help_center]
# Google Cloud: Cloud Scheduler solo puede pedirle al agente que use una herramienta, por eso el reporte es herramienta aquí.
ADK_TOOLS = [*TOOLS, daily_report]
ACTIONS = {"chat": chat, "csat": csat, "report": report}


def prepare_session(payload: dict) -> None:
    return None
