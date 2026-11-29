"""Cifras financieras desde XBRL (companyfacts de la SEC): sin modelo, deterministas y trazables al concepto.

Compartido por los casos 4 (extracción de filings) y 5 (análisis competitivo).

Cada métrica estándar prueba una lista de conceptos us-gaap en orden; gana el primero con un hecho
del mismo accession y fecha de cierre. Para métricas de flujo, el 10-Q prefiere el trimestre (~90 días)
y el 10-K el año (~365 días).
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel


class XbrlFact(BaseModel):
    metric: str
    concept: str
    value: float
    unit: str
    period_start: str | None = None
    period_end: str
    fy: int | None = None
    fp: str | None = None
    form: str
    accession: str


class Check(BaseModel):
    name: str
    passed: bool
    detail: str

D, I = "duration", "instant"  # noqa: E741

METRICS: dict[str, tuple[list[str], str, str]] = {
    "revenue": (["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax", "SalesRevenueNet"], D, "USD"),
    "cost_of_revenue": (["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"], D, "USD"),
    "gross_profit": (["GrossProfit"], D, "USD"),
    "operating_income": (["OperatingIncomeLoss"], D, "USD"),
    "net_income": (["NetIncomeLoss", "ProfitLoss"], D, "USD"),
    "eps_diluted": (["EarningsPerShareDiluted"], D, "USD/shares"),
    "operating_cash_flow": (["NetCashProvidedByUsedInOperatingActivities"], D, "USD"),
    "capex": (["PaymentsToAcquirePropertyPlantAndEquipment"], D, "USD"),
    "cash": (["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"], I, "USD"),
    "current_assets": (["AssetsCurrent"], I, "USD"),
    "total_assets": (["Assets"], I, "USD"),
    "current_liabilities": (["LiabilitiesCurrent"], I, "USD"),
    "total_liabilities": (["Liabilities"], I, "USD"),
    "total_equity": (["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"], I, "USD"),
    "liabilities_and_equity": (["LiabilitiesAndStockholdersEquity"], I, "USD"),
    "long_term_debt": (["LongTermDebt", "LongTermDebtNoncurrent"], I, "USD"),
}
CORE = ("revenue", "net_income", "total_assets")


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def _duration_ok(fact: dict, form: str) -> bool:
    if "start" not in fact:
        return False
    d = _days(fact["start"], fact["end"])
    return 330 <= d <= 380 if form.startswith("10-K") else 80 <= d <= 100


def _pick(units: dict, unit: str, accession: str, end: str, kind: str, form: str) -> dict | None:
    for f in units.get(unit, []):
        if f.get("accn") != accession or f.get("end") != end:
            continue
        if kind == I and "start" not in f:
            return f
        if kind == D and _duration_ok(f, form):
            return f
    return None


def _shift_year(end: str) -> str:
    d = date.fromisoformat(end)
    try:
        return d.replace(year=d.year - 1).isoformat()
    except ValueError:  # 29 de febrero
        return d.replace(year=d.year - 1, day=28).isoformat()


def select_facts(companyfacts: dict, accession: str, period_end: str, form: str, prior: bool = False) -> dict[str, XbrlFact]:
    """Hechos del filing. prior=True devuelve el comparativo del año anterior incluido en el mismo filing."""
    gaap = companyfacts.get("facts", {}).get("us-gaap", {})
    end = _shift_year(period_end) if prior else period_end
    out: dict[str, XbrlFact] = {}
    for metric, (concepts, kind, unit) in METRICS.items():
        for concept in concepts:
            node = gaap.get(concept)
            if not node:
                continue
            f = _pick(node.get("units", {}), unit, accession, end, kind, form)
            if f is None and prior:  # el comparativo puede tener fecha de cierre +/- unos días (años de 52/53 semanas)
                for delta in (-7, -6, -5, -4, -3, -2, -1, 1, 2, 3, 4, 5, 6, 7):
                    alt = date.fromordinal(date.fromisoformat(end).toordinal() + delta).isoformat()
                    if (f := _pick(node.get("units", {}), unit, accession, alt, kind, form)) is not None:
                        break
            if f is not None:
                out[metric] = XbrlFact(metric=metric, concept=f"us-gaap:{concept}", value=float(f["val"]), unit=unit,
                                       period_start=f.get("start"), period_end=f["end"], fy=f.get("fy"), fp=f.get("fp"),
                                       form=f.get("form", form), accession=accession)
                break
    return out


def _v(facts: dict[str, XbrlFact], k: str) -> float | None:
    return facts[k].value if k in facts else None


def _ratio(a: float | None, b: float | None) -> float | None:
    return round(a / b, 6) if a is not None and b not in (None, 0) else None


def derive(facts: dict[str, XbrlFact], prior: dict[str, XbrlFact] | None = None) -> dict[str, float | None]:
    rev, gp, cost = _v(facts, "revenue"), _v(facts, "gross_profit"), _v(facts, "cost_of_revenue")
    if gp is None and rev is not None and cost is not None:
        gp = rev - cost
    ocf, capex = _v(facts, "operating_cash_flow"), _v(facts, "capex")
    out = {
        "gross_margin": _ratio(gp, rev),
        "operating_margin": _ratio(_v(facts, "operating_income"), rev),
        "net_margin": _ratio(_v(facts, "net_income"), rev),
        "current_ratio": _ratio(_v(facts, "current_assets"), _v(facts, "current_liabilities")),
        "debt_to_equity": _ratio(_v(facts, "long_term_debt"), _v(facts, "total_equity")),
        "free_cash_flow": (ocf - capex) if ocf is not None and capex is not None else None,
    }
    prior = prior or {}
    for k in ("revenue", "net_income", "eps_diluted", "operating_cash_flow"):
        cur, old = _v(facts, k), _v(prior, k)
        out[f"{k}_yoy"] = round(cur / old - 1, 6) if cur is not None and old not in (None, 0) and old > 0 else None
    return out


def checks(facts: dict[str, XbrlFact], tol: float = 0.001) -> list[Check]:
    out = []
    missing = [k for k in CORE if k not in facts]
    out.append(Check(name="metricas_basicas", passed=not missing, detail=f"faltan: {missing}" if missing else "ingresos, utilidad neta y activos presentes"))
    a, le = _v(facts, "total_assets"), _v(facts, "liabilities_and_equity")
    if a is not None and le is not None:
        ok = abs(a - le) <= tol * abs(a)
        out.append(Check(name="activos_igual_pasivos_mas_patrimonio", passed=ok, detail=f"activos {a:,.0f} vs pasivos+patrimonio {le:,.0f}"))
    rev, cost, gp = _v(facts, "revenue"), _v(facts, "cost_of_revenue"), _v(facts, "gross_profit")
    if None not in (rev, cost, gp):
        ok = abs((rev - cost) - gp) <= tol * abs(rev)
        out.append(Check(name="utilidad_bruta_consistente", passed=ok, detail=f"ingresos - costo = {rev - cost:,.0f}; utilidad bruta = {gp:,.0f}"))
    ca, ta = _v(facts, "current_assets"), _v(facts, "total_assets")
    if ca is not None and ta is not None:
        out.append(Check(name="activo_corriente_menor_que_total", passed=ca <= ta, detail=f"{ca:,.0f} <= {ta:,.0f}"))
    return out
