"""Cuadro comparativo (Excel con fórmulas) e informe preliminar de evaluación para el comité (Word)."""

from __future__ import annotations

import io

from .schemas import BidResult, TenderSpec


def comparison_xlsx(spec: TenderSpec, results: list[BidResult]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = "Cuadro comparativo"
    tech = [c for c in spec.criteria if c.kind == "puntaje_tecnico"]
    econ = next((c for c in spec.criteria if c.kind == "economico"), None)
    head = ["Oferente", "Precio"] + [f"{c.id} {c.name} (máx {c.max_points:g})" for c in tech] + [f"Económico (máx {econ.max_points:g})" if econ else "Económico", "Total", "Ranking", "Descalificada", "Motivos", "Alertas"]
    ws.append(head)
    first_t, last_t = 3, 2 + len(tech)
    econ_col = last_t + 1
    disq = get_column_letter(econ_col + 3)  # columnas: económico, total, ranking, descalificada
    n = len(results) + 1
    for i, r in enumerate(results, start=2):
        row = [r.bidder, r.price] + [r.technical.get(c.id, 0) for c in tech]
        if econ and r.price and not r.disqualified:  # máximo x precio más bajo entre ofertas válidas / precio de la oferta
            row.append(f"=ROUND({econ.max_points}*MINIFS($B$2:$B${n},${disq}$2:${disq}${n},\"no\",$B$2:$B${n},\">0\")/B{i},2)")
        else:
            row.append(0)
        tsum = f"SUM({get_column_letter(first_t)}{i}:{get_column_letter(last_t)}{i})" if tech else "0"
        row += [f"={tsum}+{get_column_letter(econ_col)}{i}", r.rank or "", "sí" if r.disqualified else "no", "; ".join(r.reasons), "; ".join(r.flags)]
        ws.append(row)
        ws.cell(row=i, column=2).number_format = "#,##0.00"
        if r.disqualified:
            for c in ws[i]:
                c.fill = PatternFill("solid", fgColor="F2F2F2")
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="0B1F3A")
    ws.freeze_panes = "B2"
    ws.column_dimensions["A"].width = 28
    for col in range(2, len(head) + 1):
        ws.column_dimensions[get_column_letter(col)].width = 16
    ws.column_dimensions[get_column_letter(len(head) - 1)].width = 60
    ws.column_dimensions[get_column_letter(len(head))].width = 70

    b = wb.create_sheet("Bases")
    b.append(["ID", "Criterio", "Tipo", "Máximo", "Descripción", "Página", "Cita"])
    for c in spec.criteria:
        b.append([c.id, c.name, c.kind, c.max_points, c.description, c.citation.page, c.citation.quote])
    b.append([])
    b.append(["Documento exigido", "Descalificante", "", "", "", "Página", "Cita"])
    for d in spec.required_docs:
        b.append([d.name, "sí" if d.disqualifying else "no", "", "", "", d.citation.page, d.citation.quote])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def report_docx(spec: TenderSpec, results: list[BidResult], issues: dict[str, list[str]]) -> bytes:
    from docx import Document

    doc = Document()
    doc.add_heading(f"Informe preliminar de evaluación: {spec.title}", level=0)
    doc.add_paragraph("BORRADOR generado con apoyo de IA para revisión y firma del comité evaluador. No constituye adjudicación.").runs[0].bold = True
    doc.add_heading("Metodología", level=1)
    for c in spec.criteria:
        doc.add_paragraph(f"{c.id}. {c.name}: {c.kind.replace('_', ' ')}, máximo {c.max_points:g} puntos. {c.description}", style="List Bullet")
    doc.add_paragraph("Puntaje económico: puntaje máximo multiplicado por el precio más bajo entre las ofertas válidas y dividido entre el precio de cada oferta.")
    doc.add_heading("Resultados", level=1)
    t = doc.add_table(rows=1, cols=5)
    t.style = "Light Grid Accent 1"
    for c, h in zip(t.rows[0].cells, ["Ranking", "Oferente", "Técnico", "Económico", "Total"], strict=True):
        c.text = h
    for r in results:
        row = t.add_row().cells
        row[0].text = str(r.rank or "Descalificada")
        row[1].text, row[2].text = r.bidder, f"{sum(r.technical.values()):.2f}"
        row[3].text, row[4].text = f"{r.economic:.2f}", f"{r.total:.2f}"
    doc.add_heading("Descalificaciones y alertas", level=1)
    for r in results:
        for x in r.reasons:
            doc.add_paragraph(f"{r.bidder}: {x}", style="List Bullet")
        for x in r.flags:
            doc.add_paragraph(f"{r.bidder} (alerta): {x}", style="List Bullet")
    if any(issues.values()):
        doc.add_heading("Observaciones del control de calidad", level=1)
        for who, items in issues.items():
            for x in items:
                doc.add_paragraph(f"{who}: {x}", style="List Bullet")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
