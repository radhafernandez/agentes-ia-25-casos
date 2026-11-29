import io
import json

from openpyxl import load_workbook

from dd_agent import app, kyc
from dd_agent.rules import evaluate, load_playbook
from dd_agent.schemas import Classification, ContractTerms, DocType, Extraction, Field_

from .conftest import DEAL, make_llm


def _ext(doc_type, counterparty, **terms):
    return Extraction(
        doc_id="d1", summary="",
        classification=Classification(doc_type=doc_type, counterparty=counterparty, confidence=0.9),
        contract=ContractTerms(**{k: Field_(value=v) for k, v in terms.items()}),
    )


def test_playbook_materiality_changes_severity():
    pb = load_playbook()
    ext = _ext(DocType.customer_contract, "Cliente X", change_of_control_clause=True, change_of_control_consent_required=True, liability_cap="12 meses")
    assert [f.rule_id for f in evaluate([ext], pb, {"Cliente X": 0.25})] == ["COC-MAT"]
    assert [f.rule_id for f in evaluate([ext], pb, {"Cliente X": 0.02})] == ["COC"]


def test_playbook_missing_cap_and_unlimited():
    pb = load_playbook()
    assert [f.rule_id for f in evaluate([_ext(DocType.supplier_contract, "P")], pb)] == ["NO-CAP"]
    assert [f.rule_id for f in evaluate([_ext(DocType.supplier_contract, "P", liability_cap="Ilimitada")], pb)] == ["UNLIMITED-LIAB"]


def test_full_dd_on_sample_dataroom(store):
    out = app.run_due_diligence({"deal_id": DEAL}, store=store, llm=make_llm())
    assert out["status"] == "pending_approval"
    assert out["documents"] == 4 and out["invalid_citations"] == 0
    key = [k for k in store.list(f"deals/{DEAL}/outputs") if k.endswith("resultado.json")][0]
    res = json.loads(store.get(key))
    rules = sorted(f["rule_id"] for f in res["findings"])
    assert rules == sorted(["COC-MAT", "UNLIMITED-LIAB", "LIT-UNPROV", "EXCL", "EXPIRY-SOON", "ASSIGN", "ASSIGN", "COC", "LIT-OPEN"])
    assert [f["severity"] for f in res["findings"][:3]] == ["roja"] * 3
    assert any(a["doc_id"] == "litigio-laboral-perez" for a in res["security_alerts"])
    wb = load_workbook(io.BytesIO(store.get(out["issue_list"])))
    ws = wb["Issue list"]
    assert ws.max_row == 10 and ws.data_validations.dataValidation


def test_cache_makes_rerun_idempotent(store):
    llm = make_llm()
    app.run_due_diligence({"deal_id": DEAL}, store=store, llm=llm)
    first = len(llm.calls)
    app.run_due_diligence({"deal_id": DEAL}, store=store, llm=llm)
    assert len(llm.calls) - first == 1  # solo el reporte; extracciones desde caché


def test_bad_citation_is_nulled(store):
    llm = make_llm()
    from .conftest import CONTRACTS, FLOTA

    bad = json.loads(json.dumps(CONTRACTS[FLOTA]))
    bad["liability_cap"]["citation"]["quote"] = "texto que no existe en el contrato"
    llm.on_json("ContractTerms", lambda s, u, _o=llm._json_fn["ContractTerms"]: bad if f"doc_id={FLOTA}" in u else _o(s, u))
    out = app.run_due_diligence({"deal_id": DEAL}, store=store, llm=llm)
    assert out["invalid_citations"] == 1
    assert "Responsabilidad ilimitada" not in out["red_flags"]


def test_kyc_screening(store):
    hit = app.kyc_screen_action({"name": "Delta Sur Trading", "country": "PA"}, store=store)
    assert hit["sanctions_hits"] and hit["requires_human_review"] and hit["risk_rating"] == "alto"
    clean = app.kyc_screen_action({"name": "Farmacias Unidas, S.R.L.", "country": "DO"}, store=store)
    assert not clean["sanctions_hits"]


def test_name_normalization():
    assert kyc.normalize_name("Delta Sur Trading, S.R.L.") == kyc.normalize_name("delta sur trading")
    assert kyc.similarity("Ivan Petrov Morales", "Morales Ivan Petrov") == 1.0


def test_deal_id_validation():
    import pytest

    with pytest.raises(ValueError):
        app._deal("../otro-deal")
