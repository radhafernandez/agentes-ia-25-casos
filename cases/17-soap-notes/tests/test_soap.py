import io
import json

import pytest
from docx import Document

from soap_agent import app
from soap_agent.fhir import LocalFhirClient
from soap_agent.transcripts import from_gcp

from .conftest import make_llm


def gen(store, eid, mode="ok"):
    app.run_ingest({}, store)
    return app.run_generate({"encounter_id": eid}, store, make_llm(mode))


def rules(out):
    return {f["rule"] for f in out["findings"]}


def test_ingest_maps_speakers_and_skips_without_consent(store):
    out = app.run_ingest({}, store)
    assert out["ingested"] == ["e-001", "e-002"] and out["skipped"][0]["encounter_id"] == "e-003"
    t = json.loads(store.get([k for k in store.list("soap/transcripts/") if k.endswith("e-002.json")][0]))
    assert [s["speaker"] for s in t["segments"][:4]] == ["medico", "paciente", "medico", "paciente"] and t["doctor_assumed"] is False
    with pytest.raises(PermissionError):
        app.run_generate({"encounter_id": "e-003"}, store, make_llm())


def test_clean_notes_have_no_findings(store):
    for eid in ("e-001", "e-002"):
        out = gen(store, eid)
        assert out["status"] == "pendiente_firma" and out["findings"] == [], (eid, out["findings"])
    doc = Document(io.BytesIO(store.get(out["draft"])))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "Sofía Peña Díaz" in text and "Consentimiento para grabar" in text and "[00:58]" in "\n".join(c.text for t in doc.tables for r in t.rows for c in r.cells)


def test_verifier_catches_hallucinations(store):
    out = gen(store, "e-001", "errores")
    assert out["status"] == "requiere_correccion"
    assert {"medicamento_no_dicho", "medicamento_con_alergia", "dosis_no_dicha", "cifra_no_dicha", "negacion_invertida",
            "sin_respaldo", "cie10_no_catalogo", "diagnostico_sin_respaldo"} <= rules(out)
    crit = " ".join(out["critical"])
    assert "amoxicilina" in crit and "39" in crit


def test_sign_creates_fhir_drafts_and_deletes_audio(store):
    gen(store, "e-001")
    out = app.run_sign({"encounter_id": "e-001", "physician_id": "dr-medina"}, store)
    assert out["order_drafts"] == 3 and out["edit_ratio"] == 0.0 and out["audio_deleted"] == ["soap/audio/e-001.wav"]
    c = LocalFhirClient(store)
    dr = c.read("DocumentReference", out["document_reference"].split("/")[1])
    assert dr["docStatus"] == "final" and dr["type"]["coding"][0]["code"] == "11506-3"
    mr = [r for (t, _), r in c.res.items() if t == "MedicationRequest"]
    assert {m["status"] for m in mr} == {"draft"} and {m["medicationCodeableConcept"]["text"] for m in mr} == {"azitromicina", "acetaminofén"}
    assert not store.list("soap/audio/e-001")


def test_sign_rules(store):
    gen(store, "e-001", "errores")
    base = {"encounter_id": "e-001", "physician_id": "dr-medina"}
    with pytest.raises(PermissionError):
        app.run_sign({**base, "physician_id": "dr-otro"}, store)
    with pytest.raises(ValueError, match="corrija"):
        app.run_sign(base, store)
    out = app.run_sign({**base, "final_text": "S: odinofagia. P: azitromicina 500 mg por 3 días.", "acknowledged_critical": True}, store)
    assert out["edit_ratio"] > 0.3 and out["order_drafts"] == 0


def test_purge_audio_by_retention(store):
    out = app.run_purge_audio({"today": "2026-12-10", "retention_days": 7}, store)
    assert sorted(out["deleted"]) == ["soap/audio/e-001.wav", "soap/audio/e-002.wav", "soap/audio/e-003.wav"]
    assert app.run_purge_audio({"today": "2026-11-29", "retention_days": 7}, store)["deleted"] == []


def test_report_error(store):
    out = app.run_report_error({"encounter_id": "e-001", "physician_id": "dr-medina", "category": "omision", "description": "faltó la dosis"}, store)
    assert out["sla_horas"] == 24 and json.loads(store.get(out["key"]))["category"] == "omision"


def test_gcp_normalizer_groups_words_and_assumes_doctor():
    raw = {"results": [{"alternatives": [{"words": [
        {"word": "Buenas", "startOffset": "0.1s", "endOffset": "0.4s", "speakerLabel": "2", "confidence": 0.9},
        {"word": "tardes", "startOffset": "0.4s", "endOffset": "0.8s", "speakerLabel": "2", "confidence": 0.8},
        {"word": "Hola", "startOffset": "1.0s", "endOffset": "1.3s", "speakerLabel": "1", "confidence": 0.9}]}]}]}
    segs, assumed = from_gcp(raw)
    assert assumed and [s.text for s in segs] == ["Buenas tardes", "Hola"] and segs[0].speaker == "medico" and segs[0].confidence == 0.85


def test_process_generates_new_notes(store):
    out = app.run_process({}, store, make_llm())
    assert [n["encounter_id"] for n in out["notes"]] == ["e-001", "e-002"] and all(n["status"] == "pendiente_firma" for n in out["notes"])
    assert app.run_process({}, store, make_llm())["notes"] == []


def test_signing_is_not_an_agent_action_and_uses_mapped_identity(store, monkeypatch):
    import importlib.util
    from pathlib import Path

    assert "sign_note" not in app.ACTIONS and app.run_sign not in app.ACTIONS.values()
    assert "run_sign" not in {t.__name__ for t in app.TOOLS + app.ADK_TOOLS}
    gen(store, "e-001")
    spec = importlib.util.spec_from_file_location("clinician", Path(__file__).resolve().parents[1] / "scripts" / "clinician.py")
    clinician = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(clinician)
    monkeypatch.setenv("AGENT_CLOUD", "local")
    monkeypatch.setattr("agentkit.storage.get_store", lambda: store)
    with pytest.raises(PermissionError):  # identidad fuera del mapa de profesionales
        clinician.main(["sign", "--encounter", "e-001", "--approver", "otra.persona@clinica.example"])
    assert clinician.main(["sign", "--encounter", "e-001", "--approver", "dra.medina@clinica.example"]) == 0
    signed = json.loads(store.get("soap/notes/e-001/firmado.json"))
    assert signed["physician_id"] == "dr-medina" and signed["signed_by"] == "dra.medina@clinica.example"
