"""Tabla resumen de riesgos del contrato (Excel)."""

from __future__ import annotations

import io

LABEL = {"aceptable": "Aceptable", "negociar": "Negociar", "linea_roja": "LÍNEA ROJA"}


def summary_xlsx(contract_id: str, meta: dict, res: dict) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Riesgos"
    ws.append(["Cláusula", "Calificación", "Detectado por", "Motivo", "Cambios", "Propuesta", "Decisión del abogado"])
    order = {"linea_roja": 0, "negociar": 1, "aceptable": 2}
    fills = {"linea_roja": "F8CBAD", "negociar": "FFE699"}
    for c in sorted(res["clauses"], key=lambda x: order[x["rating"]]):
        props = " | ".join(e.get("replacement", "") for e in c["edits"] if e.get("replacement"))
        ws.append([c["name"], LABEL[c["rating"]], ", ".join(c["method"]), "; ".join(dict.fromkeys(c["issues"])),
                   ", ".join(e["change_id"] for e in c["edits"] if e.get("change_id")), props, ""])
        if c["rating"] in fills:
            ws.cell(ws.max_row, 2).fill = PatternFill("solid", fgColor=fills[c["rating"]])
    for o in res["out_of_playbook"]:
        ws.append([f"Fuera del playbook ({o['segment_id']})", f"Riesgo {o['risk']}", "modelo", o["reason"], "", "", ""])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3864")
    for col, w in zip("ABCDEFG", (34, 14, 14, 60, 12, 60, 22), strict=True):
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    info = wb.create_sheet("Contrato")
    for k, v in [("Contrato", contract_id), ("Contraparte", meta.get("counterparty", "")), ("Monto", meta.get("amount")),
                 ("Playbook", f"{res['contract_type']} versión {res['playbook_version']}"), ("Resumen", res["summary"]),
                 ("Escalamiento", "; ".join(res["escalate"]) or "no"), ("Observaciones", "; ".join(res["issues"])),
                 ("Aviso", "Borrador para revisión del abogado. El agente no envía documentos a la contraparte.")]:
        info.append([k, v])
    info.column_dimensions["A"].width = 16
    info.column_dimensions["B"].width = 110
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
