"""Borrador en Word con encabezado de identificación (lo pone el código), hallazgos del verificador y referencias."""

from __future__ import annotations

import io

from .context import PatientContext
from .schemas import Finding, ReportDraft

SEV = {"critico": "CRÍTICO", "mayor": "MAYOR", "menor": "MENOR"}


def plain_text(d: ReportDraft, footer: str = "") -> str:
    parts = []
    for s in d.sections:
        parts.append(s.title.upper())
        parts += [st.text for st in s.statements]
        parts.append("")
    if footer:
        parts.append(footer)
    return "\n".join(parts).strip()


def report_docx(ctx: PatientContext, d: ReportDraft, findings: list[Finding], cfg: dict, report_id: str, footer: str = "") -> bytes:
    from docx import Document as Docx
    from docx.shared import Pt, RGBColor

    doc = Docx()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)
    doc.add_heading(cfg["title"], level=1)
    h = ctx.header
    doc.add_paragraph(f"Paciente: {h['nombre']}   Historia clínica: {h['historia_clinica']}   Nacimiento: {h['fecha_nacimiento']}")
    p = doc.add_paragraph()
    run = p.add_run(f"BORRADOR {report_id}: requiere revisión y firma del médico. No forma parte de la historia hasta ser firmado.")
    run.bold = True
    run.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
    if findings:
        doc.add_heading("Hallazgos del verificador", level=2)
        for f in sorted(findings, key=lambda x: ["critico", "mayor", "menor"].index(x.severity)):
            r = doc.add_paragraph(style="List Bullet").add_run(f"[{SEV[f.severity]}] {f.message}")
            if f.severity == "critico":
                r.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
                r.bold = True
    refs: list[str] = []
    for s in d.sections:
        doc.add_heading(s.title, level=2)
        for st in s.statements:
            para = doc.add_paragraph(style="List Bullet")
            para.add_run(st.text)
            if cfg["audience"] == "medico":
                nums = []
                for r in st.refs:
                    if r not in refs:
                        refs.append(r)
                    nums.append(str(refs.index(r) + 1))
                if nums:
                    sup = para.add_run(" [" + ",".join(nums) + "]")
                    sup.font.superscript = True
    if refs:
        doc.add_heading("Referencias (recursos FHIR)", level=2)
        ev = ctx.by_ref()
        for i, r in enumerate(refs, 1):
            doc.add_paragraph(f"[{i}] {r}: {ev[r].text if r in ev else 'NO ENCONTRADO'}")
    if footer:
        doc.add_paragraph(footer)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
