"""Salidas Excel: ficha del modelo candidato y reporte de rendimiento para marketing y ventas."""

from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

HEAD = PatternFill("solid", fgColor="1F4068")
WHITE = Font(color="FFFFFF", bold=True)


def _sheet(wb, title, header, rows, widths=None):
    ws = wb.create_sheet(title)
    ws.append(header)
    for c in ws[1]:
        c.fill, c.font = HEAD, WHITE
    for r in rows:
        ws.append(r)
    for i, w in enumerate(widths or [18] * len(header), 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    return ws


def model_card(m: dict) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    v, g, w = m["validation"], m["gate"], m["window"]
    _sheet(wb, "Resumen", ["Indicador", "Valor"], [
        ["Versión", m["version"]], ["Algoritmo", m["algorithm"]], ["Ventana", f"{w['from']} a {w['to']}"],
        ["Validación desde", w["valid_from"]], ["Leads de entrenamiento", w["n_train"]], ["Leads de validación", w["n_valid"]],
        ["Tasa base de conversión", round(w["base_rate"], 4)], ["AUC", v["auc"]], ["Lift del decil superior", v["lift_top_decile"]],
        ["Brier", v["brier"]], ["Error de calibración (ECE)", v["ece"]],
        ["Compuerta", "aprobada" if g["passed"] else "rechazada: " + "; ".join(g["reasons"])],
        ["Segmentos a justificar", "; ".join(g["segment_flags"]) or "ninguno"]], [32, 60])
    _sheet(wb, "Calibración", ["Rango de probabilidad", "Leads", "Predicho", "Real"],
           [[c["bin"], c["n"], c["predicted"], c["actual"]] for c in v["calibration"]])
    _sheet(wb, "Segmentos", ["Dimensión", "Segmento", "Leads", "Predicho", "Real", "Diferencia", "Alerta"],
           [[s["dimension"], s["segment"], s["n"], s["predicted"], s["actual"], s["gap"], s["flag"]] for s in m["segments"]])
    coefs = sorted(m["coef"].items(), key=lambda kv: -abs(kv[1]))
    _sheet(wb, "Coeficientes", ["Variable", "Coeficiente (logit)"], [[k, round(c, 4)] for k, c in coefs], [36, 20])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def performance(report: dict) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    _sheet(wb, "Por fuente", ["Fuente", "Leads", "Con resultado", "Conversión", "Puntuación media", "Conversión decil 9-10"],
           [[r["source"], r["n"], r["closed"], r["conversion"], r["avg_score"], r["top_conversion"]] for r in report["by_source"]], [22, 10, 14, 12, 18, 22])
    _sheet(wb, "Por decil", ["Decil", "Leads", "Con resultado", "Conversión real", "Probabilidad media"],
           [[r["decile"], r["n"], r["closed"], r["conversion"], r["avg_probability"]] for r in report["by_decile"]])
    ab = report["ab_test"]
    _sheet(wb, "Prueba AB", ["Grupo", "Leads con resultado", "Conversión"],
           [["Con priorización", ab["treated_n"], ab["treated_conversion"]], ["Control (como siempre)", ab["control_n"], ab["control_conversion"]]], [26, 20, 14])
    _sheet(wb, "Deriva", ["Variable", "PSI", "Estado"],
           [[k, v, "revisar" if v > 0.2 else "vigilar" if v > 0.1 else "estable"] for k, v in report["drift"].items()], [24, 10, 12])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
