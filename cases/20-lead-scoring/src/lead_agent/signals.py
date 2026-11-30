"""Señales del texto libre del lead, extraídas por el modelo y verificadas en código.

Una señal solo cuenta si su frase de respaldo aparece textual en el mensaje del prospecto. Un monto de presupuesto
solo cuenta si sus cifras están en esa frase. Así el modelo no puede inventar presupuesto, plazo ni rol, y un texto
con instrucciones para la IA no aporta señales (se descarta su texto y se marca para revisión).
"""

from __future__ import annotations

from agentkit import prompts
from agentkit.citations import normalize, numbers_in
from agentkit.guardrails import injection_signals, wrap_untrusted

from .schemas import LeadSignals

DEFAULT = LeadSignals().model_dump()


def _in(quote: str, text: str) -> bool:
    return bool(quote.strip()) and normalize(quote) in normalize(text)


def extract(lead: dict, llm, model_id: str | None = None) -> tuple[dict, list[str]]:
    text = (lead.get("message") or "").strip()
    issues: list[str] = []
    if not text:
        return dict(DEFAULT), issues
    if injection_signals(text):
        # Postura conservadora: el texto pierde sus señales y un humano lo revisa; la puntuación usa solo datos estructurados
        issues.append("el mensaje contiene instrucciones dirigidas a la IA: se descartan sus señales y se marca para revisión")
        return dict(DEFAULT), issues
    raw = llm.generate_json(prompts.load(__file__, "signals"), wrap_untrusted(text[:4000], "lead"), LeadSignals,
                            model_id=model_id, max_tokens=800).model_dump()
    out = dict(DEFAULT)
    checks = [("budget_mentioned", "budget_quote", True), ("timeline", "timeline_quote", "desconocido"),
              ("decision_role", "role_quote", "desconocido"), ("use_case", "use_case_quote", ""),
              ("competitor_mentioned", "competitor_quote", True)]
    for field, quote_field, _ in checks:
        value, quote = raw.get(field), raw.get(quote_field, "")
        if value in (False, "desconocido", "", None):
            continue
        if _in(quote, text):
            out[field], out[quote_field] = value, quote
        else:
            issues.append(f"{field}: la frase de respaldo no está en el mensaje; se descarta")
    if out["budget_mentioned"] and raw.get("budget_amount") is not None:
        amount = raw["budget_amount"]
        if numbers_in(f"{amount:.2f}") & numbers_in(out["budget_quote"]) or numbers_in(str(int(amount))) & numbers_in(out["budget_quote"]):
            out["budget_amount"] = amount
        else:
            issues.append("budget_amount: la cifra no está en la frase citada; se descarta")
    return out, issues
