"""Lógica del asistente, independiente de Slack: intención, respuestas con fuentes, resúmenes de hilo y solicitudes.

Las entradas de Slack (mensajes, hilos) son contenido no confiable: se envían al modelo envueltas y nunca como instrucciones.
"""

from __future__ import annotations

import hashlib
import json
import time

from agentkit import prompts
from agentkit.citations import normalize
from agentkit.documents import Document
from agentkit.guardrails import injection_signals, redact_pii, wrap_untrusted
from agentkit.providers import LLMProvider
from agentkit.search import BM25Index
from agentkit.telemetry import step

from .schemas import Intent, KbAnswer, Reply, ThreadSummary, Ticket

MAX_THREAD_MESSAGES = 200


def _P(name: str, **kw) -> str:
    return prompts.load(__file__, name, **kw)


def classify(text: str, llm: LLMProvider, fast_model_id: str | None = None) -> Intent:
    with step("classify"):
        return llm.generate_json(_P("classify"), wrap_untrusted(text, "mensaje"), Intent, model_id=fast_model_id, max_tokens=300)


def answer(question: str, kb: list[Document], llm: LLMProvider, owners: dict[str, str], topic: str | None = None) -> Reply:
    if not kb:
        return Reply(text="Aún no tengo documentos cargados para responder.", kind="pregunta", flags=["kb_vacia"])
    hits = BM25Index(kb).search(question, 6)
    by_id = {d.doc_id: d for d in kb}
    ctx = "\n\n".join(wrap_untrusted(f"doc_id={h.doc_id} page={h.page}\n{by_id[h.doc_id].pages[h.page]}", h.doc_id) for h in hits)
    with step("kb_answer", hits=len(hits)):
        ans = llm.generate_json(_P("answer"), f"Pregunta:\n{wrap_untrusted(question, 'pregunta')}\n\nFragmentos:\n{ctx}", KbAnswer, max_tokens=1200)
    valid = [c for c in ans.citations if c.doc_id in by_id and c.page in by_id[c.doc_id].pages and normalize(c.quote) in normalize(by_id[c.doc_id].pages[c.page])]
    if not ans.found or not valid:
        owner = owners.get((topic or "").lower()) or owners.get("default", "")
        hint = f" Te sugiero preguntar en {owner}." if owner else ""
        return Reply(text=f"No encontré esto en la documentación aprobada.{hint}", kind="pregunta", flags=["sin_respuesta"])
    sources = sorted({f"{c.doc_id} (p. {c.page})" for c in valid})
    return Reply(text=ans.answer, kind="pregunta", sources=sources)


def summarize_thread(messages: list[dict], llm: LLMProvider) -> Reply:
    """messages: [{ts, user, text}] tal como los devuelve conversations.replies (ya filtrados por el gateway)."""
    msgs = messages[-MAX_THREAD_MESSAGES:]
    if len(msgs) < 2:
        return Reply(text="El hilo es muy corto para resumir.", kind="resumir_hilo")
    flags = ["posible_inyeccion"] if any(injection_signals(m.get("text", "")) for m in msgs) else []
    body = "\n".join(f"[ts={m['ts']}] <@{m.get('user', '?')}>: {m.get('text', '')}" for m in msgs)
    with step("thread_summary", messages=len(msgs)):
        s = llm.generate_json(_P("thread"), wrap_untrusted(body, "hilo"), ThreadSummary, max_tokens=1500)
    by_ts = {m["ts"]: m.get("text", "") for m in msgs}

    def ok(p):
        return p.message_ts in by_ts and normalize(p.quote) in normalize(by_ts[p.message_ts])

    dropped = [p for p in s.decisions + s.action_items if not ok(p)]
    s.decisions = [p for p in s.decisions if ok(p)]
    s.action_items = [p for p in s.action_items if ok(p)]
    if dropped:
        flags.append(f"{len(dropped)} puntos sin respaldo descartados")
    lines = [f"*Resumen:* {s.summary}"]
    if s.decisions:
        lines.append("*Decisiones:*\n" + "\n".join(f"- {p.text}" for p in s.decisions))
    if s.action_items:
        lines.append("*Tareas:*\n" + "\n".join(f"- {p.text}" for p in s.action_items))
    if s.open_questions:
        lines.append("*Preguntas abiertas:*\n" + "\n".join(f"- {q}" for q in s.open_questions))
    return Reply(text="\n\n".join(lines), kind="resumir_hilo", flags=flags)


def create_ticket(text: str, user: str, llm: LLMProvider, team_hint: str | None) -> Ticket:
    with step("ticket"):
        t = llm.generate_json(_P("ticket"), f"Equipo sugerido: {team_hint or 'no indicado'}\n\nSolicitud:\n{wrap_untrusted(text, 'solicitud')}", Ticket, max_tokens=600)
    t.requester = user
    t.description = redact_pii(t.description)
    return t


def ticket_id(t: Ticket) -> str:
    return f"{t.team.upper()}-{hashlib.sha256(f'{t.requester}|{t.title}|{time.time_ns()}'.encode()).hexdigest()[:8]}"


def to_blocks(reply: Reply) -> list[dict]:
    """Bloques de Slack: texto en mrkdwn y fuentes en contexto."""
    blocks = [{"type": "section", "text": {"type": "mrkdwn", "text": reply.text[:2900]}}]
    if reply.sources:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": "Fuentes: " + "; ".join(reply.sources)[:2900]}]})
    if reply.ticket_id:
        blocks.append({"type": "context", "elements": [{"type": "mrkdwn", "text": f"Ticket: `{reply.ticket_id}`"}]})
    return blocks


def log_line(event: dict, reply: Reply) -> str:
    """Registro de auditoría sin datos personales en claro."""
    return json.dumps({"channel": event.get("channel"), "user": hashlib.sha256(str(event.get("user")).encode()).hexdigest()[:12],
                       "kind": reply.kind, "flags": reply.flags, "sources": reply.sources, "ticket": reply.ticket_id}, ensure_ascii=False)
