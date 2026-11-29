"""Pipeline del caso 2: comunicado -> KPIs con citas -> sorpresas (código) -> thesis check (buy)
o borrador de nota + cumplimiento (sell) -> verificación de citas -> solicitud de aprobación."""

from __future__ import annotations

import json

from pydantic import BaseModel

from agentkit import prompts
from agentkit.citations import Claim, numbers_in, verify_claim
from agentkit.documents import Document, corpus_of
from agentkit.guardrails import injection_signals, wrap_untrusted
from agentkit.hitl import ApprovalRequest
from agentkit.providers import LLMProvider
from agentkit.telemetry import step

from .analytics import evaluate_quant_pillars, surprise_table, surprises
from .compliance import REQUIRED_DISCLAIMERS, check_note
from .schemas import ComplianceResult, EarningsExtraction, Profile, ResearchNote, Surprise, Thesis, ThesisCheck


class AnalysisResult(BaseModel):
    profile: Profile
    extraction: EarningsExtraction
    surprises: list[Surprise]
    thesis_check: ThesisCheck | None = None
    note: ResearchNote | None = None
    compliance: ComplianceResult | None = None
    unverified: list[dict]
    verification_rate: float
    security_alerts: list[str]


def _P(name: str, **kw) -> str:
    return prompts.load(__file__, name, **kw)


def _verify(claims: list[Claim], corpus, allowed: set[str]) -> tuple[list[dict], int]:
    bad = []
    for c in claims:
        r = verify_claim(c, corpus)
        if r.verified:
            continue
        if r.reason.startswith("cifras sin respaldo"):
            ev = " ".join(corpus[x.doc_id][x.page] for x in c.citations)
            if numbers_in(c.text) - numbers_in(ev) <= allowed:
                continue
        bad.append({"claim": c.text, "reason": r.reason})
    return bad, len(claims)


def analyze(
    release: Document,
    ticker: str,
    consensus: dict[str, float],
    profile: Profile,
    llm: LLMProvider,
    thesis: Thesis | None = None,
    restricted: set[str] | None = None,
    fast_model_id: str | None = None,
) -> AnalysisResult:
    corpus = corpus_of([release])
    alerts = injection_signals(release.text)
    wrapped = "\n\n".join(wrap_untrusted(f"doc_id={release.doc_id} page={n}\n{t}", release.doc_id) for n, t in release.pages.items())

    with step("extract_kpis", ticker=ticker):
        ext = llm.generate_json(_P("extract_kpis"), f"Ticker: {ticker}\n\n{wrapped}", EarningsExtraction, model_id=fast_model_id)

    with step("surprises"):
        sup = surprises(ext, consensus)
        table = surprise_table(sup)
        allowed = set()
        for s in sup:
            if s.surprise_pct is not None:
                allowed |= numbers_in(f"{s.surprise_pct * 100:+.1f}")
            if s.consensus is not None:
                allowed |= numbers_in(str(s.consensus))

    claims: list[Claim] = list(ext.management_highlights)
    result = AnalysisResult(profile=profile, extraction=ext, surprises=sup, unverified=[], verification_rate=0.0, security_alerts=alerts)

    if profile == Profile.buy:
        if thesis is None:
            raise ValueError("El perfil buy requiere una tesis registrada para el ticker.")
        with step("thesis_check"):
            quant = evaluate_quant_pillars(thesis, ext)
            payload = {"tesis": json.loads(thesis.model_dump_json()), "kpis": json.loads(ext.model_dump_json()),
                       "sorpresas": table, "pilares_cuantitativos_evaluados": quant}
            check = llm.generate_json(_P("thesis_check"), json.dumps(payload, ensure_ascii=False), ThesisCheck)
            # El código prevalece sobre el modelo en pilares cuantitativos
            for p in check.pillars:
                if p.pillar_id in quant:
                    p.status = quant[p.pillar_id]
            if "invalida" in quant.values() and check.verdict == "confirma":
                check.verdict = "debilita"
            result.thesis_check = check
            claims += [e for p in check.pillars for e in p.evidence]
    else:
        with step("research_note"):
            payload = {"kpis": json.loads(ext.model_dump_json()), "sorpresas": table, "disclaimers_obligatorios": REQUIRED_DISCLAIMERS}
            note = llm.generate_json(_P("research_note"), json.dumps(payload, ensure_ascii=False), ResearchNote, max_tokens=8000)
            result.note = note
            result.compliance = check_note(note, restricted or set())
            claims += list(note.key_takeaways) + [c for s in note.sections for c in s.paragraphs]

    with step("verify"):
        bad, total = _verify(claims, corpus, allowed)
        result.unverified = bad
        result.verification_rate = round(1 - len(bad) / total, 4) if total else 0.0
    return result


def approval_for(result: AnalysisResult, artifact_uri: str) -> ApprovalRequest:
    flags = [f"{len(result.unverified)} afirmaciones sin verificar"] if result.unverified else []
    flags += [f"Posible inyección: {a}" for a in result.security_alerts]
    if result.profile == Profile.buy:
        role, summary = "portfolio_manager", f"Thesis check {result.extraction.ticker} {result.extraction.period}: {result.thesis_check.verdict}"
    else:
        flags += result.compliance.reasons
        role, summary = "supervisor_research_y_cumplimiento", f"Borrador de nota {result.extraction.ticker} {result.extraction.period}"
    return ApprovalRequest(case="02-buy-sell-agent", artifact_uri=artifact_uri, summary=summary, risk_flags=flags, approver_role=role)
