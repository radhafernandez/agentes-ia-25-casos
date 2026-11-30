"""Evaluación de una interacción contra la ficha de calidad.

1. Redacción de datos sensibles (el modelo nunca ve tarjetas, cédulas, correos ni teléfonos) y riesgo crítico si el
   cliente dictó o escribió una tarjeta o su código de seguridad.
2. Criterios no aplicables al canal: na por código. Criterios con regla: decide el código.
3. Un solo llamado al modelo para los criterios restantes, motivo de contacto, resolución, sentimiento y riesgos.
4. Verificación: toda respuesta "si" necesita una cita literal que exista en el segmento indicado, del hablante y dentro
   de la ventana del criterio; los riesgos también. Lo que no se verifica, o se apoya en un segmento con confianza de
   transcripción baja, queda en "revision" y no cuenta en el puntaje hasta que un analista lo confirme.
5. Puntaje ponderado por código; un criterio crítico incumplido deja la interacción en falla crítica.
"""

from __future__ import annotations

from agentkit import prompts
from agentkit.guardrails import injection_signals, wrap_untrusted
from agentkit.providers import LLMProvider
from agentkit.telemetry import step

from . import scorecard as sc_mod
from .redact import redact_segments
from .schemas import CriterionResult, Evaluation, Transcript

ALERT_RISKS = {"amenaza_regulador", "dato_sensible", "queja_formal"}


def ts(seconds: float) -> str:
    return f"{int(seconds // 60):02d}:{int(seconds % 60):02d}"


def render(t: Transcript) -> str:
    who = {"agente": "AGENTE", "cliente": "CLIENTE"}
    lines = [f"[{s.idx}] ({ts(s.start_s)}) {who[s.speaker]}: {s.text}" for s in t.segments]
    return f"Canal: {t.channel}\n" + wrap_untrusted("\n".join(lines), "transcripcion")


def criteria_text(criteria: list[dict]) -> str:
    out = []
    for c in criteria:
        parts = [f"{c['id']} ({c['type']}): {c['question']}"]
        if c.get("speaker", "any") != "any":
            parts.append(f"  Evidencia del: {c['speaker']}")
        if c.get("window_s"):
            parts.append(f"  Ventana: primeros {c['window_s']} segundos (voz)")
        for k, label in (("cumple", "Cumple"), ("no_cumple", "No cumple")):
            if c.get(k):
                parts.append(f"  {label}: " + " | ".join(c[k]))
        parts.append(f"  Puede ser na: {'sí, ' + c.get('na_when', '') if c.get('allow_na') else 'no'}")
        out.append("\n".join(parts))
    return "\n\n".join(out)


def _verify(r: CriterionResult, c: dict, t: Transcript, min_conf: float) -> str:
    """'' si la respuesta es válida; motivo de revisión en otro caso."""
    if r.answer == "na":
        return "" if c.get("allow_na") else "respondió na en un criterio que siempre aplica"
    if r.answer == "no":
        return ""
    if r.segment_idx is None or not (0 <= r.segment_idx < len(t.segments)):
        return "cumple sin segmento citado"
    seg = t.segments[r.segment_idx]
    if not r.quote or sc_mod.norm(r.quote) not in sc_mod.norm(seg.text):
        return "la cita no está en el segmento indicado"
    if c.get("speaker", "any") not in ("any", seg.speaker):
        return f"la cita es del {seg.speaker}, el criterio exige evidencia del {c['speaker']}"
    if c.get("window_s") and t.channel == "voz" and seg.start_s > c["window_s"]:
        return f"la cita está en {ts(seg.start_s)}, fuera de la ventana de {c['window_s']} s"
    if seg.confidence < min_conf:
        return f"confianza de transcripción baja ({seg.confidence:.2f}) en el segmento citado"
    return ""


