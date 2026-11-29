"""Digest en Word (para comité o equipo comercial) y Excel (señales, precios y benchmark para filtrar)."""

from __future__ import annotations

import io

from .schemas import DigestReport


def digest_docx(rep: DigestReport, meta: dict, title: str) -> bytes:
    from docx import Document

    doc = Document()
    doc.add_heading(title, level=0)
    doc.add_paragraph(f"Período desde {meta['since'][:10]}. Señales: {len(meta['signals'])}. Variaciones de precio: {len(meta['changes'])}.")
    doc.add_heading("Resumen ejecutivo", level=1)
    doc.add_paragraph(rep.executive_summary)
    doc.add_heading("Hechos destacados", level=1)
    for c in rep.highlights:
        refs = "; ".join(f"{x.doc_id} p.{x.page}" for x in c.citations)
        doc.add_paragraph(f"{c.text} [{refs}]", style="List Bullet")
    if meta["changes"]:
        doc.add_heading("Variaciones de precios y tarifas", level=1)
        t = doc.add_table(rows=1, cols=5)
        t.style = "Light Grid Accent 1"
        for cell, h in zip(t.rows[0].cells, ["Competidor", "Producto", "Métrica", "Antes", "Ahora"], strict=True):
            cell.text = h
        for ch in meta["changes"]:
            r = t.add_row().cells
            r[0].text, r[1].text, r[2].text = ch.competitor, ch.product, f"{ch.metric} ({ch.unit})"
            r[3].text = "" if ch.old is None else f"{ch.old:g}"
            r[4].text = "" if ch.new is None else f"{ch.new:g}"
    for b in rep.battlecards:
        doc.add_heading(f"Battlecard: {b.competitor}", level=1)
        doc.add_heading("Sus movimientos", level=2)
        for m in b.their_moves:
            doc.add_paragraph(f"{m.text} [{'; '.join(f'{x.doc_id} p.{x.page}' for x in m.citations)}]", style="List Bullet")
        doc.add_heading("Cómo ganamos", level=2)
        for w in b.how_we_win:
            doc.add_paragraph(w, style="List Bullet")
        if b.watch_items:
            doc.add_heading("Qué vigilar", level=2)
            for w in b.watch_items:
                doc.add_paragraph(w, style="List Bullet")
    if meta["unverified"]:
        doc.add_heading("Afirmaciones descartadas por falta de respaldo", level=1)
        for u in meta["unverified"]:
            doc.add_paragraph(f"{u['text']} ({u['reason']})", style="List Bullet")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def digest_xlsx(meta: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    def header(ws):
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="0B1F3A")
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

    wb = Workbook()
    ws = wb.active
    ws.title = "Señales"
    ws.append(["Fecha", "Competidor", "Impacto", "Tipo", "Resumen", "Fuente", "Cita", "URL"])
    for s in meta["signals"]:
        ws.append([s.detected_at[:10], s.competitor, s.impact, s.type.value, s.summary, s.citation.doc_id, s.citation.quote, s.url])
    header(ws)
    for col, w in zip("ABCDEFGH", [11, 22, 9, 16, 70, 34, 60, 40], strict=True):
        ws.column_dimensions[col].width = w

    p = wb.create_sheet("Precios")
    p.append(["Competidor", "Producto", "Métrica", "Unidad", "Antes", "Ahora", "Variación"])
    for i, c in enumerate(meta["changes"], start=2):
        p.append([c.competitor, c.product, c.metric, c.unit, c.old, c.new, f"=IF(AND(ISNUMBER(E{i}),ISNUMBER(F{i})),F{i}-E{i},\"\")"])
    header(p)

    b = wb.create_sheet("Benchmark")
    metrics = ["revenue", "revenue_yoy", "operating_margin", "net_margin", "free_cash_flow"]
    b.append(["Competidor", "Cierre", *metrics])
    for name, data in meta["benchmark"].items():
        if data:
            b.append([name, data["period_end"], *[data["values"].get(m) for m in metrics]])
    header(b)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
