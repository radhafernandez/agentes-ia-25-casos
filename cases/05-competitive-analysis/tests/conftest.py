"""Respuestas grabadas del modelo para las páginas de ejemplo (modo replay) y utilidades de escaneo en dos tiempos."""

import re
import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"
TS1, TS2 = "20261101T120000Z", "20261108T120000Z"
NOW = datetime(2026, 11, 10, 12, tzinfo=UTC)


def P(product, metric, value, unit, quote):
    return {"product": product, "metric": metric, "value": value, "unit": unit, "quote": quote}


def S(type_, summary, quote):
    return {"type": type_, "summary": summary, "quote": quote}


PAGES = {
    ("banco-horizonte--tasas", "v1"): {"prices": [
        P("Cuenta de Ahorro Horizonte", "tasa", 3.50, "% anual", "Cuenta de Ahorro Horizonte: 3.50% anual"),
        P("Certificado Financiero 12 meses", "tasa", 9.25, "% anual", "Certificado Financiero 12 meses: 9.25% anual"),
        P("Tarjeta Clásica", "cargo_anual", 1500, "RD$", "cargo anual RD$1,500")], "signals": []},
    ("banco-horizonte--tasas", "v2"): {"prices": [
        P("Cuenta de Ahorro Horizonte", "tasa", 4.00, "% anual", "Cuenta de Ahorro Horizonte: 4.00% anual"),
        P("Certificado Financiero 12 meses", "tasa", 9.25, "% anual", "Certificado Financiero 12 meses: 9.25% anual"),
        P("Tarjeta Clásica", "cargo_anual", 0, "RD$", "cargo anual RD$0 el primer año"),
        P("Cuenta Digital Horizonte Go", "tasa", 5, "% anual", "Cuenta Digital Horizonte Go: 5% anual")],
        "signals": [S("nuevo_producto", "Lanzó la Cuenta Digital Horizonte Go sin saldo mínimo.", "Cuenta Digital Horizonte Go: 5% anual sin saldo mínimo"),
                    S("cambio_precio", "Subió la tasa de ahorro.", "Cuenta de Ahorro Horizonte: 4.00% anual")]},
    ("banco-horizonte--productos", "v1"): {"prices": [], "signals": []},
    ("banco-horizonte--productos", "v2"): {"prices": [], "signals": [
        S("nuevo_producto", "Anunció Horizonte Go, cuenta digital con apertura desde la app.", "Nuevo: Horizonte Go, cuenta 100% digital")]},
    ("banco-horizonte--rss--np-2026-11-05", "v2"): {"prices": [], "signals": [
        S("alianza", "Firmó alianza con Red Pagos Caribe para pagos QR en comercios desde enero de 2027.", "habilitar pagos QR en 15,000 comercios")]},
    ("banco-horizonte--rss--np-2026-11-06", "v2"): {"prices": [], "signals": [
        S("liderazgo", "Nombró una nueva vicepresidenta de banca digital.", "nombró a Laura Méndez como vicepresidenta de banca digital")]},
    ("novapay--pricing", "v1"): {"prices": [
        P("Basic plan", "precio", 29, "USD/mes", "Basic plan: USD 29 per month"),
        P("Pro plan", "precio", 79, "USD/mes", "Pro plan: USD 79 per month"),
        P("Card processing", "comision", 2.9, "% por transacción", "Card processing fee: 2.9%")], "signals": []},
    ("novapay--pricing", "v2"): {"prices": [
        P("Basic plan", "precio", 29, "USD/mes", "Basic plan: USD 29 per month"),
        P("Pro plan", "precio", 69, "USD/mes", "Pro plan: USD 69 per month"),
        P("Enterprise plan", "precio", 199, "USD/mes", "Enterprise plan: USD 199 per month"),
        P("Card processing", "comision", 2.9, "% por transacción", "Card processing fee: 2.9%")], "signals": []},
}

_DOC = re.compile(r"doc_id=([A-Za-z0-9_.-]+)")


def _page(s, u):
    doc_id = _DOC.search(u).group(1)
    prefix, _, ts = doc_id.rpartition("--")
    if "--rss--" in doc_id:
        prefix, ts = doc_id, TS2
    spec = PAGES[(prefix, "v1" if ts == TS1 else "v2")]

    def cite(q):
        return {"doc_id": doc_id, "page": 1, "quote": q}

    return {"prices": [{**{k: v for k, v in p.items() if k != "quote"}, "citation": cite(p["quote"])} for p in spec["prices"]],
            "signals": [{"type": x["type"], "summary": x["summary"], "citation": cite(x["quote"])} for x in spec["signals"]]}


DIGEST = {
    "executive_summary": "Banco Horizonte fue el competidor más activo: subió su tasa de ahorro, exoneró el cargo anual de su tarjeta y lanzó una cuenta digital.",
    "highlights": [
        {"text": "Banco Horizonte subió la tasa de su cuenta de ahorro a 4.00% anual.",
         "citations": [{"doc_id": f"banco-horizonte--tasas--{TS2}", "page": 1, "quote": "Cuenta de Ahorro Horizonte: 4.00% anual"}]},
        {"text": "NovaPay redujo su plan Pro a USD 59 por mes.",
         "citations": [{"doc_id": f"novapay--pricing--{TS2}", "page": 1, "quote": "Pro plan: USD 69 per month"}]},
    ],
    "battlecards": [{
        "competitor": "Banco Horizonte",
        "their_moves": [{"text": "Alianza con Red Pagos Caribe para pagos QR en 15,000 comercios.",
                         "citations": [{"doc_id": "banco-horizonte--rss--np-2026-11-05", "page": 1, "quote": "habilitar pagos QR en 15,000 comercios"}]}],
        "how_we_win": ["Nuestra cuenta de ahorro paga 4.25% anual sin saldo mínimo.", "Pagos QR interoperables con todos los bancos desde 2025."],
        "watch_items": ["Adopción de Horizonte Go en redes sociales."],
    }],
}


def make_llm() -> FakeProvider:
    llm = FakeProvider()
    llm.on_json("PageExtraction", _page)
    llm.on_json("DigestReport", lambda s, u: DIGEST)
    return llm


@pytest.fixture
def store(tmp_path):
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    return LocalStore(tmp_path)


def two_scans(store, llm):
    from competitive_agent import app
    from competitive_agent.watch import StoreFetcher

    first = app.run_scan({"ts": TS1}, store, llm, StoreFetcher(store, "web/fixtures/index-v1.json"))
    second = app.run_scan({"ts": TS2}, store, llm, StoreFetcher(store, "web/fixtures/index-v2.json"))
    return first, second
