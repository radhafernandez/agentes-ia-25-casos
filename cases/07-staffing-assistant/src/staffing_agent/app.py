"""Definición del caso 7 para los runtimes.

Almacenamiento:
  staffing/employees.csv                  id,name,skills,certifications,locations,max_hours_week,hourly_cost,contract (listas con ;)
  staffing/availability.csv               employee_id,date,available,from,to
  staffing/demand/<lunes>.csv             id,date,start,end,location,skill,headcount,certification
  staffing/rules.yaml                     max_hours_week, min_rest_hours, max_days_week, penalizaciones
  staffing/schedules/<lunes>/             schedule.json, horario.xlsx, aprobacion.json, notificaciones.json (vista previa)
  staffing/schedules/<lunes>/             aprobado.json y notificaciones_aprobadas.json: solo los escribe el supervisor
                                          con scripts/supervisor.py y su identidad; el envío de la Fase 3 lee únicamente estos
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import UTC, date, datetime

from agentkit import prompts
from agentkit.guardrails import wrap_untrusted
from agentkit.hitl import ApprovalRequest, Decision
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import data
from .optimizer import eligibility, hours, solve, week_dates
from .render import schedule_xlsx
from .schemas import Schedule, StaffRequest

AGENT_NAME = "staffing-agent"
DESCRIPTION = "Planifica turnos con optimización y reglas laborales, gestiona ausencias y busca candidatos por habilidad."
APPROVAL_REQUIRED: set[str] = set()  # aprueba el supervisor con scripts/supervisor.py y su identidad (fuera del agente)
INSTRUCTIONS = prompts.load(__file__, "chat")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _week(ws: str) -> str:
    """Lunes AAAA-MM-DD, o 'next' para el próximo lunes (trabajos programados)."""
    if ws == "next":
        from datetime import timedelta

        today = date.today()
        return (today + timedelta(days=7 - today.weekday())).isoformat()
    if not _DATE.match(ws or "") or date.fromisoformat(ws).weekday() != 0:
        raise ValueError("week_start debe ser un lunes en formato AAAA-MM-DD")
    return ws


def _save(store: BlobStore, sched: Schedule, employees, reason: str) -> dict:
    base = f"staffing/schedules/{sched.week_start}"
    previous = data.current_schedule(store, sched.week_start)
    store.put(f"{base}/schedule.json", sched.model_dump_json(indent=2).encode(), "application/json")
    xlsx = store.put(f"{base}/horario.xlsx", schedule_xlsx(sched, employees), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    notes = notifications(previous, sched)
    store.put(f"{base}/notificaciones.json", json.dumps(notes, ensure_ascii=False, indent=2).encode(), "application/json")
    flags = [f"Brecha {g.shift_id}: faltan {g.missing} ({g.reason})" for g in sched.gaps] + sched.violations
    approval = ApprovalRequest(case="07-staffing-assistant", artifact_uri=xlsx, approver_role="supervisor_operaciones",
                               summary=f"{reason}: {len(sched.assignments)} asignaciones, costo {sched.total_cost:,.2f}", risk_flags=flags)
    store.put(f"{base}/aprobacion.json", approval.model_dump_json(indent=2).encode(), "application/json")
    return {"status": "pending_approval", "solver": sched.status, "workbook": xlsx, "assignments": len(sched.assignments),
            "gaps": [g.model_dump() for g in sched.gaps], "violations": sched.violations, "total_cost": sched.total_cost,
            "changes_vs_previous": sched.changes_vs_previous, "notifications": len(notes)}


def notifications(previous: Schedule | None, new: Schedule) -> list[dict]:
    """Mensajes deterministas para quienes tienen turnos nuevos o cancelados (se envían tras la aprobación)."""
    before = {(a.employee_id, a.shift_id): a for a in (previous.assignments if previous else [])}
    after = {(a.employee_id, a.shift_id): a for a in new.assignments}
    out = []
    for k in sorted(set(after) - set(before)):
        a = after[k]
        out.append({"employee_id": a.employee_id, "message": f"Hola {a.employee.split()[0]}, tienes turno el {a.date} de {a.start} a {a.end} en {a.location}."})
    for k in sorted(set(before) - set(after)):
        a = before[k]
        out.append({"employee_id": a.employee_id, "message": f"Hola {a.employee.split()[0]}, tu turno del {a.date} de {a.start} a {a.end} en {a.location} fue cancelado."})
    return out


def _approved(store: BlobStore, ws: str) -> dict | None:
    try:
        return json.loads(store.get(f"staffing/schedules/{ws}/aprobado.json"))
    except Exception:
        return None


def approval_status(store: BlobStore, ws: str) -> dict:
    """Estado de la aprobación de la semana: pendiente, aprobado o rechazado, y si lo aprobado es el horario vigente."""
    base = f"staffing/schedules/{ws}"
    try:
        req = ApprovalRequest.model_validate_json(store.get(f"{base}/aprobacion.json"))
    except Exception:
        return {"decision": "sin_horario"}
    out = {"decision": req.decision.value, "decided_by": req.decided_by,
           "decided_at": req.decided_at.isoformat() if req.decided_at else None, "comment": req.comment}
    approved = _approved(store, ws)
    if approved:
        current = hashlib.sha256(store.get(f"{base}/schedule.json")).hexdigest()
        out["approved_is_current"] = approved.get("schedule_sha256") == current
    return out


def decide_schedule(store: BlobStore, week_start: str, approve: bool, approver: str, comment: str | None = None) -> dict:
    """Decisión del supervisor sobre el horario propuesto. La llama scripts/supervisor.py con la identidad de la nube.

    Al aprobar, congela el horario (aprobado.json, con su hash) y genera las notificaciones contra el último horario
    aprobado (notificaciones_aprobadas.json), que es lo único que lee el envío. No es herramienta ni acción del agente.
    """
    if not (approver or "").strip():
        raise PermissionError("aprobar o rechazar requiere la identidad del supervisor (scripts/supervisor.py)")
    ws = _week(week_start)
    base = f"staffing/schedules/{ws}"
    req = ApprovalRequest.model_validate_json(store.get(f"{base}/aprobacion.json"))
    req = req.decide(Decision.approved if approve else Decision.rejected, by=approver, comment=comment)
    out = {"week_start": ws, "decision": req.decision.value, "decided_by": approver}
    if approve:
        raw = store.get(f"{base}/schedule.json")
        sched = Schedule.model_validate(json.loads(raw))
        previous = _approved(store, ws)
        prev_sched = Schedule.model_validate(previous["schedule"]) if previous else None
        now = datetime.now(UTC).isoformat()
        notes = notifications(prev_sched, sched)
        store.put(f"{base}/aprobado.json", json.dumps({"approved_by": approver, "approved_at": now, "schedule_sha256": hashlib.sha256(raw).hexdigest(),
                                                      "schedule": json.loads(raw)}, ensure_ascii=False, indent=2).encode(), "application/json")
        store.put(f"{base}/notificaciones_aprobadas.json", json.dumps({"approved_by": approver, "approved_at": now, "messages": notes},
                                                                      ensure_ascii=False, indent=2).encode(), "application/json")
        out["notifications"] = len(notes)
    store.put(f"{base}/aprobacion.json", req.model_dump_json(indent=2).encode(), "application/json")
    return out


def run_plan_week(payload: dict, store: BlobStore | None = None) -> dict:
    """Genera el horario óptimo de la semana y deja la solicitud de aprobación del supervisor."""
    store = store or get_store()
    ws = _week(payload["week_start"])
    emps = data.employees(store)
    sched = solve(emps, data.demand(store, ws), data.rules(store), data.availability(store), ws)
    return _save(store, sched, emps, "Horario semanal")


def run_absence(payload: dict, store: BlobStore | None = None) -> dict:
    """Registra una ausencia y reoptimiza minimizando cambios respecto al horario vigente."""
    store = store or get_store()
    ws = _week(payload["week_start"])
    emps = data.employees(store)
    if payload["employee_id"] not in {e.id for e in emps}:
        raise ValueError("employee_id inexistente")
    dates = [d for d in payload["dates"] if d in week_dates(ws)]
    data.add_unavailability(store, payload["employee_id"], dates)
    current = data.current_schedule(store, ws)
    previous = {(a.employee_id, a.shift_id): True for a in current.assignments} if current else None
    sched = solve(emps, data.demand(store, ws), data.rules(store), data.availability(store), ws, previous=previous)
    return _save(store, sched, emps, f"Ausencia de {payload['employee_id']} ({', '.join(dates)})")


def parse_request(text: str, ws: str, store: BlobStore, llm) -> tuple[StaffRequest, list[str]]:
    emps = data.employees(store)
    catalog = {"semana": week_dates(ws), "habilidades": sorted({s for e in emps for s in e.skills}),
               "certificaciones": sorted({c for e in emps for c in e.certifications}), "sedes": sorted({loc for e in emps for loc in e.locations}),
               "colaboradores": [{"id": e.id, "nombre": e.name} for e in emps]}
    req = llm.generate_json(prompts.load(__file__, "parse_request"), f"Catálogo:\n{json.dumps(catalog, ensure_ascii=False)}\n\nSolicitud:\n{wrap_untrusted(text, 'solicitud')}", StaffRequest)
    problems = []
    for i, s in enumerate(req.shifts, 1):
        s.id = f"REQ-{s.date}-{s.location[:3].upper()}-{i}"
        if s.date not in catalog["semana"]:
            problems.append(f"fecha fuera de la semana: {s.date}")
        if s.skill not in catalog["habilidades"]:
            problems.append(f"habilidad desconocida: {s.skill}")
        if s.location not in catalog["sedes"]:
            problems.append(f"sede desconocida: {s.location}")
        if s.certification and s.certification not in catalog["certificaciones"]:
            problems.append(f"certificación desconocida: {s.certification}")
        if not (0 < hours(s) <= 12):
            problems.append(f"duración inválida en {s.id}")
    if req.absence and req.absence.employee_id not in {e.id for e in emps}:
        problems.append(f"colaborador desconocido: {req.absence.employee_id}")
    return req, problems


def run_request(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Interpreta una solicitud en lenguaje natural, la valida contra el catálogo real y aplica ausencia, nuevo turno o búsqueda de candidatos."""
    store = store or get_store()
    ws = _week(payload["week_start"])
    req, problems = parse_request(payload["text"], ws, store, llm or get_provider())
    if problems:
        return {"status": "rechazada", "problems": problems, "parsed": req.model_dump()}
    if req.kind == "ausencia" and req.absence:
        return {"parsed": req.model_dump(), **run_absence({"week_start": ws, "employee_id": req.absence.employee_id, "dates": req.absence.dates}, store)}
    if req.kind == "nuevo_turno":
        shifts = data.demand(store, ws) + req.shifts
        data.save_demand(store, ws, shifts)
        current = data.current_schedule(store, ws)
        previous = {(a.employee_id, a.shift_id): True for a in current.assignments} if current else None
        emps = data.employees(store)
        sched = solve(emps, shifts, data.rules(store), data.availability(store), ws, previous=previous)
        return {"parsed": req.model_dump(), **_save(store, sched, emps, f"Nuevos turnos: {', '.join(s.id for s in req.shifts)}")}
    return {"parsed": req.model_dump(), "candidates": json.loads(find_candidates(req.skill or "", req.date or ws, req.location or "", store=store))}


