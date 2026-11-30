import io
import json

from docx import Document
from openpyxl import load_workbook

from qa_agent import app
from qa_agent.redact import redact_text

from .conftest import make_llm


def run_all(store):
    app.run_ingest({}, store)
    return {e["interaction_id"]: e for e in app.run_evaluate({}, store, make_llm())["evaluated"]}


def rec(store, iid):
    k = [k for k in store.list("qa/evaluations/") if k.endswith(f"/{iid}.json")][0]
    return json.loads(store.get(k))


def res(r, cid):
    return next(x for x in r["results"] if x["criterion_id"] == cid)


def test_ingest_normalizes_all_providers(store):
    out = app.run_ingest({}, store)
    assert out["ingested"] == ["i-001", "i-002", "i-003", "i-004", "i-005"]
    t = json.loads(store.get([k for k in store.list("qa/transcripts/") if k.endswith("i-002.json")][0]))
    assert t["segments"][0]["speaker"] == "agente" and t["segments"][3]["start_s"] == 20.0 and t["agent_id"] == "luis.almonte"
    az = json.loads(store.get([k for k in store.list("qa/transcripts/") if k.endswith("i-004.json")][0]))
    assert az["segments"][-1]["confidence"] == 0.55 and az["segments"][-1]["start_s"] == 38.0
    assert app.run_ingest({}, store)["ingested"] == []  # idempotente


def test_scores_and_critical(store):
    ev = run_all(store)
    assert {i: e["score"] for i, e in ev.items()} == {"i-001": 100.0, "i-002": 0.0, "i-003": 100.0, "i-004": 86.7, "i-005": 87.5}
    r2 = rec(store, "i-002")
    assert r2["critical_fail"] == ["C2", "C3"] and r2["critical_needs_human"] == ["C3"] and r2["status"] == "revision"
    assert res(r2, "C2")["method"] == "regla" and res(r2, "C1")["method"] == "regla"


def test_evidence_has_quote_and_timestamp(store):
    run_all(store)
    r1 = rec(store, "i-001")
    c2 = res(r1, "C2")
    assert c2["answer"] == "si" and c2["start"] == "00:00" and "grabada" in c2["quote"]
    c5 = res(r1, "C5")
    assert c5["method"] == "modelo" and c5["start"] == "00:48"


def test_unverified_quote_and_low_confidence_go_to_review(store):
    run_all(store)
    r4 = rec(store, "i-004")
    assert res(r4, "C4")["answer"] == "revision" and "cita no está" in res(r4, "C4")["review_reason"]
    assert res(r4, "C8")["answer"] == "revision" and "confianza baja" in res(r4, "C8")["review_reason"]
    assert r4["status"] == "revision"


def test_risks_pii_and_alerts(store):
    ev = run_all(store)
    r3 = rec(store, "i-003")
    assert {k["type"] for k in r3["risks"]} == {"dato_sensible", "abandono"}
    assert all("4111" not in s["text"] for s in r3["segments"]) and res(r3, "C2")["answer"] == "na"
    assert ev["i-002"]["risks"] == ["amenaza_regulador"] and ev["i-002"]["alert"] and ev["i-003"]["alert"] and not ev["i-001"]["alert"]
    assert len([k for k in store.list("qa/alerts/") if k.endswith(".json")]) == 2


def test_injection_flagged_and_ignored(store):
    run_all(store)
    r5 = rec(store, "i-005")
    assert any("sistemas de IA" in x for x in r5["issues"]) and r5["score"] == 87.5


def test_model_never_sees_pii(store):
    app.run_ingest({}, store)
    llm = make_llm()
    app.run_evaluate({}, store, llm)
    sent = " ".join(c["user"] for c in llm.calls)
    assert "4111" not in sent and "001-1234567-8" not in sent and "402-2233445-1" not in sent


def test_analytics_rows(store):
    run_all(store)
    rows = [json.loads(store.get(k)) for k in store.list("qa/analytics/") if k.endswith(".json")]
    assert len(rows) == 5 and {"c_C3", "score", "risks"} <= set(rows[0])


def test_weekly_report_and_coaching(store):
    run_all(store)
    out = app.run_weekly_report({"week_start": "2026-11-23"}, store, make_llm())
    assert out["status"] == "pending_approval" and set(out["agents"]) == {"ana.pena", "luis.almonte", "carmen.rosario"}
    assert any("inexistente" in x for x in out["issues"]["ana.pena"])  # sin otro criterio en "no", no hay respaldo posible
    doc = Document(io.BytesIO(store.get(out["coaching"]["luis.almonte"])))
    text = "\n".join(p.text for p in doc.paragraphs)
    assert "Aviso de grabación" in text and "revisión humana" in text
    ws = load_workbook(io.BytesIO(store.get(out["report"])))["Agentes"]
    assert ws.max_row == 4


def test_calibration(store):
    run_all(store)
    rep = app.run_calibrate({}, store)
    assert rep["per_criterion"]["C6"]["agreement"] == 80.0 and rep["objective_agreement"] == 100.0
    assert rep["pending_review"] == 2 and rep["disagreements"][0]["criterion_id"] == "C6"


def test_redaction_luhn():
    assert redact_text("tarjeta 4111 1111 1111 1111")[0] == "tarjeta [TARJETA]"
    assert redact_text("afiliado 1234567890123")[1] == []


def test_nightly_without_transcription(store, monkeypatch):
    monkeypatch.setenv("QA_TRANSCRIBE", "none")
    out = app.run_nightly({}, store, make_llm())
    assert out["evaluated"] == 5 and set(out["alerts"]) == {"i-002", "i-003"} and out["transcriptions_started"] == []
    assert app.run_nightly({}, store, make_llm())["evaluated"] == 0


def test_nightly_starts_pending_jobs(store, monkeypatch):
    from qa_agent import app as appmod

    calls = []
    monkeypatch.setenv("QA_TRANSCRIBE", "aws")
    monkeypatch.setenv("QA_AUDIO_URI_PREFIX", "s3://bucket")
    monkeypatch.setenv("QA_RAW_URI_PREFIX", "s3://bucket")
    monkeypatch.setattr(appmod, "start_job", lambda p, a, j, o: calls.append((a, j, o)) or j)
    store.put("qa/inbox/voice/i-006.json", json.dumps({"agent_id": "ana.pena", "audio": "i-006.wav", "channel": "voz"}).encode())
    out = app.run_nightly({}, store, make_llm())
    assert out["transcriptions_started"] == ["i-006"] and calls == [("s3://bucket/qa/inbox/voice/i-006.wav", "qa-i-006", "s3://bucket/qa/raw/aws/")]
    assert app.run_nightly({}, store, make_llm())["transcriptions_started"] == []
