"""Coaching semanal por agente: 2 fortalezas y 2 oportunidades con ejemplos verificados. Lo revisa el supervisor antes de compartir.

Cada punto debe referirse a una interacción del agente en la semana, a un criterio con el resultado coherente
(fortaleza = cumple, oportunidad = no cumple) y a una cita que exista en esa interacción. Los puntos que no cumplen
se descartan y se completan con un respaldo determinista (criterios con mayor y menor cumplimiento).
"""

from __future__ import annotations

import json
from collections import defaultdict

from agentkit import prompts
from agentkit.guardrails import wrap_untrusted
from agentkit.providers import LLMProvider

from .schemas import Coaching, CoachingItem
from .scorecard import norm


def agent_stats(records: list[dict]) -> dict:
    by_c = defaultdict(lambda: {"si": 0, "no": 0})
    for r in records:
        for x in r["results"]:
            if x["answer"] in ("si", "no"):
                by_c[x["criterion_id"]][x["answer"]] += 1
    compliance = {c: round(100 * v["si"] / (v["si"] + v["no"]), 1) for c, v in by_c.items() if v["si"] + v["no"]}
    scores = [r["score"] for r in records if r["score"] is not None]
    return {"interactions": len(records), "avg_score": round(sum(scores) / len(scores), 1) if scores else None,
            "critical_fails": sum(1 for r in records if r["critical_fail"]), "alerts": sum(1 for r in records if r["alert"]),
            "compliance": compliance, "names": {x["criterion_id"]: x["name"] for r in records for x in r["results"]}}


def _valid(item: CoachingItem, records: dict[str, dict], expected: str) -> str:
    rec = records.get(item.interaction_id)
    if not rec:
        return "interacción ajena al agente o inexistente"
    res = next((x for x in rec["results"] if x["criterion_id"] == item.criterion_id), None)
    if not res or res["answer"] != expected:
        return f"el criterio {item.criterion_id} no está en {expected} en esa interacción"
    if not item.quote or not any(norm(item.quote) in norm(s["text"]) for s in rec["segments"]):
        return "la cita no está en la interacción"
    return ""


def _fallback(kind: str, stats: dict, records: list[dict], used: set) -> CoachingItem | None:
    expected = "si" if kind == "strength" else "no"
    order = sorted(stats["compliance"].items(), key=lambda kv: kv[1], reverse=(kind == "strength"))
    for cid, _ in order:
        if cid in used:
            continue
        for r in records:
            x = next((y for y in r["results"] if y["criterion_id"] == cid and y["answer"] == expected), None)
            if x:
                seg = r["segments"][x["segment_idx"]]["text"] if x["segment_idx"] is not None else r["segments"][0]["text"]
                verb = "Cumplió de forma consistente" if kind == "strength" else "Reforzar"
                return CoachingItem(criterion_id=cid, interaction_id=r["interaction_id"], quote=seg,
                                    text=f"{verb}: {stats['names'][cid]} ({stats['compliance'][cid]} % de cumplimiento en la semana).")
    return None


def build(agent_id: str, records: list[dict], llm: LLMProvider) -> tuple[Coaching, list[str], dict]:
    stats = agent_stats(records)
    payload = [{"interaction_id": r["interaction_id"], "score": r["score"], "summary": r["summary"],
                "results": [{k: x[k] for k in ("criterion_id", "name", "answer", "quote", "rationale")} for x in r["results"]],
                "transcript": [f"[{s['idx']}] {s['speaker'].upper()}: {s['text']}" for s in r["segments"]]} for r in records]
    user = f"AGENTE: {agent_id}\nESTADÍSTICAS: {json.dumps({k: stats[k] for k in ('interactions', 'avg_score', 'compliance')}, ensure_ascii=False)}\n\n"
    user += "EVALUACIONES DE LA SEMANA:\n" + wrap_untrusted(json.dumps(payload, ensure_ascii=False), "evaluaciones")
    c = llm.generate_json(prompts.load(__file__, "coaching"), user, Coaching, max_tokens=2000)
    by_id = {r["interaction_id"]: r for r in records}
    issues, out = [], {"strengths": [], "opportunities": []}
    for kind, expected in (("strengths", "si"), ("opportunities", "no")):
        for item in getattr(c, kind):
            why = _valid(item, by_id, expected)
            if why:
                issues.append(f"{kind[:-1]} descartada ({item.criterion_id}): {why}")
            elif len(out[kind]) < 2 and item.criterion_id not in {i.criterion_id for i in out[kind]}:
                out[kind].append(item)
        while len(out[kind]) < 2:
            fb = _fallback(kind[:-1] if kind == "strengths" else "opportunity", stats, records, {i.criterion_id for i in out[kind]})
            if not fb:
                break
            out[kind].append(fb)
            issues.append(f"{kind[:-1]} completada con respaldo determinista ({fb.criterion_id})")
    return Coaching(strengths=out["strengths"], opportunities=out["opportunities"], message=c.message), issues, stats
