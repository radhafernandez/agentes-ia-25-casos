"""Revisión del contrato: reglas del playbook + propuestas del modelo, verificadas y combinadas por código.

- La calificación final de cada cláusula es la más severa entre regla y modelo.
- Cada edición debe citar un fragmento exacto del párrafo indicado dentro del segmento de la cláusula; si no, no se aplica.
- Una línea roja sin edición válida queda como comentario con la posición preferida y el lenguaje modelo.
- Las cláusulas obligatorias faltantes se agregan con el lenguaje modelo aprobado (texto del playbook, no del modelo).
- Escalamiento: líneas rojas, cláusulas fuera del playbook con riesgo alto, monto mayor al umbral, contrato sin playbook,
  o texto del contrato dirigido a la IA.
"""

from __future__ import annotations

from difflib import SequenceMatcher

from agentkit import prompts
from agentkit.guardrails import injection_signals, wrap_untrusted
from agentkit.providers import LLMProvider
from agentkit.telemetry import step

from .redline import Edit, Insertion
from .rules import SEVERITY, Playbook, RuleResult, Segment, evaluate, map_clauses
from .schemas import ContractReview


def render_playbook(pb: Playbook) -> str:
    out = [f"PLAYBOOK {pb.data['name']} versión {pb.version}"]
    for c in pb.data["clauses"]:
        out.append(f"[{c['id']}] {c['name']}{' (obligatoria)' if c.get('required') else ''}")
        for k, label in (("preferred", "Posición preferida"), ("fallback", "Respaldo aceptable")):
            if c.get(k):
                out.append(f"  {label}: {c[k]}")
        for r in c.get("red_lines", []):
            out.append(f"  Línea roja: {r}")
        out.append(f"  Lenguaje modelo: {c.get('model_language', '').strip()}")
    return "\n".join(out)


def render_contract(segs: list[Segment]) -> str:
    lines = []
    for s in segs:
        lines.append(f"== {s.id} ({s.clause_id or 'sin cláusula del playbook'}) ==")
        lines += [f"[¶{i}] {t}" for i, t in zip(s.paragraphs, s.texts, strict=True)]
    return "\n".join(lines)