def evaluate(t: Transcript, sc: dict, llm: LLMProvider) -> dict:
    min_conf = float(sc.get("min_transcript_confidence", 0.75))
    segments, pii_events = redact_segments(t.segments)
    tr = t.model_copy(update={"segments": segments})
    results: dict[str, CriterionResult] = {}
    method: dict[str, str] = {}
    review: dict[str, str] = {}
    pending = []
    for c in sc["criteria"]:
        if not sc_mod.applies(c, tr):
            results[c["id"]], method[c["id"]] = CriterionResult(criterion_id=c["id"], answer="na", rationale=f"no aplica al canal {tr.channel}"), "codigo"
        elif c.get("method", "modelo") in ("regla", "regla_o_modelo") and (r := sc_mod.rule_check(c, tr)):
            seg = tr.segments[r.segment_idx] if r.segment_idx is not None else None
            if seg and seg.confidence < min_conf:
                review[c["id"]] = f"regla con evidencia de confianza baja ({seg.confidence:.2f}) en {ts(seg.start_s)}"
            else:
                results[c["id"]], method[c["id"]] = r, "regla"
        else:
            pending.append(c)

    system = prompts.load(__file__, "evaluate", criteria=criteria_text(pending) if pending else "(ninguno: solo resumen y riesgos)")
    with step("qa_evaluate"):
        ev = llm.generate_json(system, render(tr), Evaluation, max_tokens=3000)
    got = {r.criterion_id: r for r in ev.results}
    for c in pending:
        r = got.get(c["id"])
        if r is None:
            review[c["id"]] = "el modelo no respondió este criterio"
            continue
        why = _verify(r, c, tr, min_conf)
        if why:
            review[c["id"]] = why
        else:
            results[c["id"]], method[c["id"]] = r, "modelo"

    risks, issues = [], []
    for k in ev.risks:
        if 0 <= k.segment_idx < len(tr.segments) and k.quote and sc_mod.norm(k.quote) in sc_mod.norm(tr.segments[k.segment_idx].text):
            risks.append({"type": k.type, "segment_idx": k.segment_idx, "start": ts(tr.segments[k.segment_idx].start_s), "quote": k.quote, "source": "modelo"})
        else:
            issues.append(f"riesgo {k.type} descartado: cita no verificada")
    for e in pii_events:
        risks.append({"type": "dato_sensible", "segment_idx": e["segment_idx"], "start": ts(e["start_s"]),
                      "quote": f"el cliente dictó o escribió: {', '.join(e['kinds'])} (redactado)", "source": "codigo"})
    if injection_signals(" ".join(s.text for s in tr.segments)):
        issues.append("la interacción contiene texto dirigido a sistemas de IA (tratado como dato)")

    s = sc_mod.score(sc, results, tr)
    model_critical = [cid for cid in s["critical_fail"] if method.get(cid) == "modelo"]
    rows = []
    for c in sc["criteria"]:
        r = results.get(c["id"])
        seg = tr.segments[r.segment_idx] if r and r.segment_idx is not None and 0 <= r.segment_idx < len(tr.segments) else None
        rows.append({"criterion_id": c["id"], "name": c["name"], "type": c["type"], "critical": bool(c.get("critical")),
                     "answer": r.answer if r else "revision", "method": method.get(c["id"], "revision"),
                     "quote": r.quote if r else "", "segment_idx": r.segment_idx if r else None, "start": ts(seg.start_s) if seg else "",
                     "rationale": r.rationale if r else "", "review_reason": review.get(c["id"], "")})
    status = "revision" if review or model_critical else "ok"
    return {
        "interaction_id": t.interaction_id, "agent_id": t.agent_id, "team": t.team, "channel": t.channel, "started_at": t.started_at,
        "duration_s": t.duration_s, "status": status, "score": s["score"], "critical_fail": s["critical_fail"],
        "critical_needs_human": model_critical, "results": rows, "contact_reason": ev.contact_reason, "resolution": ev.resolution,
        "sentiment_end": ev.sentiment_end, "summary": ev.summary, "risks": risks, "issues": issues,
        "alert": bool(s["critical_fail"] or any(r["type"] in ALERT_RISKS for r in risks)),
        "segments": [seg.model_dump() for seg in tr.segments],  # redactados: evidencia para el supervisor
    }
