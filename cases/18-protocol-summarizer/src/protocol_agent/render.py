"""Salidas del caso 18. Todas indican el estudio y la versión del protocolo de origen."""

from __future__ import annotations

import io

from .schemas import AmendmentImpact, ProtocolSpec

XL_HEAD = {"bold": True, "color": "FFFFFF"}


def _head(ws, width=60):
    from openpyxl.styles import Alignment, Font, PatternFill

    for c in ws[1]:
        c.font = Font(**XL_HEAD)
        c.fill = PatternFill("solid", fgColor="1F3864")
        c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "A2"
    for col in ws.columns:
        w = max((len(str(c.value)) for c in col if c.value is not None), default=8)
        ws.column_dimensions[col[0].column_letter].width = min(max(8, w + 2), width)


def _save(obj) -> bytes:
    buf = io.BytesIO()
    obj.save(buf)
    return buf.getvalue()


def synopsis_docx(spec: ProtocolSpec, study: str, version: str, issues: list[str]) -> bytes:
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    doc.styles["Normal"].font.size = Pt(10.5)
    doc.add_heading(f"Sinopsis operativa: {spec.synopsis.title}", level=1)
    doc.add_paragraph(f"Estudio {study}, protocolo versión {version}. Generado con IA y verificado contra el protocolo; "
                      "cualquier uso para decidir elegibilidad requiere revisión del investigador.").runs[0].italic = True
    s = spec.synopsis
    t = doc.add_table(rows=0, cols=3)
    t.style = "Light Grid Accent 1"
    for label, f in (("Fase", s.phase), ("Patrocinador", s.sponsor), ("Diseño", s.design), ("Objetivo principal", s.primary_objective),
                     ("Variable principal", s.primary_endpoint), ("Tamaño de muestra", s.sample_size), ("Duración", s.duration)):
        r = t.add_row().cells
        r[0].text, r[1].text, r[2].text = label, f.value, f"p. {f.citation.page}"
    doc.add_heading("Elegibilidad", level=2)
    for kind, title in (("inclusion", "Inclusión"), ("exclusion", "Exclusión")):
        doc.add_paragraph(title).runs[0].bold = True
        for c in spec.criteria:
            if c.kind == kind:
                doc.add_paragraph(f"{c.id}. {c.text} (p. {c.citation.page})", style="List Bullet")
    doc.add_heading("Tratamiento", level=2)
    for d in spec.dosing:
        doc.add_paragraph(f"{d.arm}: {d.drug} {d.dose}, {d.route}, {d.frequency}. {d.adjustments} (p. {d.citation.page})", style="List Bullet")
    for status in ("prohibida", "permitida"):
        items = [m for m in spec.concomitant if m.status == status]
        if items:
            doc.add_paragraph(f"Medicación concomitante {status}").runs[0].bold = True
            for m in items:
                doc.add_paragraph(f"{m.description} (p. {m.citation.page})", style="List Bullet")
    doc.add_heading("Visitas", level=2)
    for v in spec.visits:
        doc.add_paragraph(f"{v.visit_id} {v.name}: día {v.day} (-{v.window_minus}/+{v.window_plus}). {', '.join(v.procedures)}", style="List Bullet")
    if issues:
        doc.add_heading("Observaciones de la verificación", level=2)
        for i in issues:
            doc.add_paragraph(i, style="List Bullet")
    return _save(doc)


