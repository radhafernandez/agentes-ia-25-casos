"""Render del memo en Word (con notas de fuente) y del anexo de cálculos en Excel (con fórmulas vivas)."""

from __future__ import annotations

import io

from .schemas import VerifiedMemo

FIELDS = [
    ("revenue", "Ingresos"), ("cogs", "Costo de ventas"), ("gross_profit", "Utilidad bruta"), ("ebitda", "EBITDA"),
    ("net_income", "Utilidad neta"), ("operating_cash_flow", "Flujo de caja operativo"), ("capex", "Capex"),
    ("cash", "Efectivo"), ("total_debt", "Deuda total"),
]


def to_docx(result: VerifiedMemo) -> bytes:
    from docx import Document
    from docx.shared import Pt, RGBColor

    doc = Document()
    style = doc.styles["Normal"]
    style.font.name = "Calibri"
    style.font.size = Pt(11)

    doc.add_heading(f"Memo de inversión: {result.memo.company}", level=0)
    p = doc.add_paragraph()
    run = p.add_run("BORRADOR para revisión del analista. No distribuir al comité sin aprobación.")
    run.bold = True
    run.font.color.rgb = RGBColor(0x9B, 0x1C, 0x1C)
    doc.add_paragraph(f"Postura preliminar: {result.memo.recommendation_draft}")
    doc.add_paragraph(f"Afirmaciones verificadas contra la fuente: {result.verification_rate:.0%}")

    sources: list[str] = []
    for section in result.memo.sections:
        doc.add_heading(section.title, level=1)
        for claim in section.paragraphs:
            refs = []
            for c in claim.citations:
                label = f"{c.doc_id}, p. {c.page}: “{c.quote[:160]}”"
                if label not in sources:
                    sources.append(label)
                refs.append(str(sources.index(label) + 1))
            para = doc.add_paragraph(claim.text)
            if refs:
                sup = para.add_run(" [" + ", ".join(refs) + "]")
                sup.font.superscript = True

    if result.unverified_claims:
        doc.add_heading("Afirmaciones no verificadas (revisar antes de aprobar)", level=1)
        for u in result.unverified_claims:
            doc.add_paragraph(f"{u['section']}: {u['claim']} ({u['reason']})", style="List Bullet")

    doc.add_heading("Fuentes", level=1)
    for i, s in enumerate(sources, 1):
        doc.add_paragraph(f"[{i}] {s}")

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def to_xlsx(result: VerifiedMemo) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Financieros"
    fin = result.financials
    ws.append([f"{fin.company} ({fin.currency}, {fin.unit})"] + [p.period for p in fin.periods])
    for key, label in FIELDS:
        ws.append([label] + [getattr(p, key) for p in fin.periods])
    header_fill = PatternFill("solid", fgColor="0B1F3A")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = header_fill

    rows = {key: i + 2 for i, (key, _) in enumerate(FIELDS)}
    m = wb.create_sheet("Métricas")
    m.append(["Métrica"] + [p.period for p in fin.periods])
    for c in m[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = header_fill
    n = len(fin.periods)
    cols = [chr(ord("B") + i) for i in range(n)]
    F = "Financieros!"

    def row(label, builder):
        m.append([label] + [builder(i, col) for i, col in enumerate(cols)])

    def safe(num, den):
        return f'=IFERROR({num}/{den},"")'

    row(
        "Crecimiento de ingresos",
        lambda i, c: "" if i == 0 else f'=IFERROR({F}{c}{rows["revenue"]}/{F}{cols[i - 1]}{rows["revenue"]}-1,"")',
    )
    row("Margen bruto", lambda i, c: safe(f"({F}{c}{rows['revenue']}-{F}{c}{rows['cogs']})", f"{F}{c}{rows['revenue']}"))
    row("Margen EBITDA", lambda i, c: safe(f"{F}{c}{rows['ebitda']}", f"{F}{c}{rows['revenue']}"))
    row("Margen neto", lambda i, c: safe(f"{F}{c}{rows['net_income']}", f"{F}{c}{rows['revenue']}"))
    row("Conversión de caja", lambda i, c: safe(f"({F}{c}{rows['operating_cash_flow']}-{F}{c}{rows['capex']})", f"{F}{c}{rows['ebitda']}"))
    row("Deuda neta", lambda i, c: f"={F}{c}{rows['total_debt']}-{F}{c}{rows['cash']}")
    row("Deuda neta / EBITDA", lambda i, c: safe(f"{c}7", f"{F}{c}{rows['ebitda']}"))
    for r in range(2, 7):
        for c in cols:
            m[f"{c}{r}"].number_format = "0.0%"
    for c in cols:
        m[f"{c}8"].number_format = '0.00"x"'

    s = wb.create_sheet("Fuentes")
    s.append(["Periodo", "doc_id", "Página", "Fragmento"])
    for p in fin.periods:
        for c in p.citations:
            s.append([p.period, c.doc_id, c.page, c.quote])
    for sheet in (ws, m, s):
        sheet.column_dimensions["A"].width = 32
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
