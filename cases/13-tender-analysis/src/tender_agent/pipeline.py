"""Extracción con citas de las bases y de cada oferta.

bases  -> criterios (con puntaje), documentos exigidos, garantía, presupuesto, penalidades (modelo, citas verificadas)
oferta -> documentos presentes, precio, garantía, evidencia por criterio (modelo, citas verificadas en la propia oferta)
La evaluación numérica está en evaluation.py.
"""

from __future__ import annotations

import json

from agentkit import prompts
from agentkit.citations import Citation, normalize
from agentkit.documents import Document
from agentkit.guardrails import injection_signals, wrap_untrusted
from agentkit.providers import LLMProvider
from agentkit.telemetry import step

from .schemas import BidExtraction, TenderSpec


def _P(name: str, **kw) -> str:
    return prompts.load(__file__, name, **kw)


def _block(docs: list[Document], max_pages: int = 40) -> str:
    out = []
    for d in docs:
        for n in sorted(d.pages)[:max_pages]:
            out.append(wrap_untrusted(f"doc_id={d.doc_id} page={n}\n{d.pages[n]}", d.doc_id))
    return "\n\n".join(out)


def _ok(c: Citation | None, docs: dict[str, Document]) -> bool:
    return bool(c and c.doc_id in docs and c.page in docs[c.doc_id].pages and normalize(c.quote) in normalize(docs[c.doc_id].pages[c.page]))


def analyze_tender(docs: list[Document], llm: LLMProvider) -> tuple[TenderSpec, list[str]]:
    by = {d.doc_id: d for d in docs}
    with step("tender_spec"):
        spec = llm.generate_json(_P("tender"), _block(docs), TenderSpec, max_tokens=6000)
    issues = []
    keep = []
    for c in spec.criteria:
        if _ok(c.citation, by):
            keep.append(c)
        else:
            issues.append(f"criterio sin cita verificable descartado: {c.name}")
    for i, c in enumerate(keep, 1):
        c.id = f"C{i}"
    spec.criteria = keep
    docs_ok = [d for d in spec.required_docs if _ok(d.citation, by)]
    issues += [f"documento exigido sin cita descartado: {d.name}" for d in spec.required_docs if d not in docs_ok]
    spec.required_docs = docs_ok
    total = sum(c.max_points for c in spec.criteria if c.kind != "cumple_no_cumple")
    if abs(total - 100) > 0.01:
        issues.append(f"los puntajes de los criterios suman {total:g}, no 100: revise las bases")
    if not any(c.kind == "economico" for c in spec.criteria):
        issues.append("no se identificó criterio económico")
    return spec, issues


def extract_bid(bidder: str, docs: list[Document], spec: TenderSpec, llm: LLMProvider) -> tuple[BidExtraction, list[str]]:
    by = {d.doc_id: d for d in docs}
    reqs = {"documentos_exigidos": [d.name for d in spec.required_docs],
            "criterios": [{"criterion_id": c.id, "nombre": c.name, "tipo": c.kind, "maximo": c.max_points, "descripcion": c.description} for c in spec.criteria if c.kind != "economico"]}
    with step("bid", bidder=bidder):
        b = llm.generate_json(_P("bid", bidder=bidder), f"Requisitos de las bases:\n{json.dumps(reqs, ensure_ascii=False)}\n\nOferta:\n{_block(docs)}",
                              BidExtraction, max_tokens=6000)
    b.bidder = bidder
    issues = []
    for d in b.documents:
        if d.present and not _ok(d.citation, by):
            issues.append(f"documento '{d.name}' sin evidencia en la oferta")
            d.present, d.citation = False, None
    for e in b.evidence:
        if e.citation and not _ok(e.citation, by):
            issues.append(f"{e.criterion_id}: cita no encontrada en la oferta")
            e.citation = None
    if b.price_citation and not _ok(b.price_citation, by):
        b.price_citation = None
    if b.guarantee_citation and not _ok(b.guarantee_citation, by):
        b.guarantee_citation = None
    if any(injection_signals(d.text) for d in docs):
        issues.append("la oferta contiene texto dirigido a sistemas de IA (posible manipulación)")
    return b, issues
