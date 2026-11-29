"""Reporte diario de atención automatizada (Excel con fórmulas)."""

from __future__ import annotations

import io
from collections import Counter

from .schemas import Session


def report_xlsx(sessions: list[Session], day: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    def header(ws):
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="0B1F3A")
        ws.freeze_panes = "A2"

    wb = Workbook()
    r = wb.active
    r.title = "Resumen"
    r.append(["Indicador", "Valor"])
    n = len(sessions)
    r.append(["Fecha", day])
    r.append(["Conversaciones", n])
    r.append(["Traspasadas a humano", sum(1 for s in sessions if s.status == "traspasada")])
    r.append(["Tasa de contención", "=IF(B3=0,\"\",1-B4/B3)"])
    r["B5"].number_format = "0.0%"
    scores = [s.csat for s in sessions if s.csat]
    r.append(["CSAT promedio (1-5)", round(sum(scores) / len(scores), 2) if scores else ""])
    r.append(["Respuestas de CSAT", len(scores)])
    header(r)
    r.column_dimensions["A"].width = 28

    h = wb.create_sheet("Traspasos")
    h.append(["Motivo", "Conversaciones"])
    for reason, count in Counter(s.handoff_reason for s in sessions if s.handoff_reason).most_common():
        h.append([reason, count])
    header(h)

    i = wb.create_sheet("Intenciones")
    i.append(["Intención", "Mensajes"])
    for intent, count in Counter(t.meta.get("intent") for s in sessions for t in s.turns if t.role == "bot" and t.meta.get("intent")).most_common():
        i.append([intent, count])
    header(i)

    g = wb.create_sheet("Sin respuesta")
    g.append(["Sesión", "Pregunta del cliente"])
    for s in sessions:
        for prev, t in zip(s.turns, s.turns[1:], strict=False):
            if t.role == "bot" and t.meta.get("intent") == "faq" and not t.meta.get("sources") and prev.role == "cliente":
                g.append([s.id, prev.text])
    header(g)
    g.column_dimensions["B"].width = 90
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
