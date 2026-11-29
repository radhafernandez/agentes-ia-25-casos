from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"


def C(doc, page, quote):
    return {"doc_id": doc, "page": page, "quote": quote}


FINANCIALS = {
    "company": "Distribuidora Caribe Alimentos, S.R.L.",
    "currency": "USD",
    "unit": "miles",
    "ebitda_is_adjusted": True,
    "periods": [
        {"period": "FY2023", "revenue": 38200, "cogs": 29800, "ebitda": 3900, "net_income": 1700,
         "operating_cash_flow": 2900, "capex": 700, "cash": 1200, "total_debt": 9000,
         "citations": [C("cim", 2, "FY2023 USD 38,200"), C("cim", 3, "FY2023 USD 2,900")]},
        {"period": "FY2024", "revenue": 42900, "cogs": 33100, "ebitda": 4600, "net_income": 2100,
         "operating_cash_flow": 3500, "capex": 900, "cash": 1500, "total_debt": 8600,
         "citations": [C("cim", 2, "FY2024 USD 42,900")]},
        {"period": "FY2025", "revenue": 48600, "cogs": 37200, "ebitda": 5500, "net_income": 2600,
         "operating_cash_flow": 4300, "capex": 1400, "cash": 1900, "total_debt": 9800,
         "citations": [C("cim", 2, "FY2025 USD 48,600")]},
    ],
    "notes": ["EBITDA ajustado por gastos legales no recurrentes y honorarios de la transacción."],
}

RISKS = {
    "risks": [
        {"title": "Concentración en el principal cliente (31% de ingresos)", "description": "Cadena nacional de supermercados.",
         "severity": "alta", "mitigant": "Earn-out ligado a retención del cliente",
         "citations": [C("cim", 4, "representa 31% de los ingresos de FY2025")]},
        {"title": "Cambio de control en contrato exclusivo lácteo", "description": "Cláusula 14.2 permite terminación.",
         "severity": "crítica", "mitigant": "Obtener consentimiento previo como condición de cierre",
         "citations": [C("contratos", 1, "podrá terminar el contrato en caso de cambio de control")]},
        {"title": "Contingencia laboral colectiva", "description": "Reclamación de 14 ex empleados.",
         "severity": "media", "mitigant": "Indemnidad específica del vendedor",
         "citations": [C("legal", 1, "contingencia estimada por los asesores de USD 350 mil")]},
    ],
    "open_questions": ["Estado de la revisión tributaria del ejercicio 2022."],
}

MARKET = {"market_size": None, "growth_drivers": [], "competitors": [], "findings": [],
          "data_gaps": ["Proveedor de mercado no configurado"]}

MEMO = {
    "company": "Distribuidora Caribe Alimentos, S.R.L.",
    "recommendation_draft": "Avanzar a due diligence confirmatoria condicionado al consentimiento del proveedor lácteo.",
    "sections": [
        {"key": "financials", "title": "Desempeño financiero", "paragraphs": [
            {"text": "Los ingresos netos alcanzaron USD 48,600 miles en FY2025.", "citations": [C("cim", 2, "FY2025 USD 48,600")]},
            {"text": "El margen EBITDA ajustado de FY2025 fue 11.3 %.", "citations": [C("cim", 2, "FY2025 USD 5,500")]},
        ]},
        {"key": "risks", "title": "Riesgos y mitigantes", "paragraphs": [
            {"text": "El principal cliente representa 31% de los ingresos.", "citations": [C("cim", 4, "representa 31% de los ingresos")]},
            {"text": "El principal cliente representa 45% de los ingresos.", "citations": [C("cim", 4, "representa 31% de los ingresos")]},
        ]},
    ],
}


@pytest.fixture
def store(tmp_path):
    import shutil

    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    return LocalStore(tmp_path)


@pytest.fixture
def fake_llm():
    return (
        FakeProvider()
        .add_json("ExtractedFinancials", FINANCIALS)
        .add_json("RiskReport", RISKS)
        .add_json("MarketReport", MARKET)
        .add_json("InvestmentMemo", MEMO)
    )
