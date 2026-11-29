"""Triage de alertas y análisis de incidentes.

triage: hallazgos crudos nuevos -> normalización (código) -> correlación, IOC, ATT&CK y puntaje (código)
        -> para incidentes media o superior: análisis con pasos citados del runbook y acciones propuestas (modelo)
        -> citas verificadas y acciones validadas contra las entidades del incidente (código) -> aprobación humana.
Ninguna acción de contención se ejecuta automáticamente.
"""

from __future__ import annotations

import json

from agentkit import prompts
from agentkit.citations import verify_all
from agentkit.documents import Document
from agentkit.guardrails import injection_signals, wrap_untrusted
from agentkit.providers import LLMProvider
from agentkit.search import BM25Index
from agentkit.telemetry import step

from .schemas import Incident, IncidentAnalysis

ANALYZE_FROM = {"media", "alta", "critica"}


def parse_records(raw: bytes) -> list[dict]:
    """JSON Lines, un arreglo JSON u objetos JSON concatenados (Firehose sin delimitador)."""
    text = raw.decode("utf-8", errors="replace").strip()
    if not text:
        return []
    if text.startswith("["):
        return json.loads(text)
    dec, i, out = json.JSONDecoder(), 0, []
    while i < len(text):
        while i < len(text) and text[i] in " \r\n\t":
            i += 1
        if i >= len(text):
            break
        obj, i = dec.raw_decode(text, i)
        out.append(obj)
    return out


def entities(inc: Incident) -> set[str]:
    vals = {inc.entity, inc.id}
    for a in inc.alerts:
        vals |= {v for v in (a.resource, a.principal, a.src_ip, a.dst_ip, a.domain) if v}
    return vals


def analyze(inc: Incident, runbooks: list[Document], llm: LLMProvider) -> tuple[IncidentAnalysis, list[dict]]:
    query = " ".join({a.type for a in inc.alerts} | {a.title for a in inc.alerts} | set(inc.tactics))
    hits = BM25Index(runbooks).search(query, 5) if runbooks else []
    by_id = {d.doc_id: d for d in runbooks}
    ctx = "\n\n".join(wrap_untrusted(f"doc_id={h.doc_id} page={h.page}\n{by_id[h.doc_id].pages[h.page]}", h.doc_id) for h in hits)
    facts = {"incidente": inc.id, "entidad": inc.entity, "severidad_calculada": inc.severity, "puntaje": inc.score, "motivos": inc.reasons,
             "tacticas_attack": inc.tactics, "ioc": inc.ioc_matches, "activo": inc.asset,
             "alertas": [a.model_dump(exclude={"raw_ref"}) for a in inc.alerts[:30]]}
    # Los títulos y campos de las alertas pueden contener texto controlado por el atacante: se envían como datos no confiables
    user = "Hechos del incidente (calculados por el sistema):\n" + wrap_untrusted(json.dumps(facts, ensure_ascii=False), "alertas") + "\n\nRunbooks:\n" + ctx
    with step("incident_analysis", incident=inc.id):
        an = llm.generate_json(prompts.load(__file__, "incident"), user, IncidentAnalysis, max_tokens=4000)
    problems = []
    corpus = {d.doc_id: d.pages for d in runbooks}
    keep = []
    for c, v in zip(an.next_steps, verify_all(an.next_steps, corpus), strict=True):
        if v.verified:
            keep.append(c)
        else:
            problems.append({"step": c.text[:120], "reason": v.reason})
    an.next_steps = keep
    allowed = entities(inc)
    valid_actions = []
    for act in an.proposed_actions:
        if act.target in allowed:
            valid_actions.append(act)
        else:
            problems.append({"action": act.action, "target": act.target, "reason": "objetivo fuera de las entidades del incidente"})
    an.proposed_actions = valid_actions
    if any(injection_signals(f"{a.title} {a.type}") for a in inc.alerts):
        problems.append({"reason": "posible inyección de instrucciones en campos de la alerta"})
    return an, problems
