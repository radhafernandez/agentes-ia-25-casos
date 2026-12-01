import io
import json

import pytest
from openpyxl import load_workbook

from staffing_agent import app, data
from staffing_agent.optimizer import check, shift_window, solve
from staffing_agent.schemas import Employee, Rules, Shift

from .conftest import R_AUSENCIA, R_CANDIDATOS, R_INVALIDA, R_TURNO, WEEK, make_llm


def test_weekly_plan_respects_rules_and_explains_gaps(store):
    out = app.run_plan_week({"week_start": WEEK}, store)
    assert out["solver"] == "optimo" and out["violations"] == []
    gaps = {g["shift_id"]: g for g in out["gaps"]}
    assert "T047" in gaps and "sin elegibles" in gaps["T047"]["reason"]  # técnico de Punta Cana no disponible el sábado
    sched = data.current_schedule(store, WEEK)
    hours = sched.hours_by_employee
    emps = {e.id: e for e in data.employees(store)}
    assert all(h <= min(emps[k].max_hours_week, 44) for k, h in hours.items())
    wb = load_workbook(io.BytesIO(store.get(out["workbook"])))
    assert wb.sheetnames == ["Horario", "Asignaciones", "Brechas", "Controles"]
    assert str(wb["Horario"]["I2"].value).startswith("=SUMIFS(")
    assert json.loads(store.get(f"staffing/schedules/{WEEK}/aprobacion.json"))["approver_role"] == "supervisor_operaciones"


def test_certification_and_availability_window_enforced(store):
    app.run_plan_week({"week_start": WEEK}, store)
    sched = data.current_schedule(store, WEEK)
    wed_fortinet = [a for a in sched.assignments if a.date == "2026-12-09" and a.location == "Santiago" and a.skill == "tecnico_redes"]
    assert [a.employee_id for a in wed_fortinet] == ["E04"]  # único con certificación fortinet
    assert not any(a.employee_id == "E09" and a.date == "2026-12-08" and a.start < "12:00" for a in sched.assignments)


def test_absence_reoptimizes_with_few_changes(store):
    app.run_plan_week({"week_start": WEEK}, store)
    out = app.run_request({"text": R_AUSENCIA, "week_start": WEEK}, store, make_llm())
    sched = data.current_schedule(store, WEEK)
    assert not any(a.employee_id == "E02" and a.date in ("2026-12-09", "2026-12-10") for a in sched.assignments)
    assert out["violations"] == [] and out["changes_vs_previous"] <= 8
    notes = json.loads(store.get(f"staffing/schedules/{WEEK}/notificaciones.json"))
    assert any("cancelado" in n["message"] for n in notes if n["employee_id"] == "E02")


def test_new_shift_request_is_added_and_covered(store):
    app.run_plan_week({"week_start": WEEK}, store)
    out = app.run_request({"text": R_TURNO, "week_start": WEEK}, store, make_llm())
    assert out["parsed"]["shifts"][0]["id"].startswith("REQ-2026-12-12-SAN")
    sched = data.current_schedule(store, WEEK)
    assert len([a for a in sched.assignments if a.shift_id.startswith("REQ-")]) == 2


def test_candidates_and_invalid_request(store):
    app.run_plan_week({"week_start": WEEK}, store)
    out = app.run_request({"text": R_CANDIDATOS, "week_start": WEEK}, store, make_llm())
    assert {c["id"] for c in out["candidates"]} == {"E04", "E08"}
    bad = app.run_request({"text": R_INVALIDA, "week_start": WEEK}, store, make_llm())
    assert bad["status"] == "rechazada" and any("sede desconocida" in p for p in bad["problems"])


def test_rest_rule_blocks_back_to_back_shifts():
    e = Employee(id="A", name="A B", skills=["s"], locations=["L"], max_hours_week=44, hourly_cost=1)
    night = Shift(id="N", date="2026-12-07", start="15:00", end="23:00", location="L", skill="s", headcount=1)
    early = Shift(id="M", date="2026-12-08", start="07:00", end="15:00", location="L", skill="s", headcount=1)
    sched = solve([e], [night, early], Rules(), {}, WEEK)
    assert len(sched.assignments) == 1 and len(sched.gaps) == 1
    assert shift_window(Shift(id="X", date="2026-12-07", start="22:00", end="06:00", location="L", skill="s", headcount=1))[1].day == 8


def test_independent_checker_detects_manual_violations(store):
    app.run_plan_week({"week_start": WEEK}, store)
    sched = data.current_schedule(store, WEEK)
    first = sched.assignments[0]
    sched.assignments.append(first.model_copy(update={"employee_id": "E06", "employee": "Pedro Almonte"}))
    msgs = check(sched, data.employees(store), data.demand(store, WEEK), data.rules(store), data.availability(store))
    assert msgs  # Pedro no tiene la habilidad o queda sin descanso


def test_week_validation(store):
    from datetime import date

    assert date.fromisoformat(app._week("next")).weekday() == 0
    with pytest.raises(ValueError):
        app.run_plan_week({"week_start": "2026-12-08"}, store)  # martes


def _supervisor():
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location("supervisor", Path(__file__).resolve().parents[1] / "scripts" / "supervisor.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_schedule_is_approved_only_by_supervisor_identity(store, monkeypatch):
    assert app.decide_schedule not in app.ACTIONS.values()
    assert "decide_schedule" not in {t.__name__ for t in app.TOOLS + app.ADK_TOOLS}
    app.run_plan_week({"week_start": WEEK}, store)
    sup = _supervisor()
    monkeypatch.setenv("AGENT_CLOUD", "local")
    monkeypatch.setattr("agentkit.storage.get_store", lambda: store)
    with pytest.raises(SystemExit):
        sup.main(["approve", "--week", WEEK])  # sin identidad
    assert sup.main(["approve", "--week", WEEK, "--approver", "supervisora.ops@empresa.example"]) == 0
    approved = json.loads(store.get(f"staffing/schedules/{WEEK}/aprobado.json"))
    notes = json.loads(store.get(f"staffing/schedules/{WEEK}/notificaciones_aprobadas.json"))
    assert approved["approved_by"] == "supervisora.ops@empresa.example" and notes["messages"]
    assert app.approval_status(store, WEEK)["approved_is_current"] is True
    with pytest.raises(ValueError):  # una decisión no se reescribe
        sup.main(["reject", "--week", WEEK, "--comment", "x", "--approver", "otra@empresa.example"])


def test_reoptimizing_after_approval_needs_new_approval_and_diffs_against_approved(store, monkeypatch):
    app.run_plan_week({"week_start": WEEK}, store)
    app.decide_schedule(store, WEEK, True, "supervisora.ops@empresa.example")
    app.run_request({"text": R_AUSENCIA, "week_start": WEEK}, store, make_llm())
    status = app.approval_status(store, WEEK)
    assert status["decision"] == "pending" and status["approved_is_current"] is False
    out = app.decide_schedule(store, WEEK, True, "supervisora.ops@empresa.example")
    notes = json.loads(store.get(f"staffing/schedules/{WEEK}/notificaciones_aprobadas.json"))["messages"]
    assert out["notifications"] == len(notes) and any("cancelado" in n["message"] for n in notes if n["employee_id"] == "E02")
    with pytest.raises(PermissionError):
        app.decide_schedule(store, WEEK, False, " ")
