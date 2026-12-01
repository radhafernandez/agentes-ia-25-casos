import io
import json
from datetime import date, timedelta

import pytest
from openpyxl import load_workbook

from training_agent import app
from training_agent.learning import INTERVAL_DAYS

from .conftest import COURSE, make_llm


def _built(store):
    app.run_build_course({"course_id": COURSE, "version": "2026.12"}, store, make_llm())


def test_course_build_validates_citations_and_questions(store):
    out = app.run_build_course({"course_id": COURSE, "version": "2026.12"}, store, make_llm())
    assert out["status"] == "borrador" and out["modules"] == 2
    assert out["questions"] == 5  # 7 propuestas: se descartan "todas las anteriores" y una cita inexistente
    raw = json.loads(store.get(f"training/courses/{COURSE}/course.json"))
    reasons = {r["reason"] for r in raw["course"]["rejected"]}
    assert "opciones 'todas/ninguna de las anteriores' no permitidas" in reasons and "cita no encontrada en la página" in reasons
    assert any("15" in r.get("summary", "") for r in raw["course"]["rejected"])  # resumen con cifra sin respaldo
    ids = [q["id"] for m in raw["course"]["modules"] for q in m["content"]["questions"]]
    assert ids[0] == f"{COURSE}-M1-Q1" and len(set(ids)) == len(ids)


def test_learners_cannot_use_draft_course(store):
    _built(store)
    with pytest.raises(PermissionError):
        app.run_start_quiz({"learner_id": "ag001", "course_id": COURSE}, store)


def test_quiz_grading_spaced_repetition_and_certification(store):
    _built(store)
    app.run_publish({"course_id": COURSE, "approver": "jefa.calidad"}, store)
    today = date(2026, 12, 7)
    quiz = app.run_start_quiz({"learner_id": "ag001", "course_id": COURSE, "n": 10}, store, today)
    assert len(quiz["questions"]) == 5 and "correct_index" not in quiz["questions"][0]
    course = json.loads(store.get(f"training/courses/{COURSE}/course.json"))["course"]
    key = {q["id"]: q["correct_index"] for m in course["modules"] for q in m["content"]["questions"]}
    answers = dict(key)
    first = next(iter(answers))
    answers[first] = (answers[first] + 1) % 4
    r1 = app.run_submit({"learner_id": "ag001", "course_id": COURSE, "answers": answers}, store, today)
    assert r1["score"] == 0.8 and not r1["certified"]  # 80 % pero dominio insuficiente aún
    wrong = next(x for x in r1["results"] if not x["correct"])
    assert wrong["box"] == 1 and wrong["citation"]["quote"]
    st = json.loads(store.get(f"training/learners/ag001/{COURSE}.json"))
    assert st["due"][first] == (today + timedelta(days=INTERVAL_DAYS[1])).isoformat()
    for k in range(1, 3):  # repasos posteriores con todo correcto
        app.run_submit({"learner_id": "ag001", "course_id": COURSE, "answers": key}, store, today + timedelta(days=k * 7))
    st = json.loads(store.get(f"training/learners/ag001/{COURSE}.json"))
    assert st["certified_at"] is not None
    assert len(store.list("training/xapi/")) == 3 * 6  # 5 respuestas + 1 resultado por intento
    rep = app.run_report({"course_id": COURSE}, store)
    ws = load_workbook(io.BytesIO(store.get(rep["report"])))["Avance"]
    assert rep["certified"] == 1 and ws["F2"].value == "=D2/E2"


def test_due_questions_come_first(store):
    _built(store)
    app.run_publish({"course_id": COURSE, "approver": "x"}, store)
    today = date(2026, 12, 7)
    course = json.loads(store.get(f"training/courses/{COURSE}/course.json"))["course"]
    qs = [q for m in course["modules"] for q in m["content"]["questions"]]
    wrong = {qs[2]["id"]: (qs[2]["correct_index"] + 1) % 4}
    app.run_submit({"learner_id": "ag002", "course_id": COURSE, "answers": wrong}, store, today)
    nxt = app.run_start_quiz({"learner_id": "ag002", "course_id": COURSE, "n": 2}, store, today + timedelta(days=1))
    assert nxt["questions"][0]["id"] == qs[2]["id"]


def test_tutor_answers_with_citation_or_escalates(store):
    ok = app.get_answer("¿Cuál es el plazo para responder un reclamo?", COURSE, store, make_llm())
    assert not ok.escalate and ok.citations
    esc = app.get_answer("¿Cuántos días de vacaciones tengo?", COURSE, store, make_llm())
    assert esc.escalate and not esc.citations


def test_ids_are_validated(store):
    with pytest.raises(ValueError):
        app.run_start_quiz({"learner_id": "../otro", "course_id": COURSE}, store)


def test_publish_is_not_an_agent_action_and_requires_identity(store, monkeypatch):
    assert "publish_course" not in app.ACTIONS and app.run_publish not in app.ACTIONS.values()
    assert {t.__name__ for t in app.TOOLS}.isdisjoint({"run_publish", "publish_course"})
    assert [t.__name__ for t in app.ADK_TOOLS] == ["ask_tutor", "progress_report"]  # sin sesión del colaborador en Google Cloud y Azure
    _built(store)
    with pytest.raises(PermissionError):
        app.run_publish({"course_id": COURSE, "approver": " "}, store)


def test_owner_script_publishes_with_local_identity(store, monkeypatch):
    import importlib.util
    from pathlib import Path

    _built(store)
    monkeypatch.setenv("AGENT_CLOUD", "local")
    spec = importlib.util.spec_from_file_location("owner", Path(__file__).resolve().parents[1] / "scripts" / "owner.py")
    owner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(owner)
    monkeypatch.setattr("agentkit.storage.get_store", lambda: store)
    with pytest.raises(SystemExit):
        owner.main(["publish", "--course", COURSE])  # sin identidad: no publica
    assert owner.main(["publish", "--course", COURSE, "--approver", "jefa.calidad"]) == 0
    raw = json.loads(store.get(f"training/courses/{COURSE}/course.json"))
    assert raw["status"] == "publicado" and raw["approved_by"] == "jefa.calidad"
