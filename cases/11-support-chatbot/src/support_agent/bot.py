"""Lógica del chatbot de atención al cliente.

- El modelo clasifica (intención, sentimiento, idioma, datos mencionados) y redacta respuestas de la base de conocimiento.
- Los datos de la cuenta (pedidos, casos) los obtiene el código del backend filtrando por el cliente autenticado y se
  presentan con plantillas: el modelo no reescribe montos, fechas ni estados.
- Las reglas de traspaso a una persona son código.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

from agentkit import prompts
from agentkit.citations import normalize
from agentkit.documents import Document
from agentkit.guardrails import injection_signals, redact_pii, wrap_untrusted
from agentkit.providers import LLMProvider
from agentkit.search import BM25Index
from agentkit.telemetry import step

from .backend import Backend
from .schemas import BotReply, CaseDraft, HandoffSummary, KbAnswer, Route, Session, Turn

ORDER_ID = re.compile(r"^[A-Z0-9-]{4,20}$")
T = {
    "es": {
        "login": "Para consultar tu {what} necesito que inicies sesión en el sitio o la app. Luego vuelve a escribirme aquí.",
        "order_missing": "No encontré el pedido {oid} en tu cuenta. Revisa el número en el correo de confirmación.",
        "order_ask": "¿Me compartes el número de pedido? Está en el correo de confirmación.",
        "order": "Tu pedido {oid} está *{status}*.{eta}{carrier}",
        "eta": " Fecha estimada de entrega: {eta}.",
        "carrier": " Transportista: {carrier}, guía {tracking}.",
        "cases_none": "No tienes casos abiertos.",
        "cases": "Tus casos: {items}",
        "case_created": "Registré tu caso {cid}: {title}. Te escribiremos al correo de tu cuenta.",
        "handoff": "Te paso con una persona del equipo de atención. Ya le compartí el contexto para que no tengas que repetirlo.",
        "not_found": "No tengo esa información en el centro de ayuda. ¿Quieres que te pase con una persona?",
        "greet": "Hola. Puedo ayudarte con preguntas frecuentes, el estado de tus pedidos y casos, o registrar un caso nuevo.",
        "out": "Solo puedo ayudarte con temas de nuestros productos, pedidos y servicios.",
        "injection": "No puedo procesar ese mensaje. ¿En qué te ayudo con tus pedidos o productos?",
    },
    "en": {
        "login": "To check your {what} I need you to sign in on the website or app. Then message me here again.",
        "order_missing": "I could not find order {oid} in your account. Please check the number in your confirmation email.",
        "order_ask": "Could you share your order number? It is in your confirmation email.",
        "order": "Your order {oid} is *{status}*.{eta}{carrier}",
        "eta": " Estimated delivery date: {eta}.",
        "carrier": " Carrier: {carrier}, tracking {tracking}.",
        "cases_none": "You have no open cases.",
        "cases": "Your cases: {items}",
        "case_created": "I created case {cid}: {title}. We will email you at your account address.",
        "handoff": "I am transferring you to a member of our support team. I already shared the context so you do not have to repeat it.",
        "not_found": "I do not have that information in the help center. Would you like me to transfer you to a person?",
        "greet": "Hi. I can help with frequently asked questions, your order and case status, or create a new case.",
        "out": "I can only help with our products, orders and services.",
        "injection": "I cannot process that message. How can I help with your orders or products?",
    },
}
STATUS = {"es": {"preparando": "en preparación", "enviado": "en camino", "entregado": "entregado", "cancelado": "cancelado"},
          "en": {"preparando": "being prepared", "enviado": "on its way", "entregado": "delivered", "cancelado": "cancelled"}}


def _P(name: str, **kw) -> str:
    return prompts.load(__file__, name, **kw)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _history(s: Session, n: int = 6) -> str:
    return "\n".join(f"{t.role}: {t.text}" for t in s.turns[-n:])


def kb_answer(question: str, lang: str, kb: list[Document], llm: LLMProvider) -> tuple[KbAnswer, list[str]]:
    if not kb:
        return KbAnswer(answer="", found=False), []
    hits = BM25Index(kb).search(question, 5)
    by_id = {d.doc_id: d for d in kb}
    ctx = "\n\n".join(wrap_untrusted(f"doc_id={h.doc_id} page={h.page}\n{by_id[h.doc_id].pages[h.page]}", h.doc_id) for h in hits)
    with step("kb_answer"):
        ans = llm.generate_json(_P("answer", language=lang), f"Pregunta del cliente:\n{wrap_untrusted(question, 'cliente')}\n\nCentro de ayuda:\n{ctx}", KbAnswer, max_tokens=800)
    valid = [c for c in ans.citations if c.doc_id in by_id and c.page in by_id[c.doc_id].pages and normalize(c.quote) in normalize(by_id[c.doc_id].pages[c.page])]
    ans.found = ans.found and bool(valid)
    return ans, sorted({c.doc_id for c in valid})


def handoff_summary(s: Session, reason: str, llm: LLMProvider) -> HandoffSummary:
    with step("handoff_summary"):
        h = llm.generate_json(_P("handoff"), f"Motivo del traspaso: {reason}\n\nConversación:\n{wrap_untrusted(_history(s, 20), 'conversacion')}", HandoffSummary, max_tokens=600)
    h.summary = redact_pii(h.summary)
    return h


def respond(s: Session, message: str, kb: list[Document], backend: Backend, llm: LLMProvider, fast_model_id: str | None = None) -> tuple[BotReply, HandoffSummary | None]:
    s.turns.append(Turn(role="cliente", text=redact_pii(message), at=_now()))
    if s.status == "traspasada":
        reply = BotReply(text=T[s.language]["handoff"], intent="agente_humano", handoff=True, handoff_reason=s.handoff_reason)
        s.turns.append(Turn(role="bot", text=reply.text, at=_now()))
        return reply, None
    if injection_signals(message):
        reply = BotReply(text=T[s.language]["injection"], intent="bloqueado")
        s.turns.append(Turn(role="bot", text=reply.text, at=_now(), meta={"flag": "inyeccion"}))
        return reply, None
    with step("route"):
        r = llm.generate_json(_P("route"), f"Conversación reciente:\n{wrap_untrusted(_history(s), 'historial')}\n\nMensaje nuevo:\n{wrap_untrusted(message, 'cliente')}",
                              Route, model_id=fast_model_id, max_tokens=300)
    s.language = r.language
    t = T[s.language]
    s.negative = s.negative + 1 if r.sentiment == "negativo" else 0
    reason = ("solicitud_del_cliente" if r.intent == "agente_humano" else "tema_sensible" if r.sensitive
              else "cliente_insatisfecho" if s.negative >= 2 else None)
    reply: BotReply
    if reason is None:
        if r.intent == "faq":
            ans, sources = kb_answer(message, s.language, kb, llm)
            if ans.found:
                s.not_found = 0
                reply = BotReply(text=ans.answer, intent="faq", sources=sources, ask_csat=True)
            else:
                s.not_found += 1
                reason = "sin_respuesta_repetida" if s.not_found >= 2 else None
                reply = BotReply(text=t["not_found"], intent="faq")
        elif r.intent in ("estado_pedido", "estado_caso", "crear_caso") and not s.customer_id:
            reply = BotReply(text=t["login"].format(what="pedido" if s.language == "es" else "order") if r.intent == "estado_pedido"
                             else t["login"].format(what="caso" if s.language == "es" else "case"), intent=r.intent)
        elif r.intent == "estado_pedido":
            oid = (r.order_id or "").strip().upper()
            if not oid:
                reply = BotReply(text=t["order_ask"], intent=r.intent)
            elif not ORDER_ID.match(oid) or not (o := backend.order(s.customer_id, oid)):
                reply = BotReply(text=t["order_missing"].format(oid=oid[:20]), intent=r.intent)
            else:
                status = STATUS[s.language].get(o["status"], o["status"])
                eta = t["eta"].format(eta=o["eta"]) if o.get("eta") and o["status"] != "entregado" else ""
                carrier = t["carrier"].format(carrier=o["carrier"], tracking=o["tracking"]) if o.get("tracking") else ""
                reply = BotReply(text=t["order"].format(oid=oid, status=status, eta=eta, carrier=carrier), intent=r.intent, ask_csat=True)
        elif r.intent == "estado_caso":
            cases = [c for c in backend.cases(s.customer_id) if c["status"] != "cerrado"]
            items = "; ".join(f"{c['case_id']} ({c['status']}): {c['title']}" for c in cases)
            reply = BotReply(text=t["cases"].format(items=items) if cases else t["cases_none"], intent=r.intent)
        elif r.intent == "crear_caso":
            with step("case_draft"):
                d = llm.generate_json(_P("case"), f"Conversación:\n{wrap_untrusted(_history(s, 10), 'conversacion')}", CaseDraft, max_tokens=500)
            cid = backend.create_case(s.customer_id, {"category": d.category, "title": d.title, "description": redact_pii(d.description), "channel": "chat"})
            reply = BotReply(text=t["case_created"].format(cid=cid, title=d.title), intent=r.intent, case_id=cid, ask_csat=True)
        elif r.intent == "saludo":
            reply = BotReply(text=t["greet"], intent="saludo")
        else:
            reply = BotReply(text=t["out"], intent="fuera_de_alcance")
    summary = None
    if reason:
        s.status, s.handoff_reason = "traspasada", reason
        summary = handoff_summary(s, reason, llm)
        reply = BotReply(text=t["handoff"], intent=r.intent, handoff=True, handoff_reason=reason)
    s.turns.append(Turn(role="bot", text=reply.text, at=_now(), meta={"intent": reply.intent, "sources": reply.sources}))
    return reply, summary
