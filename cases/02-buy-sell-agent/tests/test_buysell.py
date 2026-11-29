import json

import pytest

from buysell_agent import app
from buysell_agent.analytics import surprises
from buysell_agent.compliance import BarrierStore, InformationBarrierError
from buysell_agent.edgar import EdgarClient, html_to_text
from buysell_agent.schemas import EarningsExtraction, Profile

from .conftest import EXTRACTION


def test_surprises_computed_in_code():
    s = {x.metric: x for x in surprises(EarningsExtraction.model_validate(EXTRACTION), {"revenue": 1210, "eps_diluted": 1.35})}
    assert s["revenue"].surprise_pct == pytest.approx(30 / 1210)
    assert s["eps_diluted"].surprise_pct == pytest.approx(0.07 / 1.35)
    assert s["ebitda"].surprise_pct is None


def test_buy_profile_code_overrides_model_on_quant_pillars(store, buy_llm, monkeypatch):
    monkeypatch.setenv("AGENT_PROFILE", "buy")
    out = app.run_analysis({"ticker": "ACME", "period": "Q3 FY2026"}, store=store, llm=buy_llm)
    assert out["verdict"] == "debilita"  # el modelo dijo "confirma" pero el margen 15 % < 16 %
    key = [k for k in store.list("outputs/buy/ACME") if k.endswith("resultado.json")][0]
    res = json.loads(store.get(key))
    status = {p["pillar_id"]: p["status"] for p in res["thesis_check"]["pillars"]}
    assert status == {"P1": "confirma", "P2": "invalida", "P3": "confirma"}
    assert res["verification_rate"] == 1.0


def test_sell_profile_blocks_missing_disclaimers(store, sell_llm, monkeypatch):
    monkeypatch.setenv("AGENT_PROFILE", "sell")
    out = app.run_analysis({"ticker": "ACME", "period": "Q3 FY2026"}, store=store, llm=sell_llm)
    assert out["compliance_blocked"] is True
    assert out["artifact"].endswith("nota.docx")
    # Las sorpresas citadas (+2.5 %, +5.2 %) se aceptan porque vienen del cálculo del sistema
    assert out["verification_rate"] == 1.0


def test_information_barrier(store):
    store.put("ib/pipeline-deals.txt", b"confidencial")
    sell = BarrierStore(store, Profile.sell)
    with pytest.raises(InformationBarrierError):
        sell.get("ib/pipeline-deals.txt")
    assert all(not k.startswith("ib/") for k in sell.list(""))
    assert BarrierStore(store, Profile.buy).get("ib/pipeline-deals.txt") == b"confidencial"


def test_edgar_requires_user_agent(monkeypatch):
    monkeypatch.delenv("SEC_USER_AGENT", raising=False)
    with pytest.raises(RuntimeError):
        EdgarClient()


def test_html_to_text():
    assert html_to_text("<p>Revenue&nbsp;up</p><script>x()</script><p>EPS</p>") == "Revenue up\nEPS"


def test_scan_coverage_skips_storage_sources(store, monkeypatch):
    monkeypatch.setenv("AGENT_PROFILE", "buy")
    monkeypatch.setenv("SEC_USER_AGENT", "Pruebas pruebas@ejemplo.com")
    out = app.scan_coverage(store=store)
    assert out == {"processed": [], "errors": []}
