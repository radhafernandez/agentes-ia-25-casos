"""Pipelines del caso 4.

extract_filing (emisores SEC):
  EDGAR -> secciones (código) -> cifras XBRL y derivadas (código) -> factores de riesgo (modelo, con citas)
  -> comparación con el filing comparable anterior (código) -> MD&A (modelo, con citas) -> verificación.
extract_statements (emisores sin XBRL, PDF):
  texto -> estados financieros con citas (modelo) -> cita contiene la cifra (código) -> identidades contables (código).
"""

from __future__ import annotations

import json
from collections.abc import Callable

from agentkit import prompts
from agentkit.citations import Citation, normalize, verify_all
from agentkit.documents import Document
from agentkit.guardrails import injection_signals, wrap_untrusted
from agentkit.providers import LLMProvider
from agentkit.sec import EdgarSource, Filing
from agentkit.telemetry import step

from . import analysis, xbrl
from .schemas import Check, FilingExtraction, FinancialStatements, MdaAnalysis, RiskFactor, RiskFactors, StatementsResult
from .sections import paginate, split_sections

PAGES_PER_CALL = 8
MIN_RISK_SECTION = 1500  # los 10-Q suelen remitir al 10-K ("no material changes")


def _P(name: str, **kw) -> str:
    return prompts.load(__file__, name, **kw)


def _block(doc: Document, page_numbers: list[int]) -> str:
    return "\n\n".join(wrap_untrusted(f"doc_id={doc.doc_id} page={n}\n{doc.pages[n]}", doc.doc_id) for n in page_numbers)


def _cite_ok(c: Citation, doc: Document) -> bool:
    return c.doc_id == doc.doc_id and c.page in doc.pages and normalize(c.quote) in normalize(doc.pages[c.page])


def doc_id_for(ticker: str, filing: Filing) -> str:
    return f"{ticker.upper()}-{filing.form.replace('/', '')}-{filing.report_date}"


def build_document(ticker: str, filing: Filing, text: str) -> tuple[Document, dict[str, list[int]], list[str]]:
    sections = split_sections(text, filing.form)
    pages, ranges = paginate(sections, ["risk_factors", "mdna", "legal_proceedings", "market_risk"])
    doc = Document(doc_id_for(ticker, filing), pages, {"form": filing.form, "accession": filing.accession})
    return doc, ranges, sorted(sections)


def extract_risks(doc: Document, risk_pages: list[int], llm: LLMProvider) -> tuple[list[RiskFactor], list[dict]]:
    if not risk_pages or sum(len(doc.pages[p]) for p in risk_pages) < MIN_RISK_SECTION:
        return [], []
    risks, invalid = [], []
    for i in range(0, len(risk_pages), PAGES_PER_CALL):
        batch = risk_pages[i : i + PAGES_PER_CALL]
        with step("risk_factors", doc=doc.doc_id, pages=len(batch)):
            out = llm.generate_json(_P("risk_factors"), _block(doc, batch), RiskFactors, max_tokens=8000)
        for r in out.risk_factors:
            if _cite_ok(r.citation, doc):
                risks.append(r)
            else:
                invalid.append({"section": "risk_factors", "title": r.title, "quote": r.citation.quote[:120]})
    seen, unique = set(), []
    for r in risks:  # un encabezado puede quedar en el borde de dos lotes
        k = normalize(r.title)
        if k not in seen:
            seen.add(k)
            unique.append(r)
    return unique, invalid


