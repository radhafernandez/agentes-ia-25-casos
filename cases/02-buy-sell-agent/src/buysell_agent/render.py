"""Render del borrador de nota sell side en Word con fuentes numeradas."""

from __future__ import annotations

import io


def note_to_docx(result) -> bytes:
    from docx import Document
    from docx.shared import RGBColor

    note = result.note
    doc = Document()
    doc.add_heading(note.title, level=0)
    p = doc.add_paragraph().add_run("BORRADOR. Requiere aprobación del supervisor de research y de cumplimiento.")
    p.bold = True
    p.font.color.rgb = RGBColor(0x9B, 0x1C, 0x1C)
    if result.compliance and result.compliance.blocked:
        doc.add_paragraph("BLOQUEADO POR CUMPLIMIENTO: " + " ".join(result.compliance.reasons))
    sources: list[str] = []

    def add(claim):
        refs = []
        for c in claim.citations:
            label = f"{c.doc_id}, p. {c.page}: “{c.quote[:140]}”"
            if label not in sources:
                sources.append(label)
            refs.append(str(sources.index(label) + 1))
        para = doc.add_paragraph(claim.text, style="List Bullet" if claim in note.key_takeaways else None)
        if refs:
            para.add_run(" [" + ", ".join(refs) + "]").font.superscript = True

    doc.add_heading("Puntos clave", level=1)
    for c in note.key_takeaways:
        add(c)
    for s in note.sections:
        doc.add_heading(s.title, level=1)
        for c in s.paragraphs:
            add(c)
    doc.add_heading("Fuentes", level=1)
    for i, s in enumerate(sources, 1):
        doc.add_paragraph(f"[{i}] {s}")
    doc.add_heading("Avisos", level=1)
    for d in note.disclaimers:
        doc.add_paragraph(d)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
