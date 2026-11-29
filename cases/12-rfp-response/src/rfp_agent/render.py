"""Matriz de cumplimiento (Excel con estado editable) y borrador de propuesta técnica (Word)."""

from __future__ import annotations

import io

from .schemas import BidDecision, ReviewedAnswer, RfpMeta

STATUS = ["borrador", "en revisión SME", "aprobado", "descartado"]
CAT_TITLES = {"tecnico": "Solución técnica", "seguridad": "Seguridad y cumplimiento", "servicio": "Niveles de servicio y soporte",
              "experiencia": "Experiencia y referencias", "comercial": "Condiciones comerciales", "legal": "Aspectos legales", "otro": "Otros requisitos"}


def matrix_xlsx(answers: list[ReviewedAnswer], meta: RfpMeta, decision: BidDecision) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation

    fills = {"cumple": "DDF3E4", "parcial": "FDF1D6", "no_cumple": "FAD4D4", "requiere_sme": "E4E9F2"}
    wb = Workbook()
    ws = wb.active
    ws.title = "Matriz de cumplimiento"
    ws.append(["ID", "Requisito", "Categoría", "Obligatorio", "Cumplimiento", "Respuesta propuesta", "Fuentes", "Pendientes", "Especialista", "Estado"])
    for i, a in enumerate(answers, start=2):
        sources = ", ".join(a.library_ids + [f"{c.doc_id} p.{c.page}" for c in a.doc_citations])
        ws.append([a.requirement_id, a.requirement, a.category, "sí" if a.mandatory else "no", a.compliance, a.answer, sources,
                   "; ".join(a.gaps + a.issues), a.sme or "", "borrador"])
        ws.cell(row=i, column=5).fill = PatternFill("solid", fgColor=fills[a.compliance])
        for col in (2, 6, 8):
            ws.cell(row=i, column=col).alignment = Alignment(wrap_text=True, vertical="top")
    dv = DataValidation(type="list", formula1='"' + ",".join(STATUS) + '"')
    ws.add_data_validation(dv)
    if answers:
        dv.add(f"J2:J{len(answers) + 1}")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="0B1F3A")
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions
    for col, w in zip("ABCDEFGHIJ", [8, 60, 12, 11, 14, 70, 28, 40, 22, 16], strict=True):
        ws.column_dimensions[col].width = w

    s = wb.create_sheet("Resumen")
    s.append(["Concepto", "Valor"])
    s.append(["Entidad", meta.issuer.value or ""])
    s.append(["Proceso", meta.title.value or ""])
    s.append(["Fecha límite", meta.due_date.value or ""])
    s.append(["Fecha límite de consultas", meta.questions_deadline.value or ""])
    n = len(answers) + 1
    for label, val in (("cumple", "Cumple"), ("parcial", "Parcial"), ("no_cumple", "No cumple"), ("requiere_sme", "Requiere especialista")):
        s.append([val, f"=COUNTIF('Matriz de cumplimiento'!E2:E{n},\"{label}\")"])
    s.append(["Puntaje de decisión", decision.score])
    s.append(["Recomendación", decision.recommendation])
    for r in decision.reasons:
        s.append(["Motivo", r])
    s.column_dimensions["A"].width, s.column_dimensions["B"].width = 28, 80
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def proposal_docx(answers: list[ReviewedAnswer], meta: RfpMeta, company: str) -> bytes:
    from docx import Document

    doc = Document()
    doc.add_heading(f"Propuesta técnica: {meta.title.value or 'proceso'}", level=0)
    doc.add_paragraph(f"Presentada por {company} a {meta.issuer.value or 'la entidad contratante'}. BORRADOR para revisión interna.").runs[0].bold = True
    for cat, title in CAT_TITLES.items():
        items = [a for a in answers if a.category == cat]
        if not items:
            continue
        doc.add_heading(title, level=1)
        for a in items:
            doc.add_heading(f"{a.requirement_id}. {a.requirement[:150]}", level=3)
            if a.compliance == "requiere_sme" or not a.answer:
                doc.add_paragraph(f"[PENDIENTE: {a.sme or 'especialista'}] " + "; ".join(a.gaps + a.issues))
            else:
                doc.add_paragraph(a.answer)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
