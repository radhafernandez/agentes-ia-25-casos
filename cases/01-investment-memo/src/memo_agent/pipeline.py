"""Pipeline del memo de inversión: flujo determinista con pasos LLM.

ingesta -> extracción financiera -> métricas (código) -> riesgos -> mercado ->
redacción -> verificación de citas -> render Word/Excel -> solicitud de aprobación.

Cada paso queda trazado con OpenTelemetry. El modelo se inyecta (LLMProvider), por lo que
el mismo código corre en Bedrock, Agent Platform o Foundry, y en pruebas con FakeProvider.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from agentkit.citations import numbers_in, verify_claim
from agentkit.documents import Document, corpus_of
from agentkit.guardrails import injection_signals, wrap_untrusted
from agentkit.hitl import ApprovalRequest
from agentkit.providers import LLMProvider
from agentkit.search import BM25Index
from agentkit.telemetry import step

from .metrics import compute_all, format_pct, metrics_table_markdown
from .schemas import TEMPLATE_SECTIONS, ExtractedFinancials, InvestmentMemo, MarketReport, RiskReport, VerifiedMemo
from .tools import market_data


def _prompts_dir() -> Path:
    here = Path(__file__).resolve()
    for candidate in (here.parent / "prompts", here.parents[2] / "prompts", Path.cwd() / "prompts"):
        if candidate.is_dir():
            return candidate
    raise FileNotFoundError("No se encontró la carpeta prompts/")


PROMPTS = _prompts_dir()

FIN_QUERIES = [
    "estado de resultados ingresos ventas costo EBITDA utilidad neta",
    "income statement revenue EBITDA net income",
    "balance general efectivo deuda total",
    "flujo de caja operativo capex inversiones",
]
RISK_QUERIES = [
    "concentración clientes porcentaje de ventas principal cliente",
    "cambio de control terminación exclusividad contrato",
    "litigio demanda contingencia fiscal laboral",
    "personal clave dependencia licencia permiso regulatorio",
    "ajustes EBITDA no recurrentes",
]


def load_prompt(name: str) -> str:
    return (PROMPTS / f"{name}.md").read_text(encoding="utf-8")


@dataclass
class DealInput:
    deal_id: str
    company: str
    thesis: str
    documents: list[Document]


def _context(index: BM25Index, queries: list[str], k_each: int = 4, max_units: int = 14) -> tuple[str, list[str]]:
    seen, blocks, alerts = set(), [], []
    for q in queries:
        for h in index.search(q, k=k_each):
            key = (h.doc_id, h.page)
            if key in seen or len(seen) >= max_units:
                continue
            seen.add(key)
            alerts += injection_signals(h.text)
            blocks.append(wrap_untrusted(f"doc_id={h.doc_id} page={h.page}\n{h.text}", source=h.doc_id))
    return "\n\n".join(blocks), alerts


def _claim_ok(claim, corpus, allowed_numbers: set[str]) -> tuple[bool, str]:
    result = verify_claim(claim, corpus)
    if result.verified:
        return True, ""
    if result.reason.startswith("cifras sin respaldo"):
        missing = numbers_in(claim.text) - numbers_in(" ".join(corpus[c.doc_id][c.page] for c in claim.citations))
        if missing <= allowed_numbers:
            return True, ""
    return False, result.reason


def run(deal: DealInput, llm: LLMProvider, fast_model_id: str | None = None) -> VerifiedMemo:
    index = BM25Index(deal.documents)
    corpus = corpus_of(deal.documents)

    with step("extract_financials", deal=deal.deal_id):
        ctx, alerts = _context(index, FIN_QUERIES)
        fin = llm.generate_json(
            load_prompt("extract_financials"),
            f"Empresa: {deal.company}\n\nFragmentos del data room:\n{ctx}",
            ExtractedFinancials,
            model_id=fast_model_id,
        )

    with step("compute_metrics"):
        metrics = compute_all(fin)
        allowed = set()
        for m in metrics:
            for v in (m.revenue_growth, m.gross_margin, m.ebitda_margin, m.net_margin, m.cash_conversion):
                allowed |= numbers_in(format_pct(v))
            if m.net_leverage is not None:
                allowed |= numbers_in(f"{m.net_leverage:.2f}")
            if m.net_debt is not None:
                allowed |= numbers_in(f"{m.net_debt:,.0f}")

    with step("risks"):
        rctx, ralerts = _context(index, RISK_QUERIES)
        alerts += ralerts
        risks = llm.generate_json(load_prompt("risks"), f"Empresa: {deal.company}\n\nFragmentos:\n{rctx}", RiskReport)

    with step("market"):
        raw_market = market_data(f"tamaño de mercado, crecimiento y competidores de {deal.company}")
        market = llm.generate_json(
            load_prompt("market"),
            f"Empresa: {deal.company}\nTesis: {deal.thesis}\nResultados de herramientas:\n{raw_market}",
            MarketReport,
        )

    with step("write_memo"):
        payload = {
            "company": deal.company,
            "thesis": deal.thesis,
            "template": [{"key": k, "title": t} for k, t in TEMPLATE_SECTIONS],
            "financials": json.loads(fin.model_dump_json()),
            "metrics_table": metrics_table_markdown(metrics),
            "risks": json.loads(risks.model_dump_json()),
            "market": json.loads(market.model_dump_json()),
        }
        memo = llm.generate_json(load_prompt("writer"), json.dumps(payload, ensure_ascii=False), InvestmentMemo, max_tokens=12000)

    with step("verify"):
        unverified, total = [], 0
        for section in memo.sections:
            for claim in section.paragraphs:
                total += 1
                ok, reason = _claim_ok(claim, corpus, allowed)
                if not ok:
                    unverified.append({"section": section.key, "claim": claim.text, "reason": reason})
        for risk in risks.risks:
            total += 1
            from agentkit.citations import Claim

            ok, reason = _claim_ok(Claim(text=risk.title, citations=risk.citations), corpus, allowed)
            if not ok:
                unverified.append({"section": "risks", "claim": risk.title, "reason": reason})
        if alerts:
            unverified.append({"section": "security", "claim": "Posible inyección en documentos", "reason": "; ".join(sorted(set(alerts)))[:500]})
        rate = 1 - (len([u for u in unverified if u["section"] != "security"]) / total) if total else 0.0

    return VerifiedMemo(
        memo=memo, financials=fin, metrics=metrics, risks=risks, market=market,
        unverified_claims=unverified, verification_rate=round(rate, 4),
    )


def approval_for(result: VerifiedMemo, deal_id: str, artifact_uri: str) -> ApprovalRequest:
    flags = [f"{len(result.unverified_claims)} afirmaciones sin verificar"] if result.unverified_claims else []
    flags += [r.title for r in result.risks.risks if r.severity.value in ("alta", "crítica")]
    return ApprovalRequest(
        case="01-investment-memo",
        artifact_uri=artifact_uri,
        summary=f"Borrador de memo para {result.memo.company} (deal {deal_id}). Verificación: {result.verification_rate:.0%}.",
        risk_flags=flags,
        approver_role="analista_responsable_del_deal",
    )
