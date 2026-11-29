"""Pipeline de due diligence transaccional.

Por documento (en paralelo y con caché idempotente): clasificación (modelo rápido) ->
extracción por tipo con citas -> verificación de citas. Luego: playbook en código ->
reporte ejecutivo -> issue list (Excel) + reporte (Word) + solicitudes de información.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from pydantic import BaseModel, Field

from agentkit import prompts
from agentkit.citations import Citation, Claim, normalize
from agentkit.documents import Document
from agentkit.guardrails import injection_signals, wrap_untrusted
from agentkit.providers import LLMProvider
from agentkit.telemetry import step

from .rules import evaluate
from .schemas import Classification, ContractTerms, DocType, Extraction, Finding, LitigationTerms

CONTRACT_TYPES = {DocType.customer_contract, DocType.supplier_contract, DocType.employment, DocType.lease, DocType.financing, DocType.ip}


class ReportSummary(BaseModel):
    executive_summary: str
    key_issues: list[Claim]
    information_requests: list[str] = Field(default_factory=list)


class DDResult(BaseModel):
    deal_id: str
    extractions: list[Extraction]
    findings: list[Finding]
    report: ReportSummary
    invalid_citations: list[dict]
    low_confidence_docs: list[str]
    security_alerts: list[dict]


def _P(name: str, **kw) -> str:
    return prompts.load(__file__, name, **kw)


def _doc_block(doc: Document, max_pages: int = 40) -> str:
    pages = sorted(doc.pages.items())[:max_pages]
    return "\n\n".join(wrap_untrusted(f"doc_id={doc.doc_id} page={n}\n{t}", doc.doc_id) for n, t in pages)


def process_document(doc: Document, llm: LLMProvider, fast_model_id: str | None = None) -> Extraction:
    block = _doc_block(doc)
    with step("classify", doc=doc.doc_id):
        cls = llm.generate_json(_P("classify"), block[:12000], Classification, model_id=fast_model_id)
    contract = litigation = None
    with step("extract", doc=doc.doc_id, type=cls.doc_type.value):
        if cls.doc_type in CONTRACT_TYPES:
            contract = llm.generate_json(_P("extract_contract"), block, ContractTerms)
        elif cls.doc_type == DocType.litigation:
            litigation = llm.generate_json(_P("extract_litigation"), block, LitigationTerms)
    summary = f"{cls.doc_type.value} con {cls.counterparty}" if cls.counterparty else cls.doc_type.value
    return Extraction(doc_id=doc.doc_id, classification=cls, contract=contract, litigation=litigation, summary=summary)


def _citation_ok(c: Citation, docs: dict[str, Document]) -> bool:
    d = docs.get(c.doc_id)
    return bool(d and c.page in d.pages and normalize(c.quote) in normalize(d.pages[c.page]))


def validate_citations(ext: Extraction, docs: dict[str, Document]) -> list[dict]:
    """Anula campos cuya cita no existe en el documento (no se usan para reglas) y los reporta."""
    bad = []
    for terms in (ext.contract, ext.litigation):
        if terms is None:
            continue
        for name, f in terms:
            if hasattr(f, "citation") and f.citation is not None and not _citation_ok(f.citation, docs):
                bad.append({"doc_id": ext.doc_id, "field": name, "quote": f.citation.quote[:120]})
                f.value, f.citation = None, None
    return bad


def run(
    deal_id: str,
    documents: list[Document],
    llm: LLMProvider,
    playbook: dict,
    materiality: dict[str, float] | None = None,
    cache: dict[str, dict] | None = None,
    fast_model_id: str | None = None,
    workers: int = 4,
) -> DDResult:
    docs = {d.doc_id: d for d in documents}
    cache = cache if cache is not None else {}
    alerts = [{"doc_id": d.doc_id, "signals": s} for d in documents if (s := injection_signals(d.text))]

    pending = [d for d in documents if d.doc_id not in cache]
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        for ext in pool.map(lambda d: process_document(d, llm, fast_model_id), pending):
            cache[ext.doc_id] = json.loads(ext.model_dump_json())
    extractions = [Extraction.model_validate(cache[d.doc_id]) for d in documents]

    invalid = [b for e in extractions for b in validate_citations(e, docs)]
    low_conf = [e.doc_id for e in extractions if e.classification.confidence < 0.6]

    with step("playbook"):
        findings = evaluate(extractions, playbook, materiality)

    with step("report"):
        payload = {
            "deal_id": deal_id,
            "documentos": [{"doc_id": e.doc_id, "tipo": e.classification.doc_type.value, "resumen": e.summary} for e in extractions],
            "hallazgos": [json.loads(f.model_dump_json()) for f in findings],
            "documentos_baja_confianza": low_conf,
        }
        report = llm.generate_json(_P("report"), json.dumps(payload, ensure_ascii=False), ReportSummary, max_tokens=6000)

    return DDResult(deal_id=deal_id, extractions=extractions, findings=findings, report=report,
                    invalid_citations=invalid, low_confidence_docs=low_conf, security_alerts=alerts)
