"""Libro de salida: copia del original + hoja de resultado (con gráfico opcional) + hoja de pasos auditables."""

from __future__ import annotations

import io
import json

import pandas as pd

from .schemas import Answer, Plan


def _unique(wb, name: str) -> str:
    base = (name or "Resultado")[:28]
    out, i = base, 2
    while out in wb.sheetnames:
        out, i = f"{base[:25]}_{i}", i + 1
    return out


def output_workbook(original: bytes | None, plan: Plan, result: pd.DataFrame, answer: Answer, question: str, sheets: dict) -> bytes:
    from openpyxl import Workbook, load_workbook
    from openpyxl.chart import BarChart, LineChart, PieChart, Reference
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    if original:
        wb = load_workbook(io.BytesIO(original))
    else:  # CSV: el libro de salida incluye los datos originales
        wb = Workbook()
        wb.remove(wb.active)
        for name, df in sheets.items():
            ws0 = wb.create_sheet(name[:31])
            ws0.append([str(c) for c in df.columns])
            for row in df.itertuples(index=False):
                ws0.append([None if pd.isna(v) else v for v in row])
    ws = wb.create_sheet(_unique(wb, plan.output_name))
    ws.append([str(c) for c in result.columns])
    for row in result.itertuples(index=False):
        ws.append([None if (not isinstance(v, str) and pd.isna(v)) else (v.to_pydatetime() if hasattr(v, "to_pydatetime") else v) for v in row])
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="0B1F3A")
    for i, col in enumerate(result.columns, 1):
        ws.column_dimensions[get_column_letter(i)].width = max(12, min(40, len(str(col)) + 4))
        if pd.api.types.is_float_dtype(result[col]):
            for cell in ws.iter_cols(min_col=i, max_col=i, min_row=2):
                for c in cell:
                    c.number_format = "#,##0.00"
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions

    if plan.chart and plan.chart.x in result.columns and all(y in result.columns for y in plan.chart.y) and len(result) <= 200:
        chart = {"bar": BarChart, "line": LineChart, "pie": PieChart}[plan.chart.type]()
        chart.title = plan.chart.title
        n = len(result) + 1
        for y in plan.chart.y:
            ci = list(result.columns).index(y) + 1
            chart.add_data(Reference(ws, min_col=ci, min_row=1, max_row=n), titles_from_data=True)
        xi = list(result.columns).index(plan.chart.x) + 1
        chart.set_categories(Reference(ws, min_col=xi, min_row=2, max_row=n))
        chart.width, chart.height = 18, 9
        ws.add_chart(chart, f"{get_column_letter(len(result.columns) + 2)}2")

    log = wb.create_sheet(_unique(wb, "Pasos"))
    log.append(["Pregunta", question])
    log.append(["Respuesta", answer.answer])
    for c in answer.caveats:
        log.append(["Advertencia", c])
    for a in plan.assumptions:
        log.append(["Supuesto", a])
    log.append([])
    log.append(["#", "Operación", "Detalle"])
    for i, s in enumerate(plan.steps, 1):
        detail = {k: v for k, v in s.model_dump(exclude_defaults=True).items() if k != "op"}
        log.append([i, s.op, json.dumps(detail, ensure_ascii=False, default=str)])
    log.column_dimensions["A"].width, log.column_dimensions["C"].width = 14, 100
    log["A1"].font = log["A2"].font = Font(bold=True)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
