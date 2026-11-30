"""Calibración con QA humano: concordancia y kappa de Cohen por criterio.

Etiquetas humanas en qa/calibration/*.jsonl: {"interaction_id": ..., "analyst": ..., "results": {"C1": "si", "C2": "no", ...}}.
Los criterios en revisión se excluyen y se reportan aparte (son trabajo pendiente del analista, no desacuerdos).
"""

from __future__ import annotations

from collections import Counter, defaultdict


def kappa(pairs: list[tuple[str, str]]) -> float | None:
    n = len(pairs)
    if n == 0:
        return None
    po = sum(a == b for a, b in pairs) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(ca[k] * cb[k] for k in set(ca) | set(cb)) / (n * n)
    return 1.0 if pe == 1 else round((po - pe) / (1 - pe), 3)


def compare(evaluations: dict[str, dict], human: list[dict], scorecard: dict) -> dict:
    pairs: dict[str, list[tuple[str, str]]] = defaultdict(list)
    disagreements, pending = [], 0
    for h in human:
        ev = evaluations.get(h["interaction_id"])
        if not ev:
            continue
        auto = {x["criterion_id"]: x for x in ev["results"]}
        for cid, label in h["results"].items():
            x = auto.get(cid)
            if not x or x["answer"] == "revision":
                pending += 1
                continue
            pairs[cid].append((x["answer"], label))
            if x["answer"] != label:
                disagreements.append({"interaction_id": h["interaction_id"], "criterion_id": cid, "agente_ia": x["answer"], "qa": label,
                                      "quote": x["quote"], "rationale": x["rationale"]})
    types = {c["id"]: c["type"] for c in scorecard["criteria"]}
    per = {cid: {"n": len(p), "agreement": round(100 * sum(a == b for a, b in p) / len(p), 1), "kappa": kappa(p), "type": types.get(cid, "")}
           for cid, p in sorted(pairs.items())}

    def overall(kind):
        ps = [x for cid, p in pairs.items() if types.get(cid) == kind for x in p]
        return round(100 * sum(a == b for a, b in ps) / len(ps), 1) if ps else None

    return {"per_criterion": per, "objective_agreement": overall("objetivo"), "subjective_agreement": overall("subjetivo"),
            "disagreements": disagreements, "pending_review": pending,
            "targets": {"objetivo": scorecard.get("targets", {}).get("objetivo", 90), "subjetivo": scorecard.get("targets", {}).get("subjetivo", 80)}}
