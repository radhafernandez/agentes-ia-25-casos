"""Borrador de la nota en Word (con marcas de tiempo de la evidencia y hallazgos) y texto plano para la firma."""

from __future__ import annotations

import io

from .history import History
from .pipeline import ts
from .schemas import Encounter, Finding, SoapNote

LABELS = (("subjective", "S. Subjetivo"), ("objective", "O. Objetivo"), ("assessment", "A. Evaluación"), ("plan", "P. Plan"))


def plain_text(n: SoapNote) -> str:
    out = []
    for attr, label in LABELS:
        out.append(label.upper())
        out += [f"- {s.text}" for s in getattr(n, attr)]
        if attr == "plan":
            out += [f"- {m.name} {m.dose} {m.route} {m.frequency} {m.duration}".replace("  ", " ").rstrip() for m in n.medications]
            out += [f"- {o.kind.capitalize()}: {o.description}" for o in n.orders]
        out.append("")
    if n.diagnoses:
        out.append("DIAGNÓSTICOS")
        out += [f"- {d.display} ({d.icd10})" for d in n.diagnoses]
    return "\n".join(out).strip()


def note_docx(enc: Encounter, hist: History, n: SoapNote, findings: list[Finding], title: str) -> bytes:
    from docx import Document
    from docx.shared import Pt, RGBColor

    segs = {s.idx: s for s in enc.segments}

    def stamp(ids):
        t = sorted({ts(segs[i].start_s) for i in ids if i in segs})
        return f" [{', '.join(t)}]" if t else ""

    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)
    doc.add_heading(title, level=1)
    h = hist.header
    doc.add_paragraph(f"Paciente: {h['nombre']}   HC: {h['historia_clinica']}   Fecha: {enc.date[:10]}   Profesional: {enc.practitioner_id}")
    doc.add_paragraph(f"Consentimiento para grabar: {enc.consent.method.replace('_', ' ')} ({enc.consent.at}).")
    r = doc.add_paragraph().add_run("BORRADOR generado con IA a partir del audio de la consulta: revise, edite y firme. Las horas entre corchetes "
                                    "remiten al momento de la grabación que respalda cada afirmación.")
    r.bold = True
    r.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
    if findings:
        doc.add_heading("Hallazgos del verificador", level=2)
        for f in sorted(findings, key=lambda x: ["critico", "mayor", "menor"].index(x.severity)):
            run = doc.add_paragraph(style="List Bullet").add_run(f"[{f.severity.upper()}] {f.message}")
            if f.severity == "critico":
                run.bold = True
                run.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)
    for attr, label in LABELS:
        doc.add_heading(label, level=2)
        for s in getattr(n, attr):
            p = doc.add_paragraph(style="List Bullet")
            p.add_run(s.text)
            sup = p.add_run(stamp(s.segments) + (" " + ", ".join(s.fhir_refs) if s.fhir_refs else ""))
            sup.font.size = Pt(8)
        if attr == "plan" and (n.medications or n.orders):
            t = doc.add_table(rows=1, cols=3)
            t.style = "Light Grid Accent 1"
            for c, v in zip(t.rows[0].cells, ["Orden sugerida", "Detalle", "Evidencia"], strict=True):
                c.text = v
            for m in n.medications:
                row = t.add_row().cells
                row[0].text, row[1].text, row[2].text = m.name, " ".join(x for x in (m.dose, m.route, m.frequency, m.duration) if x), stamp(m.segments)
            for o in n.orders:
                row = t.add_row().cells
                row[0].text, row[1].text, row[2].text = o.kind, o.description, stamp(o.segments)
    if n.diagnoses:
        doc.add_heading("Diagnósticos propuestos (CIE-10, confirmar)", level=2)
        for d in n.diagnoses:
            doc.add_paragraph(f"{d.display}: {d.icd10}{stamp(d.segments)}", style="List Bullet")
    if n.patient_summary:
        doc.add_heading("Resumen para el paciente", level=2)
        for s in n.patient_summary:
            doc.add_paragraph(s.text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
