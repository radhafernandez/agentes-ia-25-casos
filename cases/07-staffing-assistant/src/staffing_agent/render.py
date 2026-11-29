"""Horario en Excel: cuadrícula persona x día, lista de asignaciones, brechas y horas con fórmulas."""

from __future__ import annotations

import io

from .optimizer import week_dates
from .schemas import Employee, Schedule

DAYS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]


def schedule_xlsx(s: Schedule, employees: list[Employee]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    def header(ws):
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="0B1F3A")
        ws.freeze_panes = "B2"

    dates = week_dates(s.week_start)
    wb = Workbook()
    g = wb.active
    g.title = "Horario"
    g.append(["Colaborador"] + [f"{DAYS[i]} {d[5:]}" for i, d in enumerate(dates)] + ["Horas"])
    for i, e in enumerate(employees, start=2):
        cells = []
        for d in dates:
            mine = [a for a in s.assignments if a.employee_id == e.id and a.date == d]
            cells.append("\n".join(f"{a.start}-{a.end} {a.location} ({a.skill})" for a in mine))
        g.append([e.name] + cells + [f"=SUMIFS(Asignaciones!I:I,Asignaciones!B:B,\"{e.id}\")"])
        for c in g[i][1:8]:
            c.alignment = Alignment(wrap_text=True, vertical="top")
            if c.value:
                c.fill = PatternFill("solid", fgColor="DDEBF7")
    header(g)
    g.column_dimensions["A"].width = 22
    for col in "BCDEFGH":
        g.column_dimensions[col].width = 26

    a = wb.create_sheet("Asignaciones")
    a.append(["Turno", "ID", "Colaborador", "Fecha", "Inicio", "Fin", "Sede", "Habilidad", "Horas", "Costo"])
    for x in s.assignments:
        a.append([x.shift_id, x.employee_id, x.employee, x.date, x.start, x.end, x.location, x.skill, x.hours, x.cost])
    n = len(s.assignments) + 1
    a.append(["Total", "", "", "", "", "", "", "", f"=SUM(I2:I{n})", f"=SUM(J2:J{n})"])
    header(a)
    a.auto_filter.ref = f"A1:J{n}"

    b = wb.create_sheet("Brechas")
    b.append(["Turno", "Fecha", "Sede", "Habilidad", "Faltan", "Motivo"])
    for x in s.gaps:
        b.append([x.shift_id, x.date, x.location, x.skill, x.missing, x.reason])
    header(b)
    b.column_dimensions["F"].width = 70

    v = wb.create_sheet("Controles")
    v.append(["Control", "Resultado"])
    v.append(["Estado del optimizador", s.status])
    v.append(["Violaciones de reglas", len(s.violations)])
    for msg in s.violations:
        v.append(["Violación", msg])
    if s.changes_vs_previous is not None:
        v.append(["Cambios frente al horario anterior", s.changes_vs_previous])
    header(v)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
