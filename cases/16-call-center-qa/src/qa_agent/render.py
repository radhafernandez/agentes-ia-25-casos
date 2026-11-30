"""Salidas: reporte semanal del equipo (Excel), coaching por agente (Word) y calibración (Excel)."""

from __future__ import annotations

import io

from .schemas import Coaching


def _style(ws, widths=None):
    from openpyxl.styles import Font, PatternFill

    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3864")
    ws.freeze_panes = "A2"
    for col in ws.columns:
        w = max((len(str(c.value)) for c in col if c.value is not None), default=8)
        ws.column_dimensions[col[0].column_letter].width = min(max(10, w + 2), (widths or 60))


def team_xlsx(stats: dict[str, dict], records: list[dict], criteria: list[dict]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.formatting.rule import CellIsRule
    from openpyxl.styles import PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Agentes"
    ids = [c["id"] for c in criteria]
    ws.append(["Agente", "Interacciones", "Puntaje promedio", "Fallas críticas", "Alertas", *[f"{c['id']} {c['name']}" for c in criteria]])
    for agent, s in sorted(stats.items()):
        ws.append([agent, s["interactions"], s["avg_score"], s["critical_fails"], s["alerts"], *[s["compliance"].get(i) for i in ids]])
    n = ws.max_row
    ws.conditional_formatting.add(f"F2:{ws.cell(1, 5 + len(ids)).column_letter}{n}",
                                  CellIsRule(operator="lessThan", formula=["80"], fill=PatternFill("solid", fgColor="F8CBAD")))
    _style(ws, 28)
    ev = wb.create_sheet("Interacciones")
    ev.append(["ID", "Agente", "Canal", "Inicio", "Puntaje", "Estado", "Falla crítica", "Motivo", "Resolución", "Sentimiento final", "Riesgos"])
    for r in records:
        ev.append([r["interaction_id"], r["agent_id"], r["channel"], r["started_at"], r["score"], r["status"], ", ".join(r["critical_fail"]),
                   r["contact_reason"], r["resolution"], r["sentiment_end"], "; ".join(f"{k['type']} ({k['start']})" for k in r["risks"])])
    _style(ev)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def coaching_docx(agent_id: str, week: str, c: Coaching, stats: dict) -> bytes:
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)
    doc.add_heading(f"Coaching semanal: {agent_id}", level=1)
    doc.add_paragraph(f"Semana del {week}. Interacciones evaluadas: {stats['interactions']}. Puntaje promedio: {stats['avg_score']}.")
    doc.add_paragraph("BORRADOR para revisión del supervisor. La evaluación automática orienta el coaching; "
                      "no se usa para decisiones disciplinarias sin revisión humana de la evidencia y derecho de réplica.").runs[0].italic = True
    for title, items in (("Fortalezas", c.strengths), ("Oportunidades de mejora", c.opportunities)):
        doc.add_heading(title, level=2)
        for i in items:
            p = doc.add_paragraph(style="List Bullet")
            p.add_run(f"{stats['names'].get(i.criterion_id, i.criterion_id)}: ").bold = True
            p.add_run(i.text)
            q = doc.add_paragraph(f"Ejemplo ({i.interaction_id}): «{i.quote}»")
            q.paragraph_format.left_indent = Pt(24)
    doc.add_heading("Mensaje", level=2)
    doc.add_paragraph(c.message)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def calibration_xlsx(rep: dict) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Por criterio"
    ws.append(["Criterio", "Tipo", "N", "Concordancia %", "Kappa", "Meta %"])
    for cid, v in rep["per_criterion"].items():
        ws.append([cid, v["type"], v["n"], v["agreement"], v["kappa"], rep["targets"].get(v["type"])])
    _style(ws, 20)
    d = wb.create_sheet("Desacuerdos")
    d.append(["Interacción", "Criterio", "Agente IA", "QA", "Cita", "Justificación"])
    for x in rep["disagreements"]:
        d.append([x["interaction_id"], x["criterion_id"], x["agente_ia"], x["qa"], x["quote"], x["rationale"]])
    _style(d)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
