"""Orquestación del caso 10 (independiente de Slack) y contrato para los runtimes y la evaluación.

Almacenamiento:
  slackbot/kb/*.md|txt|pdf          documentación aprobada (políticas, guías, FAQ)
  slackbot/config.yaml              allowed_channels, owners (tema -> canal), ticket_webhook (opcional)
  slackbot/tickets/<id>.json        solicitudes creadas
  slackbot/audit/<fecha>.jsonl      auditoría sin datos personales en claro
"""

from __future__ import annotations

import json
import time
import urllib.request
from datetime import UTC, datetime

import yaml

from agentkit import prompts
from agentkit.config import get_settings
from agentkit.documents import load_any
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import core
from .schemas import Reply

AGENT_NAME = "slackbot-agent"
DESCRIPTION = "Asistente interno en Slack: responde con la documentación aprobada, resume hilos y crea solicitudes."
APPROVAL_REQUIRED: set[str] = set()
INSTRUCTIONS = prompts.load(__file__, "chat")
_cache: dict = {}
KB_TTL = 600


def config(store: BlobStore) -> dict:
    try:
        return yaml.safe_load(store.get("slackbot/config.yaml")) or {}
    except Exception:
        return {}


def knowledge(store: BlobStore):
    if _cache.get("kb") is not None and time.time() - _cache["kb_at"] < KB_TTL:
        return _cache["kb"]
    docs = [load_any(k, store.get(k)) for k in store.list("slackbot/kb/") if k.lower().endswith((".md", ".txt", ".pdf"))]
    _cache.update(kb=docs, kb_at=time.time())
    return docs


def _audit(store: BlobStore, event: dict, reply: Reply) -> None:
    key = f"slackbot/audit/{datetime.now(UTC):%Y-%m-%d}.jsonl"
    prev = store.get(key).decode() if store.list(key) else ""
    store.put(key, (prev + core.log_line(event, reply) + "\n").encode(), "application/x-ndjson")


def _send_webhook(url: str, payload: dict) -> None:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10):
        pass


def handle(event: dict, store: BlobStore | None = None, llm=None) -> Reply:
    """event: {text, user, channel, thread_messages?: [{ts,user,text}], force?: 'resumir_hilo'}"""
    store = store or get_store()
    llm = llm or get_provider()
    cfg = config(store)
    allowed = cfg.get("allowed_channels") or []
    if allowed and event.get("channel") not in allowed and not str(event.get("channel", "")).startswith("D"):
        reply = Reply(text="Este canal no está habilitado para el asistente.", kind="bloqueado", flags=["canal_no_permitido"])
        _audit(store, event, reply)
        return reply
    text = (event.get("text") or "").strip()
    if event.get("force") == "resumir_hilo":
        reply = core.summarize_thread(event.get("thread_messages") or [], llm)
    else:
        intent = core.classify(text, llm, get_settings().fast_model_id)
        if intent.intent == "resumir_hilo":
            reply = core.summarize_thread(event.get("thread_messages") or [], llm) if event.get("thread_messages") else Reply(
                text="Menciónanme dentro del hilo que quieres resumir.", kind="resumir_hilo")
        elif intent.intent == "pregunta":
            reply = core.answer(text, knowledge(store), llm, cfg.get("owners", {}), intent.topic)
        elif intent.intent == "solicitud":
            t = core.create_ticket(text, event.get("user", ""), llm, intent.team)
            tid = core.ticket_id(t)
            store.put(f"slackbot/tickets/{tid}.json", json.dumps({"id": tid, **t.model_dump(), "created_at": datetime.now(UTC).isoformat()}, ensure_ascii=False).encode(), "application/json")
            if cfg.get("ticket_webhook"):
                try:
                    _send_webhook(cfg["ticket_webhook"], {"id": tid, **t.model_dump()})
                except Exception:
                    pass
            reply = Reply(text=f"Registré tu solicitud para el equipo de {t.team.upper()}: *{t.title}* (prioridad {t.priority}).", kind="solicitud", ticket_id=tid)
        elif intent.intent == "saludo":
            reply = Reply(text="Hola. Puedo responder preguntas sobre las políticas y guías internas, resumir un hilo (menciónanme dentro del hilo) o registrar una solicitud para TI, RR. HH., finanzas, compras o legal.", kind="saludo")
        else:
            reply = Reply(text="Eso está fuera de lo que puedo hacer. Puedo ayudarte con políticas internas, resúmenes de hilos y solicitudes.", kind="fuera_de_alcance")
    _audit(store, event, reply)
    return reply


def run_handle(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    return handle(payload, store, llm).model_dump()


# ------------------------------------------------------------------ herramientas (runtimes administrados y pruebas)
def ask_knowledge_base(question: str) -> str:
    """Responde con la documentación interna aprobada e indica las fuentes.

    Args:
        question: pregunta del colaborador.
    """
    store = get_store()
    return core.answer(question, knowledge(store), get_provider(), config(store).get("owners", {})).model_dump_json()


def summarize_messages(messages_json: str) -> str:
    """Resume un hilo: decisiones, tareas y preguntas abiertas.

    Args:
        messages_json: JSON [{"ts": "...", "user": "...", "text": "..."}].
    """
    return core.summarize_thread(json.loads(messages_json), get_provider()).model_dump_json()


TOOLS = [ask_knowledge_base, summarize_messages]
ADK_TOOLS = TOOLS
ACTIONS = {"handle": run_handle}


def prepare_session(payload: dict) -> None:
    return None
