"""Lógica determinista: comparación de factores de riesgo entre años y controles de estados financieros en PDF."""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from agentkit.citations import normalize, numbers_in

from .schemas import Check, FinancialStatements, Num, RiskDiff, RiskFactor

_STOP = {"we", "our", "the", "of", "and", "to", "a", "in", "may", "could", "be", "nuestro", "nuestra", "los", "las", "el", "la", "de", "y", "que", "podría", "puede"}


def _key(title: str) -> str:
    words = [w for w in re.findall(r"[a-záéíóúñü0-9]+", title.lower()) if w not in _STOP]
    return " ".join(words)


def diff_risks(current: list[RiskFactor], previous: list[RiskFactor] | None, compared_with: str | None, threshold: float = 0.72) -> RiskDiff:
    if previous is None:
        return RiskDiff(persisting=[r.title for r in current], compared_with=None)
    prev = {_key(r.title): r.title for r in previous}
    matched: set[str] = set()
    out = RiskDiff(compared_with=compared_with)
    for r in current:
        k = _key(r.title)
        best = max(prev, key=lambda p: SequenceMatcher(None, k, p).ratio(), default=None)
        if best is not None and SequenceMatcher(None, k, best).ratio() >= threshold:
            out.persisting.append(r.title)
            matched.add(best)
        else:
            out.new.append(r.title)
    out.removed = [t for k, t in prev.items() if k not in matched]
    return out


# ------------------------------------------------------------------ estados financieros en PDF
NUM_FIELDS = [n for n, f in FinancialStatements.model_fields.items() if f.annotation is Num]


def validate_statement_citations(st: FinancialStatements, pages: dict[int, str], doc_id: str) -> list[dict]:
    """La cita debe existir en la página y contener la cifra extraída; si no, el campo se anula."""
    bad = []
    for name in NUM_FIELDS:
        n: Num = getattr(st, name)
        if n.value is None:
            continue
        c = n.citation
        reason = None
        if c is None or c.doc_id != doc_id or c.page not in pages:
            reason = "sin cita válida"
        elif normalize(c.quote) not in normalize(pages[c.page]):
            reason = "cita no encontrada"
        else:
            target = f"{abs(n.value):.4f}".rstrip("0").rstrip(".")
            if target not in numbers_in(c.quote):
                reason = "la cifra no aparece en la cita"
        if reason:
            bad.append({"field": name, "reason": reason, "value": n.value})
            setattr(st, name, Num())
    return bad


def _val(st: FinancialStatements, k: str) -> float | None:
    return getattr(st, k).value


def statement_checks(st: FinancialStatements, tol: float = 0.005) -> list[Check]:
    out = []
    a, liab, eq = _val(st, "total_assets"), _val(st, "total_liabilities"), _val(st, "total_equity")
    if None not in (a, liab, eq):
        ok = abs(a - (liab + eq)) <= tol * abs(a)
        out.append(Check(name="activos_igual_pasivos_mas_patrimonio", passed=ok, detail=f"{a:,.0f} vs {liab + eq:,.0f}"))
    else:
        out.append(Check(name="activos_igual_pasivos_mas_patrimonio", passed=False, detail="faltan activos, pasivos o patrimonio"))
    ca = _val(st, "current_assets")
    if ca is not None and a is not None:
        out.append(Check(name="activo_corriente_menor_que_total", passed=ca <= a, detail=f"{ca:,.0f} <= {a:,.0f}"))
    ni, ni_cf = _val(st, "net_income"), _val(st, "net_income_cash_flow")
    if ni is not None and ni_cf is not None:
        out.append(Check(name="utilidad_neta_resultados_vs_flujo", passed=abs(ni - ni_cf) <= tol * max(abs(ni), 1), detail=f"{ni:,.0f} vs {ni_cf:,.0f}"))
    rev, gp = _val(st, "revenue"), _val(st, "gross_profit")
    if rev is not None and gp is not None:
        out.append(Check(name="utilidad_bruta_menor_que_ingresos", passed=gp <= rev, detail=f"{gp:,.0f} <= {rev:,.0f}"))
    return out


def statement_derived(st: FinancialStatements) -> dict[str, float | None]:
    def r(a, b):
        return round(a / b, 6) if a is not None and b not in (None, 0) else None

    ocf, capex = _val(st, "operating_cash_flow"), _val(st, "capex")
    return {
        "gross_margin": r(_val(st, "gross_profit"), _val(st, "revenue")),
        "operating_margin": r(_val(st, "operating_income"), _val(st, "revenue")),
        "net_margin": r(_val(st, "net_income"), _val(st, "revenue")),
        "current_ratio": r(_val(st, "current_assets"), _val(st, "current_liabilities")),
        "debt_to_equity": r(_val(st, "total_debt"), _val(st, "total_equity")),
        "free_cash_flow": ocf - abs(capex) if ocf is not None and capex is not None else None,
    }