def checklist_xlsx(spec: ProtocolSpec, study: str, version: str) -> bytes:
    from openpyxl import Workbook
    from openpyxl.worksheet.datavalidation import DataValidation

    wb = Workbook()
    ws = wb.active
    ws.title = "Elegibilidad"
    ws.append(["ID", "Tipo", "Criterio", "Página", "¿Cumple? (Sí/No)", "Fuente verificada", "Verificado por", "Fecha"])
    for c in spec.criteria:
        ws.append([c.id, "Inclusión" if c.kind == "inclusion" else "Exclusión", c.text, c.citation.page, "", "", "", ""])
    dv = DataValidation(type="list", formula1='"Sí,No"', allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(f"E2:E{ws.max_row}")
    n = ws.max_row
    ws.append([])
    ws.append(["", "", "Resultado (todos los de inclusión = Sí y todos los de exclusión = No)", "",
               f'=IF(AND(COUNTIFS(B2:B{n},"Inclusión",E2:E{n},"Sí")=COUNTIF(B2:B{n},"Inclusión"),'
               f'COUNTIFS(B2:B{n},"Exclusión",E2:E{n},"No")=COUNTIF(B2:B{n},"Exclusión")),"ELEGIBLE SEGÚN CHECKLIST","NO ELEGIBLE O INCOMPLETO")'])
    ws.append(["", "", f"Estudio {study}, protocolo versión {version}. La decisión final la firma el investigador."])
    _head(ws, 70)
    return _save(wb)


def calendar_xlsx(spec: ProtocolSpec, study: str, version: str) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Calendario"
    procs = sorted({p for v in spec.visits for p in v.procedures})
    ws.append(["Procedimiento", *[f"{v.visit_id} {v.name}" for v in spec.visits]])
    ws.append(["Día objetivo", *[v.day for v in spec.visits]])
    ws.append(["Ventana", *[f"-{v.window_minus}/+{v.window_plus}" for v in spec.visits]])
    for p in procs:
        ws.append([p, *["X" if p in v.procedures else "" for v in spec.visits]])
    _head(ws, 40)
    calc = wb.create_sheet("Calculadora de fechas")
    calc.append(["Fecha de aleatorización (día 1)", "2026-12-01"])
    calc["B1"].number_format = "yyyy-mm-dd"
    from datetime import date

    calc["B1"].value = date(2026, 12, 1)
    calc.append([])
    calc.append(["Visita", "Día", "Fecha objetivo", "Desde", "Hasta"])
    for i, v in enumerate(spec.visits, start=4):
        offset = v.day - 1 if v.day > 0 else v.day  # no existe el día 0: el día -1 es la víspera del día 1
        calc.append([f"{v.visit_id} {v.name}", v.day, f"=$B$1+({offset})", f"=C{i}-{v.window_minus}", f"=C{i}+{v.window_plus}"])
        for col in "CDE":
            calc[f"{col}{i}"].number_format = "yyyy-mm-dd"
    calc.append([])
    calc.append([f"Estudio {study}, protocolo versión {version}. Convención: día 1 = aleatorización, sin día 0."])
    calc.column_dimensions["A"].width = 36
    for col in "BCDE":
        calc.column_dimensions[col].width = 14
    return _save(wb)


def amendment_docx(study: str, old: str, new: str, changes: list[dict], imp: AmendmentImpact, issues: list[str]) -> bytes:
    from docx import Document

    doc = Document()
    doc.add_heading(f"Cambios de la versión {old} a {new}: {study}", level=1)
    doc.add_paragraph(imp.summary)
    by = {i.change_id: i for i in imp.impacts}
    t = doc.add_table(rows=1, cols=5)
    t.style = "Light Grid Accent 1"
    for c, h in zip(t.rows[0].cells, ["Cambio", "Antes", "Después", "Impacto y acción", "Roles"], strict=True):
        c.text = h
    for ch in changes:
        i = by.get(ch["change_id"])
        r = t.add_row().cells
        r[0].text = f"{ch['change_id']} {ch['kind']} {ch['ref']}: {ch['change']}"
        r[1].text, r[2].text = ch["before"], ch["after"]
        r[3].text = f"{i.explanation} Acción: {i.action}" if i else "Revisar manualmente"
        r[4].text = ", ".join(i.roles) if i else ""
    doc.add_heading("Materiales a actualizar", level=2)
    for m in sorted({m for ch in changes for m in ch["materials"]}):
        doc.add_paragraph(m, style="List Bullet")
    if issues:
        doc.add_heading("Observaciones", level=2)
        for x in issues:
            doc.add_paragraph(x, style="List Bullet")
    return _save(doc)


def prescreen_xlsx(rows: list[dict], study: str, version: str, criteria_ids: list[str]) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Precalificación"
    ws.append(["Paciente", "Estado", "Motivos", "Verificar manualmente", *criteria_ids, "Revisión del investigador"])
    for r in rows:
        res = {d["criterion_id"]: f"{d['result']}: {d['evidence']}" for d in r["detail"]}
        ws.append([r["patient_id"], r["status"].replace("_", " "), "; ".join(r["reasons"]), ", ".join(r["to_verify"]), *[res.get(c, "") for c in criteria_ids], ""])
    ws.append([])
    ws.append([f"Estudio {study}, protocolo {version}. Lista para revisión del investigador: no implica elegibilidad ni enrolamiento."])
    _head(ws, 40)
    return _save(wb)
