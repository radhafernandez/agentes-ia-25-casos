"""Respuestas grabadas del modelo (modo replay) para el chatbot de atención."""

import re
import shutil
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"

ROUTES = [
    (r"devol", {"intent": "faq"}),
    (r"return", {"intent": "faq", "language": "en"}),
    (r"cripto|bitcoin", {"intent": "faq"}),
    (r"cobr\w* doble|cobraron", {"intent": "crear_caso"}),
    (r"pd-\d+|pedido", {"intent": "estado_pedido"}),
    (r"mis casos|reclamo", {"intent": "estado_caso"}),
    (r"persona|humano", {"intent": "agente_humano"}),
    (r"fraude", {"intent": "faq", "sensitive": True}),
    (r"horrible|pésimo", {"intent": "faq", "sentiment": "negativo"}),
    (r"hola", {"intent": "saludo"}),
]


def _route(s, u):
    msg = u.split("Mensaje nuevo:", 1)[1].lower()
    for pat, r in ROUTES:
        if re.search(pat, msg):
            out = dict(r)
            m = re.search(r"pd-\d+", msg)
            if m:
                out["order_id"] = m.group(0).upper()
            return out
    return {"intent": "fuera_de_alcance"}


def _answer(s, u):
    q = u.split("Centro de ayuda:", 1)[0].lower()
    if "devol" in q or "return" in q:
        return {"answer": "Tienes 30 días desde la entrega. Entra a Mis pedidos > Devolver; el retiro es gratis.", "found": True,
                "citations": [{"doc_id": "devoluciones", "page": 1, "quote": "Tiene 30 días calendario desde la entrega"}]}
    return {"answer": "Aceptamos criptomonedas.", "found": True, "citations": [{"doc_id": "pagos", "page": 1, "quote": "aceptamos bitcoin"}]}


def make_llm() -> FakeProvider:
    llm = FakeProvider()
    llm.on_json("Route", _route)
    llm.on_json("KbAnswer", _answer)
    llm.on_json("CaseDraft", lambda s, u: {"category": "facturacion", "title": "Cobro doble en pedido PD-10045",
                                           "description": "El cliente reporta dos cargos por el pedido PD-10045. Correo: x@y.com"})
    llm.on_json("HandoffSummary", lambda s, u: {"summary": "El cliente pide hablar con una persona sobre su pedido. Tel 809-555-1234.",
                                                "customer_goal": "Hablar con una persona", "attempted": ["Consulta de pedido"],
                                                "suggested_next_step": "Saludar y revisar el pedido"})
    return llm


@pytest.fixture
def store(tmp_path):
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    from support_agent import app

    app._cache.clear()
    return LocalStore(tmp_path)