def review(segs: list[Segment], pb: Playbook, meta: dict, llm: LLMProvider) -> dict:
    map_clauses(segs, pb)
    rules = evaluate(segs, pb)
    by_seg = {s.id: s for s in segs}
    para_text = {i: t for s in segs for i, t in zip(s.paragraphs, s.texts, strict=True)}
    rule_lines = "\n".join(f"- {r.clause_id} ({r.segment_id}): {r.rating}: {r.message}" for r in rules) or "(sin hallazgos de reglas)"
    user = (render_playbook(pb) + "\n\nHALLAZGOS DE LAS REGLAS DEL PLAYBOOK (obligatorios de atender):\n" + rule_lines +
            "\n\nCONTRATO DE LA CONTRAPARTE:\n" + wrap_untrusted(render_contract(segs), "contrato"))
    with step("contract_review"):
        cr = llm.generate_json(prompts.load(__file__, "review"), user, ContractReview, max_tokens=6000)

    issues: list[str] = []
    contract_text = " ".join(t for s in segs for t in s.texts)
    injection = bool(injection_signals(contract_text))
    if injection:
        issues.append("el contrato contiene texto dirigido a la IA revisora; se trató como dato y se informa al abogado")

    clauses: dict[str, dict] = {}
    for r in rules:
        c = clauses.setdefault(r.clause_id, {"clause_id": r.clause_id, "name": pb.clauses[r.clause_id]["name"], "rating": "aceptable",
                                             "method": [], "issues": [], "segment_id": r.segment_id, "edits": [], "comment": ""})
        if SEVERITY[r.rating] > SEVERITY[c["rating"]]:
            c["rating"] = r.rating
        c["method"].append("regla")
        c["issues"].append(r.message)
    for rv in cr.reviews:
        if rv.clause_id not in pb.clauses:
            issues.append(f"el modelo citó una cláusula inexistente en el playbook ({rv.clause_id}); descartada")
            continue
        seg = by_seg.get(rv.segment_id)
        c = clauses.setdefault(rv.clause_id, {"clause_id": rv.clause_id, "name": pb.clauses[rv.clause_id]["name"], "rating": "aceptable",
                                              "method": [], "issues": [], "segment_id": rv.segment_id, "edits": [], "comment": ""})
        if SEVERITY[rv.rating] > SEVERITY[c["rating"]]:
            c["rating"] = rv.rating
        if rv.rating != "aceptable":
            c["method"].append("modelo")
            c["issues"].append(rv.issue)
        c["comment"] = rv.comment
        for e in rv.edits:
            text = para_text.get(e.paragraph)
            if seg is None or e.paragraph not in seg.paragraphs or text is None:
                issues.append(f"{rv.clause_id}: edición en un párrafo fuera de la cláusula (¶{e.paragraph}); descartada")
                continue
            start = text.find(e.quote) if e.quote else -1
            if start < 0:
                issues.append(f"{rv.clause_id}: el fragmento a reemplazar no está textual en ¶{e.paragraph}; queda como comentario")
                continue
            if len(e.quote) > 200 and SequenceMatcher(None, e.quote, e.replacement).ratio() < 0.3:
                issues.append(f"{rv.clause_id}: reescritura extensa en ¶{e.paragraph}; revise la legibilidad del redline")
            c["edits"].append({"paragraph": e.paragraph, "start": start, "end": start + len(e.quote), "quote": e.quote, "replacement": e.replacement})

    out_of_pb = [o.model_dump() for o in cr.out_of_playbook if o.segment_id in by_seg and not by_seg[o.segment_id].clause_id]

    edits: list[Edit] = []
    insertions: list[Insertion] = []
    n = 0
    for cid, c in sorted(clauses.items(), key=lambda kv: (-SEVERITY[kv[1]["rating"]], kv[0])):
        c["method"] = sorted(set(c["method"]))
        if c["rating"] == "aceptable":
            continue
        cl = pb.clauses[cid]
        base_comment = (c["comment"] or f"Proponemos ajustar esta cláusula a nuestra política: {cl.get('preferred', '')}").strip()
        detail = f" Motivo: {'; '.join(dict.fromkeys(c['issues']))}." if c["issues"] else ""
        for e in c["edits"]:
            n += 1
            e["change_id"] = f"C{n}"
            edits.append(Edit(e["paragraph"], e["start"], e["end"], e["replacement"], f"{base_comment}{detail} (Playbook {pb.version})", e["change_id"]))
        if not c["edits"]:
            seg = by_seg.get(c["segment_id"]) if c["segment_id"] else None
            if seg and len(seg.paragraphs) > (1 if seg.number else 0):
                p = seg.paragraphs[1 if seg.number else 0]
                n += 1
                c["edits"].append({"paragraph": p, "start": 0, "end": 0, "quote": "", "replacement": "", "change_id": f"C{n}"})
                edits.append(Edit(p, 0, len(para_text[p]), para_text[p],
                                  f"{base_comment}{detail} Lenguaje sugerido: {cl.get('model_language', '').strip()} (Playbook {pb.version}; sin edición automática)",
                                  f"C{n}"))
    present = {s.clause_id for s in segs if s.clause_id}
    last = max([int(s.number.split(".")[0]) for s in segs if s.number] or [0])
    missing = []
    for cid, cl in pb.clauses.items():
        if cl.get("required") and cid not in present and cid not in clauses:
            last += 1
            n += 1
            missing.append(cid)
            insertions.append(Insertion(f"{last}. {cl['name']}", cl["model_language"].strip(),
                                        f"Cláusula obligatoria según nuestra política, ausente en el borrador. (Playbook {pb.version})", f"C{n}"))
            clauses[cid] = {"clause_id": cid, "name": cl["name"], "rating": "negociar", "method": ["regla"], "issues": ["cláusula obligatoria ausente"],
                            "segment_id": None, "edits": [{"inserted": True, "change_id": f"C{n}", "replacement": cl["model_language"].strip()}], "comment": ""}

    red = [c["clause_id"] for c in clauses.values() if c["rating"] == "linea_roja"]
    reasons = [f"líneas rojas: {', '.join(red)}"] if red else []
    if any(o["risk"] == "alto" for o in out_of_pb):
        reasons.append("cláusulas fuera del playbook con riesgo alto")
    limit = pb.data.get("escalate_above_amount")
    if limit and (meta.get("amount") or 0) > limit:
        reasons.append(f"monto mayor a {limit:,}")
    if injection:
        reasons.append("texto del contrato dirigido a la IA")
    return {"clauses": list(clauses.values()), "edits": edits, "insertions": insertions, "missing": missing, "out_of_playbook": out_of_pb,
            "summary": cr.summary, "issues": issues, "escalate": reasons, "playbook_version": pb.version, "rules": [r.__dict__ for r in rules]}


__all__ = ["review", "RuleResult"]