# ------------------------------------------------------------------ herramientas
def find_candidates(skill: str, date_: str, location: str = "", certification: str = "", store: BlobStore | None = None) -> str:
    """Colaboradores elegibles para un turno, con horas ya asignadas en la semana.

    Args:
        skill: habilidad requerida.
        date_: fecha AAAA-MM-DD.
        location: sede (vacío para cualquiera).
        certification: certificación requerida o vacío.
    """
    from datetime import timedelta

    from .schemas import Shift

    store = store or get_store()
    d = date.fromisoformat(date_)
    ws = (d - timedelta(days=d.weekday())).isoformat()
    sched = data.current_schedule(store, ws)
    avail = data.availability(store)
    out = []
    for e in data.employees(store):
        for loc in ([location] if location else e.locations):
            probe = Shift(id="probe", date=date_, start="08:00", end="16:00", location=loc, skill=skill, headcount=1, certification=certification or None)
            if eligibility(e, probe, avail) is None:
                h = sum(a.hours for a in sched.assignments if a.employee_id == e.id) if sched else 0
                busy = bool(sched and any(a.employee_id == e.id and a.date == date_ for a in sched.assignments))
                out.append({"id": e.id, "name": e.name, "location": loc, "hours_week": h, "free_that_day": not busy, "hourly_cost": e.hourly_cost})
                break
    return json.dumps(sorted(out, key=lambda c: (not c["free_that_day"], c["hours_week"], c["hourly_cost"])), ensure_ascii=False)


