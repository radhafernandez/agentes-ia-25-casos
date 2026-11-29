"""Reporte de incidente (Word) y tablero diario de triage y vulnerabilidades (Excel)."""

from __future__ import annotations

import io

from .schemas import Incident, IncidentAnalysis, Vulnerability


def incident_docx(inc: Incident, an: IncidentAnalysis | None, problems: list[dict]) -> bytes:
    from docx import Document

    doc = Document()
    doc.add_heading(f"Incidente {inc.id} ({inc.severity.upper()}, {inc.score}/100)", level=0)
    doc.add_paragraph(f"Entidad: {inc.entity}. Ventana: {inc.first_seen} a {inc.last_seen}. Alertas: {len(inc.alerts)}.")
    doc.add_paragraph("Motivos del puntaje: " + "; ".join(inc.reasons))
    if inc.tactics:
        doc.add_paragraph("Tácticas MITRE ATT&CK: " + ", ".join(inc.tactics))
    if an:
        doc.add_heading("Resumen", level=1)
        doc.add_paragraph(an.summary)
        doc.add_heading("Hipótesis", level=1)
        for h in an.hypotheses:
            doc.add_paragraph(h, style="List Number")
        doc.add_heading("Siguientes pasos (runbook)", level=1)
        for s in an.next_steps:
            doc.add_paragraph(f"{s.text} [{'; '.join(f'{c.doc_id} p.{c.page}' for c in s.citations)}]", style="List Number")
        doc.add_heading("Acciones propuestas (requieren aprobación)", level=1)
        for a in an.proposed_actions:
            doc.add_paragraph(f"{a.action} sobre {a.target}: {a.rationale}", style="List Bullet")
        if an.false_positive_indicators:
            doc.add_heading("Indicadores de falso positivo", level=1)
            for f in an.false_positive_indicators:
                doc.add_paragraph(f, style="List Bullet")
    doc.add_heading("Alertas", level=1)
    t = doc.add_table(rows=1, cols=5)
    t.style = "Light Grid Accent 1"
    for c, h in zip(t.rows[0].cells, ["Hora", "Fuente", "Severidad", "Tipo", "IP origen"], strict=True):
        c.text = h
    for a in inc.alerts:
        r = t.add_row().cells
        r[0].text, r[1].text, r[2].text, r[3].text, r[4].text = a.time, a.source, a.severity, a.type, a.src_ip or ""
    if problems:
        doc.add_heading("Controles", level=1)
        for p in problems:
            doc.add_paragraph(str(p), style="List Bullet")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def triage_xlsx(incidents: list[Incident], vulns: list[Vulnerability] | None = None) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    fills = {"critica": "F4B6B6", "alta": "FAD4D4", "media": "FDF1D6", "baja": "DDF3E4"}

    def header(ws):
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="0B1F3A")
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

    wb = Workbook()
    ws = wb.active
    ws.title = "Incidentes"
    ws.append(["ID", "Severidad", "Puntaje", "Entidad", "Alertas", "Primera", "Última", "Tácticas", "IOC", "Motivos", "Estado"])
    for i, inc in enumerate(incidents, start=2):
        ws.append([inc.id, inc.severity, inc.score, inc.entity, len(inc.alerts), inc.first_seen, inc.last_seen, ", ".join(inc.tactics),
                   len(inc.ioc_matches), "; ".join(inc.reasons), inc.status])
        ws.cell(row=i, column=2).fill = PatternFill("solid", fgColor=fills.get(inc.severity, "FFFFFF"))
    header(ws)
    ws.column_dimensions["D"].width, ws.column_dimensions["J"].width = 30, 70
    if vulns is not None:
        v = wb.create_sheet("Vulnerabilidades")
        v.append(["Prioridad", "CVE", "Activo", "CVSS", "EPSS", "KEV", "Internet", "Criticidad", "SLA (días)", "Motivos"])
        for x in sorted(vulns, key=lambda y: (y.priority, -(y.epss or 0), -y.cvss)):
            v.append([x.priority, x.cve, x.asset, x.cvss, x.epss, "sí" if x.kev else "no", "sí" if x.internet_facing else "no", x.criticality, x.sla_days, "; ".join(x.reasons)])
        header(v)
        v.column_dimensions["J"].width = 60
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
