import io
import json

import pytest
from openpyxl import load_workbook

from protocol_agent import app

from .conftest import make_llm

SID = "cardio-dr-201"


def process_all(store, mode="ok"):
    return app.run_check_new_versions({}, store, make_llm(mode))


def spec(store, v):
    return json.loads(store.get(f"protocols/{SID}/{v}/salidas/spec.json"))


def test_extraction_v1(store):
    r = app.run_process_version({"study_id": SID, "version": "v1.0"}, store, make_llm())
    assert r["criteria"] == 9 and r["visits"] == 6
    assert r["issues"] == ["el documento contiene texto dirigido a sistemas de IA (tratado como dato)"]
    s = spec(store, "v1.0")["spec"]
    v1 = s["visits"][0]
    assert v1["day"] == -14 and v1["window_minus"] == 7 and "consentimiento informado" in v1["procedures"]


def test_amendment_diff(store):
    out = process_all(store)
    assert [p["version"] for p in out["processed"]] == ["v1.0", "v2.0"]
    ch = json.loads(store.get(f"protocols/{SID}/v2.0/salidas/cambios.json"))
    got = {(c["kind"], c["ref"], c["change"]) for c in ch["changes"]}
    assert ("criterio", "I3", "modificado") in got and ("criterio", "E5", "agregado") in got
    assert ("visita", "V4", "día o ventana") in got
    assert ("procedimiento", "V1", "agregado") in got and ("procedimiento", "V3", "agregado") in got
    assert ("concomitante", "permitida", "modificada") in got
    assert any("C99" in i for i in ch["issues"]) and any("monitor" in i for i in ch["issues"])
    assert len(ch["changes"]) == 6


def test_extraction_errors_are_caught(store):
    r = app.run_process_version({"study_id": SID, "version": "v1.0"}, store, make_llm("errores"))
    issues = " | ".join(r["issues"])
    assert "E9: cita no encontrada" in issues and "V4: día o ventana [90]" in issues and "I3: regla de precalificación inválida" in issues
    s = spec(store, "v1.0")["spec"]
    assert next(c for c in s["criteria"] if c["id"] == "I3")["rule"]["type"] == "manual"


def test_calendar_formulas(store):
    r = app.run_process_version({"study_id": SID, "version": "v2.0"}, store, make_llm())
    wb = load_workbook(io.BytesIO(store.get(r["files"]["calendario"])))
    calc = wb["Calculadora de fechas"]
    assert calc["C4"].value == "=$B$1+(-14)" and calc["C6"].value == "=$B$1+(28)" and calc["D7"].value == "=C7-5"
    cal = wb["Calendario"]
    assert cal["E3"].value == "-5/+5"
    chk = load_workbook(io.BytesIO(store.get(r["files"]["elegibilidad"])))["Elegibilidad"]
    assert any(str(c.value).startswith("=IF(AND(COUNTIFS") for row in chk.iter_rows() for c in row)


def test_qa_with_citations_and_escalation(store):
    ok = app.run_ask({"study_id": SID, "question": "¿Se permite la metformina?"}, store, make_llm())
    assert ok["answerable"] and ok["citations"][0]["page"] == 3 and ok["version"] == "v2.0"
    partial = app.run_ask({"study_id": SID, "question": "¿Cuál es la dosis del fármaco?"}, store, make_llm())
    assert len(partial["citations"]) == 1 and "descartadas" in partial["issues"][0]
    no = app.run_ask({"study_id": SID, "question": "¿Se permite la vacuna contra la influenza?"}, store, make_llm())
    assert not no["answerable"] and "monitor" in no["answer"]


def test_prescreen(store):
    process_all(store)
    out = app.run_prescreen({"study_id": SID, "patient_ids": ["c-01", "c-02", "c-03", "c-04", "c-05"], "today": "2026-11-30"}, store)
    rows = {r["patient_id"]: r for r in out["rows"]}
    assert out["candidates"] == ["c-01", "c-02", "c-05"]
    assert rows["c-03"]["reasons"][0].startswith("E5")  # inicio reciente de dapagliflozina (nuevo en la enmienda)
    assert {r.split(":")[0] for r in rows["c-04"]["reasons"]} == {"I2", "E1", "E3"}
    assert "I3" in rows["c-05"]["to_verify"] and "I5" in rows["c-01"]["to_verify"]


def test_prescreen_requires_ethics_and_explicit_list(store):
    process_all(store)
    with pytest.raises(ValueError):
        app.run_prescreen({"study_id": SID, "patient_ids": []}, store)
    cfg = store.get(f"protocols/{SID}/study.yaml").decode().replace("prescreen_approved: true", "prescreen_approved: false")
    store.put(f"protocols/{SID}/study.yaml", cfg.encode())
    with pytest.raises(PermissionError):
        app.run_prescreen({"study_id": SID, "patient_ids": ["c-01"]}, store)


def test_notification(store, monkeypatch):
    import httpx

    sent = []
    monkeypatch.setenv("NOTIFY_WEBHOOK_URL", "https://chat.example/webhook")
    monkeypatch.setattr(httpx, "post", lambda url, json, timeout: sent.append(json) or httpx.Response(200, request=httpx.Request("POST", url)))
    out = process_all(store)
    assert out["processed"][1]["changes"] == 6 and "Enmienda 1" in sent[0]["text"]
