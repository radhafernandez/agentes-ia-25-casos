import io
import json

import pytest
from openpyxl import load_workbook

from tender_agent import app, evaluation

from .conftest import TID, make_llm


def _res(store):
    key = [k for k in store.list(f"tenders/{TID}/outputs/") if k.endswith("resultado.json")][0]
    return {r["bidder"]: r for r in json.loads(store.get(key))["results"]}, json.loads(store.get(key))["issues"]


def test_tender_spec(store):
    out = app.run_analyze_tender({"tender_id": TID}, store, make_llm())
    assert out == {"criteria": 5, "required_docs": 3, "budget": 6000000, "issues": []}


def test_full_evaluation(store):
    out = app.run_evaluate({"tender_id": TID}, store, make_llm())
    assert [r["bidder"] for r in out["ranking"]] == ["gamma-digital", "alfa-tech", "delta-soluciones"]
    res, issues = _res(store)
    assert res["beta-sistemas"]["disqualified"] and "garantía insuficiente" in res["beta-sistemas"]["reasons"][0]
    assert res["gamma-digital"]["technical"]["C4"] == 10  # propuesto 12, máximo 10
    assert res["gamma-digital"]["economic"] == 50 and res["alfa-tech"]["economic"] == pytest.approx(36.11)
    assert any("anormalmente baja" in f for f in res["gamma-digital"]["flags"])
    assert any("muy similar" in f for f in res["delta-soluciones"]["flags"]) and any("muy similar" in f for f in res["alfa-tech"]["flags"])
    assert any("Certificación TSS" in f for f in res["delta-soluciones"]["flags"])  # subsanable: alerta, no descalifica
    assert any("sistemas de IA" in x for x in issues["delta-soluciones"])
    wb = load_workbook(io.BytesIO(store.get(out["comparison"])))
    ws = wb["Cuadro comparativo"]
    formulas = [str(c.value) for row in ws.iter_rows(min_row=2) for c in row if str(c.value).startswith("=ROUND")]
    assert formulas and "MINIFS" in formulas[0]


def test_tss_citation_not_in_offer_marks_missing(store):
    app.run_evaluate({"tender_id": TID}, store, make_llm())
    res, issues = _res(store)
    assert any("sin evidencia" in x for x in issues["delta-soluciones"])


def test_price_must_be_verifiable():
    assert evaluation.value_in_quote(5400000, "monto total ofertado RD$5,400,000.00")
    assert not evaluation.value_in_quote(5400000, "monto total ofertado RD$5,500,000.00")


def test_similarity():
    a = evaluation.shingles("uno dos tres cuatro cinco seis siete ocho nueve diez")
    assert evaluation.jaccard(a, a) == 1.0 and evaluation.jaccard(a, evaluation.shingles("otra cosa distinta por completo y sin relación alguna aquí")) == 0
