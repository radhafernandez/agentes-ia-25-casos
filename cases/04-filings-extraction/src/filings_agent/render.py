"""Salidas: Excel con cifras, métricas derivadas como fórmulas, riesgos y MD&A; JSONL para el data warehouse."""

from __future__ import annotations

import io
import json

from .schemas import FilingExtraction, StatementsResult

HEADER_FILL = "0B1F3A"


def _style_header(ws):
    from openpyxl.styles import Font, PatternFill

    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=HEADER_FILL)
    ws.freeze_panes = "A2"


def filing_xlsx(x: FilingExtraction) -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "Cifras XBRL"
    ws.append(["Métrica", "Concepto", "Valor", "Unidad", "Inicio", "Cierre", "Accession"])
    row_of = {}
    for i, (k, f) in enumerate(x.facts.items(), start=2):
        ws.append([k, f.concept, f.value, f.unit, f.period_start, f.period_end, f.accession])
        ws.cell(row=i, column=3).number_format = "#,##0.00" if f.unit == "USD/shares" else "#,##0"
        row_of[k] = i
    _style_header(ws)
    for col, w in zip("ABCDEFG", [22, 52, 18, 12, 12, 12, 24], strict=True):
        ws.column_dimensions[col].width = w

    d = wb.create_sheet("Derivadas")
    d.append(["Métrica", "Valor", "Fórmula"])

    def ref(k):
        return f"'Cifras XBRL'!C{row_of[k]}" if k in row_of else None

    formulas = {
        "Margen bruto": (f"={ref('gross_profit')}/{ref('revenue')}" if ref("gross_profit") and ref("revenue") else
                         f"=({ref('revenue')}-{ref('cost_of_revenue')})/{ref('revenue')}" if ref("revenue") and ref("cost_of_revenue") else None),
        "Margen operativo": f"={ref('operating_income')}/{ref('revenue')}" if ref("operating_income") and ref("revenue") else None,
        "Margen neto": f"={ref('net_income')}/{ref('revenue')}" if ref("net_income") and ref("revenue") else None,
        "Razón corriente": f"={ref('current_assets')}/{ref('current_liabilities')}" if ref("current_assets") and ref("current_liabilities") else None,
        "Deuda LP / patrimonio": f"={ref('long_term_debt')}/{ref('total_equity')}" if ref("long_term_debt") and ref("total_equity") else None,
        "Flujo de caja libre": f"={ref('operating_cash_flow')}-{ref('capex')}" if ref("operating_cash_flow") and ref("capex") else None,
    }
    for name, f in formulas.items():
        if f:
            d.append([name, f, f[1:]])
            d.cell(row=d.max_row, column=2).number_format = "#,##0" if name == "Flujo de caja libre" else "0.0%"
    for k in ("revenue_yoy", "net_income_yoy", "eps_diluted_yoy", "operating_cash_flow_yoy"):
        if x.derived.get(k) is not None:
            d.append([f"Variación interanual {k[:-4]}", x.derived[k], "comparativo XBRL del mismo filing"])
            d.cell(row=d.max_row, column=2).number_format = "0.0%"
    _style_header(d)
    d.column_dimensions["A"].width, d.column_dimensions["C"].width = 30, 60

    r = wb.create_sheet("Factores de riesgo")
    r.append(["#", "Estado", "Categoría", "Factor", "Resumen", "Página", "Cita"])
    new = set(x.risk_diff.new)
    for i, rf in enumerate(x.risk_factors, 1):
        r.append([i, "nuevo" if rf.title in new else "persiste", rf.category.value, rf.title, rf.summary, rf.citation.page, rf.citation.quote])
    for t in x.risk_diff.removed:
        r.append(["", "eliminado", "", t, "Presente en el filing comparable anterior", "", ""])
    _style_header(r)
    r.auto_filter.ref = r.dimensions
    for col, w in zip("ABCDEFG", [5, 11, 22, 50, 60, 8, 60], strict=True):
        r.column_dimensions[col].width = w

    m = wb.create_sheet("MD&A")
    m.append(["Tipo", "Métrica", "Dirección", "Afirmación", "Página", "Cita"])
    for dr in x.mda.drivers:
        c = dr.explanation.citations[0] if dr.explanation.citations else None
        m.append(["driver", dr.metric, dr.direction.value, dr.explanation.text, c.page if c else "", c.quote if c else ""])
    for kind, items in (("perspectiva", x.mda.outlook), ("liquidez", x.mda.liquidity), ("legal", x.mda.legal_proceedings)):
        for cl in items:
            c = cl.citations[0] if cl.citations else None
            m.append([kind, "", "", cl.text, c.page if c else "", c.quote if c else ""])
    _style_header(m)
    m.column_dimensions["D"].width, m.column_dimensions["F"].width = 70, 60

    k = wb.create_sheet("Controles")
    k.append(["Control", "Resultado", "Detalle"])
    for ch in x.checks:
        k.append([ch.name, "OK" if ch.passed else "REVISAR", ch.detail])
    for b in x.invalid_citations:
        k.append(["cita_invalida", "REVISAR", json.dumps(b, ensure_ascii=False)])
    k.append(["fuente", "", x.source_url])
    _style_header(k)
    k.column_dimensions["A"].width, k.column_dimensions["C"].width = 36, 90

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def facts_jsonl(x: FilingExtraction) -> bytes:
    """Una fila por hecho, lista para cargar en Athena/Redshift, BigQuery o Fabric/Synapse."""
    rows = [{"ticker": x.ticker, "cik": x.cik, "form": x.form, "accession": x.accession, "fiscal_year": x.fiscal_year,
             "period_end": x.period_end, **json.loads(f.model_dump_json())} for f in x.facts.values()]
    rows += [{"ticker": x.ticker, "cik": x.cik, "form": x.form, "accession": x.accession, "fiscal_year": x.fiscal_year,
              "period_end": x.period_end, "metric": k, "concept": "derived", "value": v, "unit": "ratio" if "margin" in k or "ratio" in k or "yoy" in k or "equity" in k else "USD"}
             for k, v in x.derived.items() if v is not None]
    return ("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n").encode()


def statements_xlsx(res: StatementsResult) -> bytes:
    from openpyxl import Workbook

    st = res.statements
    wb = Workbook()
    ws = wb.active
    ws.title = "Estados financieros"
    ws.append(["Partida", "Valor", "Página", "Cita"])
    for name in ("total_assets", "current_assets", "cash", "total_liabilities", "current_liabilities", "total_debt", "total_equity",
                 "revenue", "gross_profit", "operating_income", "net_income", "operating_cash_flow", "capex"):
        n = getattr(st, name)
        ws.append([name, n.value, n.citation.page if n.citation else "", n.citation.quote if n.citation else ""])
        ws.cell(row=ws.max_row, column=2).number_format = "#,##0"
    ws.append([])
    ws.append(["Empresa", st.company])
    ws.append(["Cierre", st.period_end])
    ws.append(["Moneda / unidad", f"{st.currency} / {st.unit}"])
    _style_header(ws)
    ws.column_dimensions["A"].width, ws.column_dimensions["D"].width = 24, 70
    k = wb.create_sheet("Controles")
    k.append(["Control", "Resultado", "Detalle"])
    for ch in res.checks:
        k.append([ch.name, "OK" if ch.passed else "REVISAR", ch.detail])
    for b in res.invalid_citations:
        k.append(["cita_invalida", "REVISAR", json.dumps(b, ensure_ascii=False)])
    _style_header(k)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
