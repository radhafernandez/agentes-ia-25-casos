import io
import json

import pytest
from openpyxl import load_workbook

from filings_agent import app
from filings_agent.analysis import diff_risks
from filings_agent.schemas import RiskFactor
from filings_agent.sections import split_sections

from .conftest import K24, MDA, make_llm


def _result(store, ticker="ACME", form="10-K", end="2025-12-31"):
    return json.loads(store.get(f"filings/{ticker}/{form}/{end}/extraction.json"))


def test_10k_full_extraction(store, source):
    llm = make_llm()
    out = app.run_extract_filing({"ticker": "acme", "form": "10-K", "fiscal_year": 2025}, store, llm, source)
    assert out["accession"] == "0009999001-26-000004"
    assert sorted(out["new_risks"]) == ["Changes in tariffs and trade policy could increase our costs.",
                                        "Cybersecurity incidents could disrupt operations and expose us to liability."]
    assert out["removed_risks"] == ["Lingering effects of the COVID-19 pandemic could affect our operations."]
    assert out["status"] == "needs_review"  # el MD&A trae una línea de inyección de instrucciones
    x = _result(store)
    assert x["facts"]["revenue"]["value"] == 4_962_000_000 and x["facts"]["revenue"]["concept"] == "us-gaap:Revenues"
    assert x["derived"]["revenue_yoy"] == pytest.approx(0.0764, abs=1e-4)
    assert x["derived"]["free_cash_flow"] == 480_000_000
    assert all(c["passed"] for c in x["checks"])
    assert x["security_alerts"] and x["invalid_citations"] == []
    assert len(x["mda"]["drivers"]) == 2 and x["mda"]["legal_proceedings"]
    wb = load_workbook(io.BytesIO(store.get(out["workbook"])))
    assert wb.sheetnames == ["Cifras XBRL", "Derivadas", "Factores de riesgo", "MD&A", "Controles"]
    assert str(wb["Derivadas"]["B2"].value).startswith("='Cifras XBRL'!")
    rows = store.get("filings/ACME/10-K/2025-12-31/facts.jsonl").decode().strip().split("\n")
    assert len(rows) > 16 and json.loads(rows[0])["accession"] == "0009999001-26-000004"


def test_risk_cache_avoids_reextraction(store, source):
    llm = make_llm()
    app.run_extract_filing({"ticker": "ACME", "form": "10-K", "fiscal_year": 2024}, store, llm, source)
    calls = len(llm.calls)
    app.run_extract_filing({"ticker": "ACME", "form": "10-K", "fiscal_year": 2025}, store, llm, source)
    risk_docs = [c["user"] for c in llm.calls[calls:] if c["schema"] == "RiskFactors"]
    assert len(risk_docs) == 1 and K24 not in risk_docs[0]


def test_10q_uses_quarter_and_skips_short_risk_section(store, source):
    llm = make_llm()
    out = app.run_extract_filing({"ticker": "ACME", "form": "10-Q", "period_end": "2025-09-30"}, store, llm, source)
    assert out["risk_factors"] == 0 and not any(c["schema"] == "RiskFactors" for c in llm.calls)
    x = _result(store, form="10-Q", end="2025-09-30")
    assert x["facts"]["revenue"]["value"] == 1_262_000_000 and x["facts"]["revenue"]["period_start"] == "2025-07-01"
    assert x["derived"]["revenue_yoy"] == pytest.approx(1262 / 1180 - 1, abs=1e-6)


def test_unsupported_number_in_mda_is_dropped(store, source):
    llm = make_llm()
    bad = json.loads(json.dumps(MDA["ACME-10-K-2025-12-31"]))
    bad["outlook"][0]["text"] = "La gerencia espera crecimiento de 12% en 2026."
    llm.on_json("MdaAnalysis", lambda s, u: bad)
    app.run_extract_filing({"ticker": "ACME", "form": "10-K", "fiscal_year": 2025}, store, llm, source)
    x = _result(store)
    assert x["mda"]["outlook"] == [] and any("12" in i["reason"] for i in x["invalid_citations"])


def test_statements_pdf_path(store):
    out = app.run_extract_statements({"key": "statements/inbox/cementos-norte-2025.txt"}, store, make_llm())
    assert out["status"] == "pending_approval" and out["failed_checks"] == [] and out["invalid_citations"] == 0
    assert out["derived"]["free_cash_flow"] == 2310400 - 1140000


def test_statement_value_not_in_quote_is_nulled(store):
    from .conftest import STATEMENTS

    llm = make_llm()
    st = json.loads(json.dumps(STATEMENTS))
    st["total_assets"]["value"] = 18450000  # no coincide con la cita
    llm.on_json("FinancialStatements", lambda s, u: st)
    out = app.run_extract_statements({"key": "statements/inbox/cementos-norte-2025.txt"}, store, llm)
    assert out["invalid_citations"] == 1 and "activos_igual_pasivos_mas_patrimonio" in out["failed_checks"]


def test_batch_is_idempotent(store, source):
    llm = make_llm()
    first = app.run_batch({}, store, llm, source)
    assert len(first["processed"]) == 2 and not first["errors"]
    second = app.run_batch({}, store, llm, source)
    assert second["processed"] == [] and len(second["skipped"]) == 2


def test_sections_ignore_table_of_contents():
    text = "Item 1A. Risk Factors 8\nItem 7. MD&A 24\nPART I\nItem 1A. Risk Factors\n" + "riesgo " * 300 + "\nItem 7. Management's Discussion\n" + "ventas " * 200
    s = split_sections(text, "10-K")
    assert len(s["risk_factors"]) > 1500 and s["mdna"].startswith("Item 7. Management")


def test_diff_risks_tolerates_rewording():
    def rf(t):
        return RiskFactor.model_validate({"title": t, "category": "otro", "summary": "x", "citation": {"doc_id": "d", "page": 1, "quote": t}})

    d = diff_risks([rf("Our indebtedness could limit our financial flexibility.")], [rf("Our indebtedness could limit our flexibility.")], "acc")
    assert d.persisting and not d.new and not d.removed


def test_input_validation(store):
    with pytest.raises(ValueError):
        app.run_extract_filing({"ticker": "../x", "form": "10-K"}, store, make_llm())
    with pytest.raises(ValueError):
        app.run_extract_statements({"key": "otro/archivo.txt"}, store, make_llm())
