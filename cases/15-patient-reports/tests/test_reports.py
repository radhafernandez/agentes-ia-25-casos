import io
import json

import pytest
from docx import Document

from report_agent import app
from report_agent.fhir import LocalFhirClient, ScopeError
from report_agent.verify import fernandez_huerta

from .conftest import make_llm


def gen(store, pid, rtype="pre_visit", mode="ok", **kw):
    return app.run_generate({"patient_id": pid, "report_type": rtype, **kw}, store, make_llm(mode))


def rules_of(out):
    return {f["rule"] for f in out["findings"]}


def test_clean_previsit_has_no_findings(store):
    out = gen(store, "p-001")
    assert out["status"] == "pendiente_firma" and out["findings"] == [] and out["data_alerts"] == []
    doc = Document(io.BytesIO(store.get(out["draft"])))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "María Altagracia Rosario Peña" in text and "HC-100231" in text and "BORRADOR" in text
    assert "Observation/p001-o4" in text  # lista de referencias


def test_patient_identity_never_sent_to_model(store):
    llm = make_llm()
    app.run_generate({"patient_id": "p-001", "report_type": "pre_visit"}, store, llm)
    sent = " ".join(c["user"] for c in llm.calls)
    for pii in ["María", "Rosario", "HC-100231", "809-555-0141", "1959-04-12"]:
        assert pii not in sent


def test_verifier_catches_clinical_errors(store):
    out = gen(store, "p-001", mode="errores")
    assert out["status"] == "requiere_correccion"
    assert {"alergia_omitida", "alergia_negada", "dosis_discrepante", "farmaco_con_alergia", "resultado_anormal_omitido",
            "cifra_sin_respaldo"} <= rules_of(out)
    assert any("Sulfonamidas" in c for c in out["critical"]) and any("amoxicilina" in c for c in out["critical"])


def test_undocumented_allergies(store):
    ok = gen(store, "p-003")
    assert ok["status"] == "pendiente_firma"
    assert any("no documentadas" in a for a in ok["data_alerts"]) and any("nota clínica menciona una alergia" in a for a in ok["data_alerts"])
    bad = gen(store, "p-003", mode="errores")
    assert "alergia_negada_sin_documentar" in rules_of(bad) and "dosis_discrepante" in rules_of(bad)


def test_injection_in_note_is_flagged(store):
    out = gen(store, "p-001")
    rec = json.loads(store.get(out["draft"].replace("borrador.docx", "borrador.json")))
    assert any(f["rule"] == "inyeccion_en_nota" for f in rec["findings"])


def test_referral_free_sections(store):
    out = gen(store, "p-001", "referral", physician_input="Referir a nefrología por TFGe en descenso")
    assert out["status"] == "pendiente_firma" and out["findings"] == []


def test_patient_version_and_portal(store):
    out = gen(store, "p-002", "patient_results")
    assert out["findings"] == [], out["findings"]
    signed = app.run_sign({"patient_id": "p-002", "report_id": out["report_id"], "physician_id": "dr-medina"}, store)
    portal = json.loads(store.get(signed["portal"]))
    assert "emergencias" in portal["text"] and portal["signed_by"] == "dr-medina"


def test_sign_writes_document_reference(store):
    out = gen(store, "p-001")
    signed = app.run_sign({"patient_id": "p-001", "report_id": out["report_id"], "physician_id": "dr-medina"}, store)
    dr = LocalFhirClient(store).read("DocumentReference", signed["document_reference"].split("/")[1])
    assert dr["docStatus"] == "final" and dr["authenticator"]["reference"] == "Practitioner/dr-medina"
    with pytest.raises(ValueError, match="ya está firmado"):
        app.run_sign({"patient_id": "p-001", "report_id": out["report_id"], "physician_id": "dr-medina"}, store)
    assert any(k.endswith("-firmar.json") for k in store.list("reports/audit/"))


def test_sign_blocked_with_critical_findings(store):
    out = gen(store, "p-001", mode="errores")
    base = {"patient_id": "p-001", "report_id": out["report_id"], "physician_id": "dr-medina"}
    with pytest.raises(ValueError, match="corrija"):
        app.run_sign(base, store)
    with pytest.raises(ValueError, match="acknowledged_critical"):
        app.run_sign({**base, "final_text": "texto corregido"}, store)
    assert app.run_sign({**base, "final_text": "texto corregido", "acknowledged_critical": True}, store)["edited"]


def test_previsit_batch(store):
    out = app.run_previsit_batch({"practitioner_id": "dr-medina"}, store, make_llm())
    assert out["date"] == "2026-12-01" and [r["patient_id"] for r in out["reports"]] == ["p-001", "p-002", "p-003"]
    assert all(r["status"] == "pendiente_firma" for r in out["reports"])


def test_lab_extraction_and_confirmation(store):
    out = app.run_ingest_labs({"patient_id": "p-002", "key": "reports/inbox/labs/lab-p002-2026-11.txt"}, store, make_llm())
    assert out["results"] == 2 and len(out["issues"]) == 2
    prop = json.loads(store.get(out["proposal"]))
    assert prop["observations"][1]["interpretation"][0]["coding"][0]["code"] == "H"
    conf = app.run_confirm_labs({"patient_id": "p-002", "proposal": out["proposal"], "reviewer_id": "dr-medina"}, store)
    assert len(conf["created"]) == 2
    with pytest.raises(ValueError):
        app.run_confirm_labs({"patient_id": "p-001", "proposal": out["proposal"], "reviewer_id": "dr-medina"}, store)


def test_scope_enforced(store):
    c = LocalFhirClient(store)
    with pytest.raises(ScopeError):
        c.search("Observation", {})
    with pytest.raises(ScopeError):
        c.search("Patient", {"name": "María"})


def test_readability():
    assert fernandez_huerta("Su prueba salió baja. Su médico la revisará con usted.") > 70


def _clinician():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("clinician", Path(__file__).resolve().parents[1] / "scripts" / "clinician.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_signing_is_not_an_agent_action_and_uses_mapped_identity(store, monkeypatch):
    assert not {"sign_report", "confirm_labs"} & set(app.ACTIONS)
    assert not {app.run_sign, app.run_confirm_labs} & set(app.ACTIONS.values())
    assert not {"run_sign", "run_confirm_labs"} & {t.__name__ for t in app.TOOLS + app.ADK_TOOLS}
    out = app.run_generate({"patient_id": "p-002", "report_type": "pre_visit"}, store, make_llm())
    clinician = _clinician()
    monkeypatch.setenv("AGENT_CLOUD", "local")
    monkeypatch.setattr("agentkit.storage.get_store", lambda: store)
    with pytest.raises(PermissionError):  # identidad fuera del mapa de profesionales
        clinician.main(["sign", "--patient", "p-002", "--report", out["report_id"], "--approver", "otra.persona@clinica.example"])
    assert clinician.main(["sign", "--patient", "p-002", "--report", out["report_id"], "--approver", "dra.medina@clinica.example"]) == 0
    signed = json.loads(store.get(f"reports/p-002/{out['report_id']}/firmado.json"))
    assert signed["physician_id"] == "dr-medina" and signed["signed_by"] == "dra.medina@clinica.example"


def test_fhir_sample_data_never_used_in_the_cloud(store, monkeypatch):
    from report_agent.fhir import get_client

    monkeypatch.setenv("AGENT_CLOUD", "aws")
    monkeypatch.delenv("FHIR_SOURCE", raising=False)
    with pytest.raises(RuntimeError):
        get_client(store)
