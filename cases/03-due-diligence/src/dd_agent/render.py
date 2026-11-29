"""Issue list en Excel (con lista desplegable de estado y filtros) y reporte de DD en Word."""

from __future__ import annotations

import io

from .pipeline import DDResult

STATUSES = ["abierto", "solicitado al vendedor", "en negociación", "resuelto", "aceptado como riesgo"]


def issue_list_xlsx(result: DDResult) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "Issue list"
    headers = ["#", "Severidad", "Regla", "Hallazgo", "Documento", "Contraparte", "Página", "Evidencia", "Recomendación", "Responsable", "Estado"]
    ws.append(headers)
    fills = {"roja": "FAD4D4", "amarilla": "FDF1D6", "verde": "DDF3E4"}
    for i, f in enumerate(result.findings, 1):
        ws.append([i, f.severity, f.rule_id, f.title, f.doc_id, f.counterparty or "", f.evidence.page if f.evidence else "",
                   f.evidence.quote if f.evidence else "", f.recommendation, f.owner or "", f.status])
        ws.cell(row=i + 1, column=2).fill = PatternFill("solid", fgColor=fills.get(f.severity, "FFFFFF"))
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="0B1F3A")
    dv = DataValidation(type="list", formula1='"' + ",".join(STATUSES) + '"', allow_blank=False)
    ws.add_data_validation(dv)
    if result.findings:
        dv.add(f"K2:K{len(result.findings) + 1}")
    ws.auto_filter.ref = ws.dimensions
    ws.freeze_panes = "A2"
    for col, width in zip("ABCDEFGHIJK", [5, 11, 14, 42, 22, 24, 8, 60, 50, 18, 20], strict=True):
        ws.column_dimensions[col].width = width

    s = wb.create_sheet("Solicitudes al vendedor")
    s.append(["#", "Solicitud", "Estado"])
    for i, q in enumerate(result.report.information_requests, 1):
        s.append([i, q, "pendiente"])
    d = wb.create_sheet("Documentos")
    d.append(["doc_id", "Tipo", "Contraparte", "Confianza", "Resumen"])
    for e in result.extractions:
        d.append([e.doc_id, e.classification.doc_type.value, e.classification.counterparty or "", e.classification.confidence, e.summary])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def report_docx(result: DDResult) -> bytes:
    from docx import Document

    doc = Document()
    doc.add_heading(f"Reporte de due diligence: {result.deal_id}", level=0)
    doc.add_paragraph("BORRADOR para revisión del abogado responsable.").runs[0].bold = True
    doc.add_heading("Resumen ejecutivo", level=1)
    doc.add_paragraph(result.report.executive_summary)
    counts = {s: sum(1 for f in result.findings if f.severity == s) for s in ("roja", "amarilla")}
    doc.add_paragraph(f"Hallazgos: {counts['roja']} banderas rojas y {counts['amarilla']} amarillas en {len(result.extractions)} documentos.")
    doc.add_heading("Temas principales", level=1)
    for c in result.report.key_issues:
        refs = "; ".join(f"{x.doc_id} p.{x.page}" for x in c.citations)
        doc.add_paragraph(f"{c.text} [{refs}]", style="List Bullet")
    doc.add_heading("Solicitudes de información al vendedor", level=1)
    for q in result.report.information_requests:
        doc.add_paragraph(q, style="List Number")
    if result.low_confidence_docs or result.invalid_citations or result.security_alerts:
        doc.add_heading("Controles de calidad", level=1)
        for d in result.low_confidence_docs:
            doc.add_paragraph(f"Clasificación de baja confianza, revisar manualmente: {d}", style="List Bullet")
        for b in result.invalid_citations:
            doc.add_paragraph(f"Cita no encontrada (campo anulado): {b['doc_id']} / {b['field']}", style="List Bullet")
        for a in result.security_alerts:
            doc.add_paragraph(f"Posible instrucción maliciosa en {a['doc_id']}: {', '.join(a['signals'])}", style="List Bullet")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
