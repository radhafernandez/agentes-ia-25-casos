import shutil
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"
D = "release-acme"


def C(page, quote):
    return {"doc_id": D, "page": page, "quote": quote}


EXTRACTION = {
    "issuer": "ACME Industrial Corp.", "ticker": "ACME", "period": "Q3 FY2026", "currency": "USD", "unit": "millones",
    "revenue": {"value": 1240, "citation": C(1, "Ingresos netos de USD 1,240 millones")},
    "eps_diluted": {"value": 1.42, "citation": C(1, "EPS diluido de USD 1.42")},
    "operating_income": {"value": 186, "citation": C(1, "Utilidad operativa de USD 186 millones")},
    "ebitda": {"value": None},
    "guidance": [{"metric": "revenue", "period": "FY2026", "low": 4900, "high": 5000, "citation": C(2, "ingresos entre USD 4,900 y USD 5,000 millones")}],
    "management_highlights": [
        {"text": "La cartera de pedidos alcanzó un récord.", "citations": [C(1, "nuestra cartera de pedidos alcanzó un récord")]},
        {"text": "Costos logísticos más altos en Europa afectaron el margen.", "citations": [C(2, "costos logísticos más altos en Europa")]},
    ],
}

THESIS_CHECK = {
    "ticker": "ACME", "period": "Q3 FY2026", "verdict": "confirma",
    "summary": "Ingresos por encima del consenso; margen presionado por logística.",
    "pillars": [
        {"pillar_id": "P1", "status": "confirma", "evidence": [{"text": "Ingresos de USD 1,240 millones, 2.5 % sobre consenso.", "citations": [C(1, "Ingresos netos de USD 1,240 millones")]}]},
        {"pillar_id": "P2", "status": "confirma", "evidence": [{"text": "Utilidad operativa de USD 186 millones.", "citations": [C(1, "Utilidad operativa de USD 186 millones")]}]},
        {"pillar_id": "P3", "status": "confirma", "evidence": [{"text": "Cartera de pedidos récord.", "citations": [C(1, "cartera de pedidos alcanzó un récord")]}]},
    ],
    "questions_for_management": ["¿Cuándo se normalizan los costos logísticos en Europa?"],
}

NOTE = {
    "title": "ACME supera consenso en ingresos y EPS del Q3",
    "ticker": "ACME", "period": "Q3 FY2026",
    "key_takeaways": [
        {"text": "Ingresos de USD 1,240 millones, +2.5 % frente al consenso.", "citations": [C(1, "Ingresos netos de USD 1,240 millones")]},
        {"text": "EPS diluido de USD 1.42, +5.2 % frente al consenso.", "citations": [C(1, "EPS diluido de USD 1.42")]},
    ],
    "sections": [{"title": "Guía", "paragraphs": [{"text": "Guía de ingresos FY2026 entre USD 4,900 y 5,000 millones.", "citations": [C(2, "ingresos entre USD 4,900 y USD 5,000 millones")]}]}],
    "disclaimers": ["Este documento es un borrador de investigación sujeto a revisión de cumplimiento."],
}


@pytest.fixture
def store(tmp_path):
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    return LocalStore(tmp_path)


@pytest.fixture
def buy_llm():
    return FakeProvider().add_json("EarningsExtraction", EXTRACTION).add_json("ThesisCheck", THESIS_CHECK)


@pytest.fixture
def sell_llm():
    return FakeProvider().add_json("EarningsExtraction", EXTRACTION).add_json("ResearchNote", NOTE)
