"""Evaluación determinista de ofertas: descalificaciones, puntaje económico, totales, ranking y alertas.

El modelo propone evidencias y puntajes técnicos con cita; este módulo limita, verifica y calcula. La adjudicación la
recomienda el comité evaluador.
"""

from __future__ import annotations

import re
from statistics import mean

from agentkit.citations import normalize, parse_number

from .schemas import BidExtraction, BidResult, TenderSpec


def value_in_quote(value: float | None, quote: str | None) -> bool:
    if value is None or not quote:
        return False
    return any((v := parse_number(raw)) is not None and abs(v - value) < 0.005 for raw in re.findall(r"\d[\d.,]*", quote))


def shingles(text: str, k: int = 6) -> set[str]:
    words = re.findall(r"\w+", normalize(text))
    return {" ".join(words[i:i + k]) for i in range(max(0, len(words) - k + 1))}


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def evaluate(spec: TenderSpec, bids: list[BidExtraction], bid_texts: dict[str, str], cfg: dict) -> list[BidResult]:
    low_pct = float(cfg.get("abnormally_low_pct", 0.20))
    sim_threshold = float(cfg.get("similarity_threshold", 0.35))
    guarantee_tol = float(cfg.get("guarantee_tolerance", 0.0))
    econ = next((c for c in spec.criteria if c.kind == "economico"), None)
    results = []
    for b in bids:
        reasons, flags = [], []
        docs = {normalize(d.name): d for d in b.documents}
        for rd in spec.required_docs:
            d = docs.get(normalize(rd.name))
            if not d or not d.present:
                (reasons if rd.disqualifying else flags).append(f"falta documento: {rd.name}")
        if b.total_price is None or not value_in_quote(b.total_price, b.price_citation.quote if b.price_citation else None):
            reasons.append("precio total no verificable en la oferta")
            price = None
        else:
            price = b.total_price
        if spec.bid_guarantee_pct and price:
            needed = price * spec.bid_guarantee_pct / 100
            if b.guarantee_amount is None or not value_in_quote(b.guarantee_amount, b.guarantee_citation.quote if b.guarantee_citation else None):
                reasons.append("garantía de seriedad no verificable")
            elif b.guarantee_amount + 1e-6 < needed * (1 - guarantee_tol):
                reasons.append(f"garantía insuficiente: {b.guarantee_amount:,.2f} < {needed:,.2f} ({spec.bid_guarantee_pct}%)")
        technical = {}
        ev = {e.criterion_id: e for e in b.evidence}
        for c in spec.criteria:
            if c.kind == "puntaje_tecnico":
                e = ev.get(c.id)
                pts = min(max(e.proposed_points, 0.0), c.max_points) if e and e.citation else 0.0
                if e and not e.citation and e.proposed_points:
                    flags.append(f"{c.id}: puntaje sin evidencia citada, se asigna 0")
                technical[c.id] = round(pts, 2)
            elif c.kind == "cumple_no_cumple":
                e = ev.get(c.id)
                if not e or e.complies is not True or not e.citation:
                    reasons.append(f"no cumple: {c.name}")
        if spec.budget and price and price > spec.budget:
            flags.append(f"supera el presupuesto de referencia ({price:,.2f} > {spec.budget:,.2f})")
        results.append(BidResult(bidder=b.bidder, price=price, technical=technical, economic=0, total=0,
                                 disqualified=bool(reasons), reasons=reasons, flags=flags))
    valid = [r for r in results if not r.disqualified and r.price]
    if valid:
        lowest = min(r.price for r in valid)
        avg = mean(r.price for r in valid)
        for r in valid:
            r.economic = round(econ.max_points * lowest / r.price, 2) if econ else 0
            if len(valid) >= 3 and r.price < avg * (1 - low_pct):
                r.flags.append(f"oferta anormalmente baja: {r.price:,.2f} está {100 * (1 - r.price / avg):.0f}% bajo el promedio; solicitar justificación")
    for r in results:
        r.total = round(sum(r.technical.values()) + r.economic, 2)
    shs = {name: shingles(text) for name, text in bid_texts.items()}
    names = sorted(shs)
    for i, a in enumerate(names):
        for b_ in names[i + 1:]:
            sim = jaccard(shs[a], shs[b_])
            if sim >= sim_threshold:
                for r in results:
                    if r.bidder in (a, b_):
                        r.flags.append(f"texto muy similar a la oferta de {b_ if r.bidder == a else a} (Jaccard {sim:.2f}): revisar posible colusión")
    ranked = sorted([r for r in results if not r.disqualified], key=lambda r: -r.total)
    for i, r in enumerate(ranked, 1):
        r.rank = i
    return sorted(results, key=lambda r: (r.rank is None, r.rank or 0))
