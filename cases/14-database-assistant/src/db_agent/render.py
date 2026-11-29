"""Salidas en Excel: resultado de una consulta (con el SQL ejecutado) y revisión de rendimiento (con la migración propuesta)."""

from __future__ import annotations

import io

from .schemas import IndexSuggestion

_HEAD = {"bold": True, "color": "FFFFFF"}


def _header(ws):
    from openpyxl.styles import Font, PatternFill

    for c in ws[1]:
        c.font = Font(**_HEAD)
        c.fill = PatternFill("solid", fgColor="1F3864")
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def _widths(ws, max_w: int = 60):
    for col in ws.columns:
        w = max((len(str(c.value)) for c in col if c.value is not None), default=8)
        ws.column_dimensions[col[0].column_letter].width = min(max(10, w + 2), max_w)


def result_xlsx(res: dict) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Resultado"
    ws.append(res["columns"])
    for r in res["rows"]:
        ws.append(r)
    _header(ws)
    _widths(ws)
    meta = wb.create_sheet("Consulta")
    for k, v in [("Pregunta", res["question"]), ("Respuesta", res["answer"]), ("SQL ejecutado", res["sql"]), ("Explicación", res["explanation"]),
                 ("Supuestos", "; ".join(res["assumptions"])), ("Filas", res["row_count"]), ("Truncado", "sí" if res["truncated"] else "no"),
                 ("Alertas", "; ".join(res["issues"]))]:
        meta.append([k, v])
    meta.column_dimensions["A"].width = 18
    meta.column_dimensions["B"].width = 110
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def performance_xlsx(statements: list[dict], suggestions: list[IndexSuggestion]) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Índices sugeridos"
    ws.append(["Tabla", "Columnas", "Regla", "Motivo", "SQL", "Decisión DBA"])
    for s in suggestions:
        ws.append([s.table, ", ".join(s.columns), s.source, s.reason, s.sql, ""])
    _header(ws)
    _widths(ws, 80)
    st = wb.create_sheet("Consultas costosas")
    st.append(["queryid", "Consulta", "Llamadas", "Media (ms)", "Total (ms)", "Filas", "Costo plan", "Índices", "Nota"])
    for s in statements:
        st.append([s["queryid"], s["query"][:2000], s["calls"], float(s["mean_ms"]), float(s["total_ms"]), s["rows"], s["total_cost"],
                   "\n".join(s["suggestions"]), s["note"]])
    _header(st)
    _widths(st, 80)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def migration_sql(suggestions: list[IndexSuggestion], ts: str) -> str:
    lines = [f"-- Migración propuesta por el asistente de base de datos ({ts}). NO se ejecuta automáticamente.",
             "-- Revísela, pruébela en staging y aplíquela fuera de horario pico. CONCURRENTLY no puede ir dentro de una transacción.", ""]
    for s in suggestions:
        lines += [f"-- {s.source}: {s.reason}", s.sql, ""]
    return "\n".join(lines)
