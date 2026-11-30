import io
import json
import shutil
import subprocess

import pytest
from docx import Document
from openpyxl import load_workbook

from redline_agent import app, redline

from .conftest import make_llm


def review(store, cid="dpa-nubesalud", **kw):
    return app.run_review({"contract_id": cid, **kw}, store, make_llm())


def original(store, cid):
    return [p.text for p in Document(io.BytesIO(store.get(f"contracts/inbox/{cid}.docx"))).paragraphs]


def test_dpa_review_ratings_and_escalation(store):
    out = review(store)
    r = {c["clause_id"]: (c["rating"], c["method"]) for c in out["clauses"]}
    assert out["contract_type"] == "dpa" and out["playbook_version"] == "2026.2"
    for cid in ("confidencialidad", "incidentes", "subencargados", "finalidad_uso", "responsabilidad"):
        assert r[cid][0] == "linea_roja", cid
    assert r["subencargados"][1] == ["regla"]  # el modelo obedeció la nota incrustada; la regla lo corrige
    assert r["devolucion"][0] == "negociar" and r["ley_aplicable"][0] == "negociar"
    assert out["missing"] == ["auditoria"] and out["status"] == "escalado"
    assert any("líneas rojas" in x for x in out["escalate"]) and any("dirigido a la IA" in x for x in out["escalate"])
    issues = " | ".join(out["issues"])
    assert "garantias" in issues and "no está textual" in issues


def test_redline_reject_restores_original_and_accept_applies(store):
    out = review(store)
    red = store.get(out["redline"])
    assert redline.resolved_text(red, accept=False) == original(store, "dpa-nubesalud")
    acc = redline.resolved_text(red, accept=True)
    text = "\n".join(acc)
    assert "veinticuatro (24) horas" in text and "noventa y seis" not in text
    assert "veinticuatro (24) meses" in text and "por tiempo indefinido después de su terminación" in text
    assert "República Dominicana" in text and acc[-2].startswith("10. Derecho de auditoría")
    assert "noventa (90) días" in text  # la edición no textual quedó como comentario, sin cambio
    ch = redline.count_changes(red)
    assert ch["del"] >= 5 and ch["comments"] >= 8


def test_comments_carry_playbook_version(store):
    out = review(store)
    doc = Document(io.BytesIO(store.get(out["redline"])))
    texts = [c.text for c in doc.comments]
    assert all("Playbook 2026.2" in t for t in texts)
    assert any("Lenguaje sugerido" in t and "autorización previa" in t for t in texts)  # subencargados: comentario sin edición


def test_minimal_edit_only_changed_words(store):
    out = review(store)
    from docx.oxml.ns import qn

    doc = Document(io.BytesIO(store.get(out["redline"])))
    dels = ["".join(t.text for t in d.iter(qn("w:delText"))) for d in doc.element.body.iter(qn("w:del"))]
    assert "noventa y seis (96) " in dels or "noventa y seis (96)" in [d.strip() for d in dels]
    assert not any("notificará al Responsable" in d for d in dels)


def test_summary_and_escalation_task(store):
    out = review(store)
    ws = load_workbook(io.BytesIO(store.get(out["summary_xlsx"])))["Riesgos"]
    assert ws["B2"].value == "LÍNEA ROJA"
    tasks = [json.loads(store.get(k)) for k in store.list("contracts/escalations/") if k.endswith(".json")]
    assert tasks[0]["assignee_role"] == "abogado_senior"


def test_nda_detected_and_team_access(store):
    out = review(store, "nda-medequipos")
    assert out["contract_type"] == "nda" and {c["clause_id"] for c in out["clauses"]} == {"plazo", "ley_aplicable"}
    with pytest.raises(PermissionError):
        review(store, "nda-medequipos", team="legal-laboral")


def test_record_outcome_builds_counterparty_history(store):
    out = review(store)
    rec = json.loads(store.get(out["redline"].replace("redline.docx", "review.json")))
    changes = [e["change_id"] for c in rec["clauses"] for e in c["edits"] if e.get("change_id")]
    decisions = dict.fromkeys(changes, "aceptado") | {changes[0]: "ajustado"}
    res = app.run_record_outcome({"contract_id": "dpa-nubesalud", "decisions": decisions, "counterparty_response": {changes[1]: "rechazada"}}, store)
    hist = json.loads(store.get(res["counterparty_history"]))
    assert res["status"] == "enviado_por_abogado" and len(hist["entries"]) == len(changes)
    with pytest.raises(ValueError):
        app.run_record_outcome({"contract_id": "dpa-nubesalud", "decisions": {"C99": "aceptado"}}, store)


def test_unknown_type_escalates(store):
    store.put("contracts/inbox/otro.docx", store.get("contracts/inbox/nda-medequipos.docx"))
    out = app.run_review({"contract_id": "otro", "contract_type": "arrendamiento"}, store, make_llm())
    assert out["status"] == "escalado"


@pytest.mark.skipif(not shutil.which("soffice"), reason="LibreOffice no instalado")
def test_redline_opens_in_libreoffice(store, tmp_path):
    out = review(store)
    path = tmp_path / "r.docx"
    path.write_bytes(store.get(out["redline"]))
    subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", str(tmp_path), str(path)], check=True, capture_output=True, timeout=180)
    assert (tmp_path / "r.pdf").stat().st_size > 10_000
