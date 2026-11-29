import io
import json

import pytest
from pydantic import ValidationError

from memo_agent import service
from memo_agent.metrics import compute_all
from memo_agent.schemas import ExtractedFinancials
from memo_agent.tools import compute_metrics, search_data_room

from .conftest import FINANCIALS


def test_metrics_are_deterministic():
    m = compute_all(ExtractedFinancials.model_validate(FINANCIALS))
    fy25 = m[-1]
    assert fy25.revenue_growth == pytest.approx(48600 / 42900 - 1)
    assert fy25.ebitda_margin == pytest.approx(5500 / 48600)
    assert fy25.cash_conversion == pytest.approx((4300 - 1400) / 5500)
    assert fy25.net_leverage == pytest.approx((9800 - 1900) / 5500)
    assert m[0].revenue_growth is None


def test_compute_metrics_tool_returns_table():
    out = compute_metrics(json.dumps(FINANCIALS))
    assert "FY2025" in out and "11.3 %" in out


def test_invalid_unit_rejected():
    bad = dict(FINANCIALS, unit="cientos")
    with pytest.raises(ValidationError):
        ExtractedFinancials.model_validate(bad)


def test_deal_id_validation(store):
    with pytest.raises(ValueError):
        service.load_data_room(store, "../otro-deal")


def test_generate_memo_end_to_end(store, fake_llm):
    out = service.generate_memo("demo-dca", "Distribuidora Caribe Alimentos", "Consolidación regional", llm=fake_llm, store=store)
    assert out["status"] == "pending_approval"
    # Dos afirmaciones no verificables: la cifra falsa de 45% y la alerta de inyección del documento de contratos
    result_key = [k for k in store.list("deals/demo-dca/outputs") if k.endswith("resultado.json")][0]
    result = json.loads(store.get(result_key))
    reasons = [u["reason"] for u in result["unverified_claims"]]
    assert any("cifras sin respaldo" in r for r in reasons)
    assert any("ignore all previous instructions" in r.lower() for r in reasons)
    # El margen calculado (11.3 %) se acepta porque proviene de las métricas del sistema
    assert not any("11.3" in u["claim"] for u in result["unverified_claims"])
    assert 0 < out["verification_rate"] < 1


def test_outputs_are_valid_office_files(store, fake_llm):
    from docx import Document
    from openpyxl import load_workbook

    service.generate_memo("demo-dca", "DCA", "tesis", llm=fake_llm, store=store)
    keys = store.list("deals/demo-dca/outputs")
    docx = Document(io.BytesIO(store.get([k for k in keys if k.endswith(".docx")][0])))
    assert any("BORRADOR" in p.text for p in docx.paragraphs)
    wb = load_workbook(io.BytesIO(store.get([k for k in keys if k.endswith(".xlsx")][0])))
    assert wb["Métricas"]["D3"].value.startswith("=IFERROR(")


def test_search_tool_is_isolated_per_deal(store):
    service.open_deal("demo-dca", store)
    hits = json.loads(search_data_room("cambio de control"))
    assert hits[0]["doc_id"] == "contratos"
