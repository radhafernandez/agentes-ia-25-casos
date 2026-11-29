"""Asignación de turnos con OR-Tools CP-SAT: elegibilidad, cobertura, descanso mínimo, horas y días por semana.

El modelo de lenguaje no asigna personas: propone o interpreta la demanda; este módulo decide y verifica.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from .schemas import Assignment, Employee, Gap, Rules, Schedule, Shift


def shift_window(s: Shift) -> tuple[datetime, datetime]:
    start = datetime.fromisoformat(f"{s.date}T{s.start}")
    end = datetime.fromisoformat(f"{s.date}T{s.end}")
    if end <= start:
        end += timedelta(days=1)
    return start, end


def hours(s: Shift) -> float:
    a, b = shift_window(s)
    return (b - a).total_seconds() / 3600


def is_available(emp_id: str, s: Shift, availability: dict[str, dict[str, tuple[str, str] | None]]) -> bool:
    """availability[emp][fecha] = (desde, hasta) o None (no disponible). Sin registro = disponible."""
    day = availability.get(emp_id, {})
    if s.date not in day:
        return True
    win = day[s.date]
    if win is None:
        return False
    a, b = shift_window(s)
    w_start = datetime.fromisoformat(f"{s.date}T{win[0]}")
    w_end = datetime.fromisoformat(f"{s.date}T{win[1]}")
    if w_end <= w_start:
        w_end += timedelta(days=1)
    return w_start <= a and b <= w_end


def eligibility(e: Employee, s: Shift, availability) -> str | None:
    """None si es elegible; si no, el motivo (para explicar brechas)."""
    if s.skill not in e.skills:
        return "habilidad"
    if s.certification and s.certification not in e.certifications:
        return "certificación"
    if s.location not in e.locations:
        return "ubicación"
    if not is_available(e.id, s, availability):
        return "disponibilidad"
    return None


def solve(employees: list[Employee], shifts: list[Shift], rules: Rules, availability: dict, week_start: str,
          previous: dict[tuple[str, str], bool] | None = None, time_limit: float = 20.0) -> Schedule:
    from ortools.sat.python import cp_model

    m = cp_model.CpModel()
    emp = {e.id: e for e in employees}
    x: dict[tuple[str, str], cp_model.IntVar] = {}
    for e in employees:
        for s in shifts:
            if eligibility(e, s, availability) is None:
                x[e.id, s.id] = m.NewBoolVar(f"x_{e.id}_{s.id}")
    short = {s.id: m.NewIntVar(0, s.headcount, f"short_{s.id}") for s in shifts}
    for s in shifts:
        m.Add(sum(x[e.id, s.id] for e in employees if (e.id, s.id) in x) + short[s.id] == s.headcount)

    win = {s.id: shift_window(s) for s in shifts}
    rest = timedelta(hours=rules.min_rest_hours)
    ordered = sorted(shifts, key=lambda s: win[s.id][0])
    for e in employees:
        mine = [s for s in ordered if (e.id, s.id) in x]
        # descanso mínimo entre turnos (incluye solapes)
        for i, a in enumerate(mine):
            for b in mine[i + 1:]:
                if win[b.id][0] >= win[a.id][1] + rest:
                    break
                m.Add(x[e.id, a.id] + x[e.id, b.id] <= 1)
        # horas por semana: el menor entre contrato y ley
        cap = min(e.max_hours_week, rules.max_hours_week)
        m.Add(sum(int(round(hours(s) * 60)) * x[e.id, s.id] for s in mine) <= int(cap * 60))
        # días trabajados por semana (descanso semanal)
        days = sorted({s.date for s in mine})
        worked = []
        for d in days:
            y = m.NewBoolVar(f"y_{e.id}_{d}")
            todays = [x[e.id, s.id] for s in mine if s.date == d]
            m.AddMaxEquality(y, todays)
            worked.append(y)
        if worked:
            m.Add(sum(worked) <= rules.max_days_week)

    cost_terms = [int(round(emp[eid].hourly_cost * hours(next(s for s in shifts if s.id == sid)) * 100)) * v for (eid, sid), v in x.items()]
    obj = [int(rules.shortage_penalty * 100) * short[s.id] for s in shifts] + cost_terms
    if previous:
        pen = int(rules.change_penalty * 100)
        for k, v in x.items():  # penaliza cambiar asignaciones previas (estabilidad del horario)
            obj.append(pen * (1 - v) if previous.get(k) else pen * v)
    m.Minimize(sum(obj))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_workers = 8
    status = solver.Solve(m)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return Schedule(week_start=week_start, status="sin_solucion", assignments=[], gaps=[], total_cost=0, hours_by_employee={}, violations=["el modelo no encontró solución"])

    shift_by_id = {s.id: s for s in shifts}
    assignments = []
    for (eid, sid), v in x.items():
        if solver.Value(v):
            s, e = shift_by_id[sid], emp[eid]
            h = hours(s)
            assignments.append(Assignment(shift_id=sid, employee_id=eid, employee=e.name, date=s.date, start=s.start, end=s.end,
                                          location=s.location, skill=s.skill, hours=h, cost=round(h * e.hourly_cost, 2)))
    gaps = []
    for s in shifts:
        miss = solver.Value(short[s.id])
        if miss:
            reasons = {}
            for e in employees:
                r = eligibility(e, s, availability)
                if r:
                    reasons[r] = reasons.get(r, 0) + 1
            eligible = sum(1 for e in employees if (e.id, s.id) in x)
            reason = f"{eligible} elegibles ocupados por reglas de horas o descanso" if eligible else f"sin elegibles ({reasons})"
            gaps.append(Gap(shift_id=s.id, date=s.date, location=s.location, skill=s.skill, missing=miss, reason=reason))
    assignments.sort(key=lambda a: (a.date, a.start, a.location, a.employee))
    sched = Schedule(
        week_start=week_start, status="optimo" if status == cp_model.OPTIMAL else "factible", assignments=assignments, gaps=gaps,
        total_cost=round(sum(a.cost for a in assignments), 2),
        hours_by_employee={e.id: round(sum(a.hours for a in assignments if a.employee_id == e.id), 2) for e in employees},
        violations=[],
    )
    sched.violations = check(sched, employees, shifts, rules, availability)
    if previous is not None:
        now = {(a.employee_id, a.shift_id) for a in assignments}
        before = {k for k, v in previous.items() if v}
        sched.changes_vs_previous = len(now ^ before)
    return sched


def check(sched: Schedule, employees: list[Employee], shifts: list[Shift], rules: Rules, availability: dict) -> list[str]:
    """Verificación independiente del horario (también sirve para horarios editados a mano)."""
    emp = {e.id: e for e in employees}
    sh = {s.id: s for s in shifts}
    out = []
    by_emp: dict[str, list] = {}
    for a in sched.assignments:
        e, s = emp.get(a.employee_id), sh.get(a.shift_id)
        if not e or not s:
            out.append(f"asignación desconocida {a.employee_id}/{a.shift_id}")
            continue
        if (r := eligibility(e, s, availability)) is not None:
            out.append(f"{e.name} no es elegible para {s.id} ({r})")
        by_emp.setdefault(e.id, []).append(s)
    for eid, ss in by_emp.items():
        e = emp[eid]
        ss.sort(key=lambda s: shift_window(s)[0])
        for a, b in zip(ss, ss[1:], strict=False):
            gap = (shift_window(b)[0] - shift_window(a)[1]).total_seconds() / 3600
            if gap < rules.min_rest_hours:
                out.append(f"{e.name}: descanso de {gap:.1f} h entre {a.id} y {b.id}")
        total = sum(hours(s) for s in ss)
        if total > min(e.max_hours_week, rules.max_hours_week) + 1e-6:
            out.append(f"{e.name}: {total:.1f} h en la semana")
        if len({s.date for s in ss}) > rules.max_days_week:
            out.append(f"{e.name}: trabaja {len({s.date for s in ss})} días")
    return out


def week_dates(week_start: str) -> list[str]:
    d = date.fromisoformat(week_start)
    return [(d + timedelta(days=i)).isoformat() for i in range(7)]
