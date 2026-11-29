"""Cálculos deterministas: sorpresas contra consenso y evaluación de pilares cuantitativos."""

from __future__ import annotations

import operator

from .schemas import EarningsExtraction, Surprise, Thesis

_OPS = {">=": operator.ge, "<=": operator.le, ">": operator.gt, "<": operator.lt}
METRICS = ("revenue", "eps_diluted", "operating_income", "ebitda")


def surprises(ext: EarningsExtraction, consensus: dict[str, float]) -> list[Surprise]:
    out = []
    for m in METRICS:
        actual = getattr(ext, m).value
        cons = consensus.get(m)
        pct = None
        if actual is not None and cons not in (None, 0):
            pct = (actual - cons) / abs(cons)
        out.append(Surprise(metric=m, actual=actual, consensus=cons, surprise_pct=pct))
    return out


def evaluate_quant_pillars(thesis: Thesis, ext: EarningsExtraction, derived: dict[str, float] | None = None) -> dict[str, str]:
    """Evalúa pilares con métrica y umbral. Devuelve pillar_id -> confirma | invalida | sin_datos.

    derived permite métricas calculadas aguas arriba (ej. margen operativo = op_income / revenue).
    """
    values = {m: getattr(ext, m).value for m in METRICS}
    if values["revenue"] and values["operating_income"] is not None:
        values["operating_margin"] = values["operating_income"] / values["revenue"]
    values.update(derived or {})
    status = {}
    for p in thesis.pillars:
        if not p.metric or p.operator not in _OPS or p.threshold is None:
            continue
        v = values.get(p.metric)
        status[p.id] = "sin_datos" if v is None else ("confirma" if _OPS[p.operator](v, p.threshold) else "invalida")
    return status


def surprise_table(rows: list[Surprise]) -> str:
    lines = ["| Métrica | Real | Consenso | Sorpresa |", "|---|---|---|---|"]
    for s in rows:
        pct = "n.d." if s.surprise_pct is None else f"{s.surprise_pct * 100:+.1f} %"
        lines.append(f"| {s.metric} | {s.actual if s.actual is not None else 'n.d.'} | {s.consensus if s.consensus is not None else 'n.d.'} | {pct} |")
    return "\n".join(lines)