def get_schedule(week_start: str, employee_id: str = "") -> str:
    """Horario vigente de la semana, opcionalmente de un colaborador.

    Args:
        week_start: lunes AAAA-MM-DD.
        employee_id: id del colaborador o vacío.
    """
    store = get_store()
    ws = _week(week_start)
    s = data.current_schedule(store, ws)
    if not s:
        return "No hay horario para esa semana: ejecute plan_week."
    rows = [a.model_dump() for a in s.assignments if not employee_id or a.employee_id == employee_id]
    return json.dumps({"status": s.status, "approval": approval_status(store, ws), "assignments": rows,
                       "gaps": [g.model_dump() for g in s.gaps]}, ensure_ascii=False)


def coverage_report(week_start: str) -> str:
    """Cobertura, brechas, costo y horas por colaborador de la semana.

    Args:
        week_start: lunes AAAA-MM-DD.
    """
    s = data.current_schedule(get_store(), _week(week_start))
    if not s:
        return "No hay horario para esa semana."
    return json.dumps({"total_cost": s.total_cost, "gaps": [g.model_dump() for g in s.gaps], "hours_by_employee": s.hours_by_employee,
                       "violations": s.violations}, ensure_ascii=False)


def submit_request(text: str, week_start: str) -> str:
    """Procesa una solicitud en lenguaje natural (nuevo turno, ausencia o búsqueda de candidatos) y reoptimiza si aplica.

    Args:
        text: solicitud (ej. 'Ana Pérez estará de licencia el miércoles y jueves').
        week_start: lunes AAAA-MM-DD de la semana afectada.
    """
    return json.dumps(run_request({"text": text, "week_start": week_start}), ensure_ascii=False, default=str)


def plan_week(week_start: str) -> str:
    """Genera el horario óptimo de la semana a partir de la demanda cargada.

    Args:
        week_start: lunes AAAA-MM-DD.
    """
    return json.dumps(run_plan_week({"week_start": week_start}), ensure_ascii=False)


TOOLS = [get_schedule, coverage_report, find_candidates, submit_request, plan_week]
ADK_TOOLS = TOOLS
ACTIONS = {"plan_week": run_plan_week, "absence": run_absence, "request": run_request}
# Fuera de ACTIONS y TOOLS a propósito (la ejecuta el supervisor con scripts/supervisor.py y su identidad): decide_schedule


def prepare_session(payload: dict) -> None:
    return None
