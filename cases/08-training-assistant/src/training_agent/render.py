"""Manual del curso (Word) para revisión del dueño del contenido y reporte de avance (Excel)."""

from __future__ import annotations

import io

from .learning import weak_objectives
from .schemas import Course, LearnerState


def handbook_docx(c: Course, include_answers: bool = True) -> bytes:
    from docx import Document

    doc = Document()
    doc.add_heading(c.title, level=0)
    doc.add_paragraph(f"Audiencia: {c.audience}. Versión: {c.version}. Aprobación mínima: {int(c.pass_score * 100)} %.")
    for m in c.modules:
        doc.add_heading(f"{m.plan.id}. {m.plan.title}", level=1)
        doc.add_heading("Objetivos", level=2)
        for o in m.plan.objectives:
            doc.add_paragraph(o, style="List Bullet")
        doc.add_heading("Puntos clave", level=2)
        for s in m.content.summary:
            doc.add_paragraph(f"{s.text} [{'; '.join(f'{x.doc_id} p.{x.page}' for x in s.citations)}]", style="List Bullet")
        if m.content.scenarios:
            doc.add_heading("Situaciones de práctica", level=2)
            for s in m.content.scenarios:
                doc.add_paragraph(s, style="List Number")
        if include_answers:
            doc.add_heading("Banco de preguntas (para el revisor)", level=2)
            for q in m.content.questions:
                doc.add_paragraph(f"{q.id} [{q.difficulty}] {q.stem}").runs[0].bold = True
                for i, o in enumerate(q.options):
                    doc.add_paragraph(f"{'*' if i == q.correct_index else ' '} {chr(65 + i)}) {o}")
                doc.add_paragraph(f"Fundamento: {q.explanation} [{q.citation.doc_id} p.{q.citation.page}: \"{q.citation.quote}\"]")
    if c.rejected:
        doc.add_heading("Contenido descartado por el control de calidad", level=1)
        for r in c.rejected:
            doc.add_paragraph(f"{r.get('module')}: {r.get('question') or r.get('summary') or ''} ({r['reason']})", style="List Bullet")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def progress_xlsx(course: Course, states: list[LearnerState]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Avance"
    ws.append(["Colaborador", "Intentos", "Último puntaje", "Preguntas dominadas", "Total preguntas", "Dominio", "Certificado", "Objetivos débiles"])
    total = sum(len(m.content.questions) for m in course.modules)
    for i, s in enumerate(states, start=2):
        mastered = sum(1 for b in s.boxes.values() if b >= 3)
        ws.append([s.learner_id, len(s.attempts), s.attempts[-1]["score"] if s.attempts else None, mastered, total, f"=D{i}/E{i}",
                   s.certified_at or "", "; ".join(weak_objectives(s))])
        ws.cell(row=i, column=6).number_format = "0%"
        ws.cell(row=i, column=3).number_format = "0%"
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="0B1F3A")
    ws.column_dimensions["A"].width, ws.column_dimensions["H"].width = 18, 80
    o = wb.create_sheet("Por objetivo")
    o.append(["Objetivo", "Respuestas", "Aciertos", "Tasa"])
    tally: dict[str, list[bool]] = {}
    for s in states:
        for a in s.attempts:
            for r in a["results"]:
                tally.setdefault(r["objective"], []).append(r["correct"])
    for i, (k, v) in enumerate(sorted(tally.items()), start=2):
        o.append([k, len(v), sum(v), f"=C{i}/B{i}"])
        o.cell(row=i, column=4).number_format = "0%"
    o.column_dimensions["A"].width = 80
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
