"""Cálculos financieros deterministas.

Regla del caso: el LLM nunca calcula. Extrae cifras con citas y este módulo calcula.
Así los números son reproducibles, auditables y probados con pruebas unitarias.
"""

from __future__ import annotations

from .schemas import ExtractedFinancials, Metrics, PeriodFinancials


def _div(a: float | None, b: float | None) -> float | None:
    if a is None or b in (None, 0):
        return None
    return a / b


def period_metrics(cur: PeriodFinancials, prev: PeriodFinancials | None) -> Metrics:
    gross = cur.gross_profit if cur.gross_profit is not None else (
        cur.revenue - cur.cogs if cur.revenue is not None and cur.cogs is not None else None
    )
    fcf = cur.operating_cash_flow - cur.capex if cur.operating_cash_flow is not None and cur.capex is not None else None
    net_debt = cur.total_debt - cur.cash if cur.total_debt is not None and cur.cash is not None else None
    growth = None
    if prev is not None and prev.revenue not in (None, 0) and cur.revenue is not None:
        growth = cur.revenue / prev.revenue - 1
    return Metrics(
        period=cur.period,
        revenue_growth=growth,
        gross_margin=_div(gross, cur.revenue),
        ebitda_margin=_div(cur.ebitda, cur.revenue),
        net_margin=_div(cur.net_income, cur.revenue),
        cash_conversion=_div(fcf, cur.ebitda),
        net_debt=net_debt,
        net_leverage=_div(net_debt, cur.ebitda),
    )


def compute_all(fin: ExtractedFinancials) -> list[Metrics]:
    """Calcula métricas por periodo en el orden recibido (se asume cronológico ascendente)."""
    out = []
    for i, cur in enumerate(fin.periods):
        out.append(period_metrics(cur, fin.periods[i - 1] if i > 0 else None))
    return out


def cagr(first: float, last: float, years: float) -> float | None:
    if first is None or last is None or first <= 0 or years <= 0:
        return None
    return (last / first) ** (1 / years) - 1


def format_pct(x: float | None) -> str:
    return "n.d." if x is None else f"{x * 100:.1f} %"


def metrics_table_markdown(metrics: list[Metrics]) -> str:
    head = "| Periodo | Crec. ingresos | Margen bruto | Margen EBITDA | Margen neto | Conversión de caja | Deuda neta / EBITDA |\n|---|---|---|---|---|---|---|"
    rows = [
        f"| {m.period} | {format_pct(m.revenue_growth)} | {format_pct(m.gross_margin)} | {format_pct(m.ebitda_margin)} | "
        f"{format_pct(m.net_margin)} | {format_pct(m.cash_conversion)} | {'n.d.' if m.net_leverage is None else f'{m.net_leverage:.2f}x'} |"
        for m in metrics
    ]
    return "\n".join([head, *rows])
