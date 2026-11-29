"""Respuestas grabadas del modelo para el espejo EDGAR de ejemplo (modo replay)."""

import os
import re
import shutil
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.sec import StoreEdgarSource
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"
K25, K24, Q325, CEM = "ACME-10-K-2025-12-31", "ACME-10-K-2024-12-31", "ACME-10-Q-2025-09-30", "cementos-norte-2025"


def C(doc, page, quote):
    return {"doc_id": doc, "page": page, "quote": quote}


def R(doc, page, title, category, summary):
    return {"title": title, "category": category, "summary": summary, "citation": C(doc, page, title)}


RISKS = {
    K25: [
        R(K25, 1, "Our results depend on industrial capital spending, which is cyclical.", "macroeconómico", "La demanda depende de los ciclos de inversión industrial."),
        R(K25, 1, "Disruptions in our supply chain could increase costs and delay deliveries.", "operativo", "Dependencia de pocos proveedores de semiconductores y rodamientos."),
        R(K25, 1, "Changes in tariffs and trade policy could increase our costs.", "regulatorio y legal", "Nuevos aranceles al acero y componentes electrónicos elevaron costos en 2025."),
        R(K25, 1, "Cybersecurity incidents could disrupt operations and expose us to liability.", "tecnología y ciberseguridad", "Productos conectados y plantas expuestos a ransomware."),
        R(K25, 1, "We face intense competition from larger and lower-cost competitors.", "mercado y competencia", "Competidores con más recursos y costos menores en Asia."),
        R(K25, 2, "Our indebtedness could limit our flexibility.", "financiero", "Deuda de largo plazo relevante."),
    ],
    K24: [
        R(K24, 1, "Our results depend on industrial capital spending, which is cyclical.", "macroeconómico", "Demanda cíclica."),
        R(K24, 1, "Disruptions in our supply chain could increase costs and delay deliveries.", "operativo", "Pocos proveedores."),
        R(K24, 1, "Lingering effects of the COVID-19 pandemic could affect our operations.", "operativo", "Efectos residuales de la pandemia."),
        R(K24, 1, "We face intense competition from larger and lower-cost competitors.", "mercado y competencia", "Competencia intensa."),
        R(K24, 1, "Our indebtedness could limit our flexibility.", "financiero", "Deuda de largo plazo."),
    ],
}

MDA = {
    K25: {
        "drivers": [
            {"metric": "ingresos", "direction": "aumento", "explanation": {
                "text": "Las ventas netas crecieron 7.6% a USD 4,962 millones por mayores volúmenes de sistemas de control de movimiento y precios.",
                "citations": [C(K25, 3, "Net sales increased 7.6% to $4,962 million in 2025")]}},
            {"metric": "margen bruto", "direction": "aumento", "explanation": {
                "text": "El margen bruto subió a 29.0% desde 28.4% porque productividad y precios compensaron aranceles.",
                "citations": [C(K25, 3, "Gross margin was 29.0% in 2025 compared with 28.4% in 2024")]}},
        ],
        "outlook": [{"text": "La gerencia espera crecimiento de ventas de 4% a 6% en 2026.", "citations": [C(K25, 3, "we expect net sales growth of 4% to 6%")]}],
        "liquidity": [{"text": "Recompró USD 150 millones en acciones y pagó USD 98 millones en dividendos.",
                       "citations": [C(K25, 3, "We repurchased $150 million of common stock and paid dividends of $98 million")]}],
        "legal_proceedings": [{"text": "Un exdistribuidor reclama USD 45 millones por incumplimiento de contrato.",
                               "citations": [C(K25, 4, "seeking damages of $45 million")]}],
    },
    K24: {
        "drivers": [{"metric": "ingresos", "direction": "aumento", "explanation": {
            "text": "Las ventas netas crecieron 7.2% a USD 4,610 millones por precios y recuperación en Europa.",
            "citations": [C(K24, 3, "Net sales increased 7.2% to $4,610 million in 2024")]}}],
        "outlook": [], "liquidity": [], "legal_proceedings": [],
    },
    Q325: {
        "drivers": [{"metric": "ingresos", "direction": "aumento", "explanation": {
            "text": "Las ventas del trimestre crecieron 6.9% a USD 1,262 millones por servicios de posventa.",
            "citations": [C(Q325, 2, "Net sales for the third quarter increased 6.9% to $1,262 million")]}}],
        "outlook": [], "liquidity": [], "legal_proceedings": [],
    },
}


def N(page, quote, value):
    return {"value": value, "citation": C(CEM, page, quote)}


STATEMENTS = {
    "company": "Cementos del Norte, S.A.", "period_end": "2025-12-31", "currency": "DOP", "unit": "miles",
    "total_assets": N(1, "Total activos 18,450,900", 18450900),
    "current_assets": N(1, "Total activos corrientes 4,880,150", 4880150),
    "cash": N(1, "Efectivo y equivalentes de efectivo 1,245,300", 1245300),
    "total_liabilities": N(1, "Total pasivos 10,610,200", 10610200),
    "current_liabilities": N(1, "Total pasivos corrientes 3,210,450", 3210450),
    "total_debt": N(1, "Préstamos y bonos por pagar 6,900,000", 6900000),
    "total_equity": N(1, "Total patrimonio 7,840,700", 7840700),
    "revenue": N(2, "Ingresos por ventas 12,630,400", 12630400),
    "gross_profit": N(2, "Utilidad bruta 4,417,500", 4417500),
    "operating_income": N(2, "Utilidad en operaciones 2,605,800", 2605800),
    "net_income": N(2, "Utilidad neta 1,522,600", 1522600),
    "operating_cash_flow": N(3, "actividades de operación 2,310,400", 2310400),
    "capex": N(3, "Adquisición de propiedad, planta y equipo (1,140,000)", 1140000),
    "net_income_cash_flow": N(3, "Utilidad neta 1,522,600", 1522600),
}

_DOC = re.compile(r"doc_id=([A-Za-z0-9_.-]+)")


def _doc(user: str) -> str:
    return _DOC.search(user).group(1)


def make_llm() -> FakeProvider:
    llm = FakeProvider()
    llm.on_json("RiskFactors", lambda s, u: {"risk_factors": RISKS[_doc(u)]})
    llm.on_json("MdaAnalysis", lambda s, u: MDA[_doc(u)])
    llm.on_json("FinancialStatements", lambda s, u: STATEMENTS)
    return llm


@pytest.fixture
def store(tmp_path):
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    return LocalStore(tmp_path)


@pytest.fixture
def source(store):
    return StoreEdgarSource(store)


@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setenv("EDGAR_SOURCE", "store")
    monkeypatch.delenv("AGENT_OCR", raising=False)
    os.environ.setdefault("AGENT_CLOUD", "local")