def extract_filing(
    source: EdgarSource,
    ticker: str,
    form: str,
    llm: LLMProvider,
    fiscal_year: int | None = None,
    period_end: str | None = None,
    risk_cache: Callable[[Filing], list[RiskFactor] | None] | None = None,
    save_risks: Callable[[Filing, list[RiskFactor]], None] | None = None,
) -> FilingExtraction:
    cik = source.cik(ticker)
    filing = source.find(cik, form, fiscal_year, period_end)
    with step("download", accession=filing.accession):
        text = source.primary_text(filing)
        facts_json = source.companyfacts(cik)
    doc, ranges, found = build_document(ticker, filing, text)
    alerts = injection_signals(text)

    with step("xbrl"):
        facts = xbrl.select_facts(facts_json, filing.accession, filing.report_date, filing.form)
        prior_facts = xbrl.select_facts(facts_json, filing.accession, filing.report_date, filing.form, prior=True)
        derived = xbrl.derive(facts, prior_facts)
        checks = xbrl.checks(facts)

    risks, invalid = extract_risks(doc, ranges.get("risk_factors", []), llm)
    if save_risks:
        save_risks(filing, risks)

    prev_filing = source.previous(filing)
    prev_risks = None
    if prev_filing is not None and risks:
        prev_risks = risk_cache(prev_filing) if risk_cache else None
        if prev_risks is None:
            prev_doc, prev_ranges, _ = build_document(ticker, prev_filing, source.primary_text(prev_filing))
            prev_risks, _ = extract_risks(prev_doc, prev_ranges.get("risk_factors", []), llm)
            if save_risks:
                save_risks(prev_filing, prev_risks)
    risk_diff = analysis.diff_risks(risks, prev_risks, prev_filing.accession if prev_filing else None)

    mda_pages = ranges.get("mdna", []) + ranges.get("legal_proceedings", [])
    if mda_pages:
        xbrl_block = json.dumps({k: {"valor": f.value, "unidad": f.unit, "concepto": f.concept} for k, f in facts.items()}, ensure_ascii=False)
        with step("mdna", pages=len(mda_pages)):
            mda = llm.generate_json(_P("mdna"), f"XBRL del período (oficial):\n{xbrl_block}\n\n{_block(doc, mda_pages[:24])}", MdaAnalysis, max_tokens=8000)
        claims = [d.explanation for d in mda.drivers] + mda.outlook + mda.liquidity + mda.legal_proceedings
        for c, v in zip(claims, verify_all(claims, {doc.doc_id: doc.pages}), strict=True):
            if not v.verified:
                invalid.append({"section": "mdna", "text": c.text[:160], "reason": v.reason})
        bad = {i["text"] for i in invalid if i.get("section") == "mdna"}
        mda.drivers = [d for d in mda.drivers if d.explanation.text[:160] not in bad]
        mda.outlook = [c for c in mda.outlook if c.text[:160] not in bad]
        mda.liquidity = [c for c in mda.liquidity if c.text[:160] not in bad]
        mda.legal_proceedings = [c for c in mda.legal_proceedings if c.text[:160] not in bad]
    else:
        mda = MdaAnalysis(drivers=[])

    for needed in ("mdna",) + (("risk_factors",) if filing.form.startswith("10-K") else ()):
        if needed not in found:
            checks.append(Check(name=f"seccion_{needed}", passed=False, detail="no se encontró el encabezado; revise el documento"))

    return FilingExtraction(
        ticker=ticker.upper(), cik=cik, form=filing.form, accession=filing.accession, fiscal_year=filing.fiscal_year,
        period_end=filing.report_date, source_url=source.url(filing), facts=facts, derived=derived, risk_factors=risks,
        risk_diff=risk_diff, mda=mda, sections_found=found, checks=checks, invalid_citations=invalid, security_alerts=alerts,
    )


def extract_statements(doc: Document, llm: LLMProvider) -> StatementsResult:
    pages = sorted(doc.pages)
    with step("statements", doc=doc.doc_id, pages=len(pages)):
        st = llm.generate_json(_P("statements"), _block(doc, pages[:30]), FinancialStatements, max_tokens=6000)
    invalid = analysis.validate_statement_citations(st, doc.pages, doc.doc_id)
    return StatementsResult(doc_id=doc.doc_id, statements=st, derived=analysis.statement_derived(st),
                            checks=analysis.statement_checks(st), invalid_citations=invalid)
