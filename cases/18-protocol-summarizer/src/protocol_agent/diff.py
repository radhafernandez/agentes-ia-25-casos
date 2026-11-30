"""Diferencial determinista entre versiones del protocolo; el modelo solo explica el impacto de cambios ya detectados."""

from __future__ import annotations

from difflib import SequenceMatcher

from agentkit import prompts
from agentkit.citations import normalize
from agentkit.guardrails import wrap_untrusted
from agentkit.providers import LLMProvider

from .schemas import AmendmentImpact, ProtocolSpec

MATERIALS = {
    "criterio": ["checklist de elegibilidad", "guion de precalificación", "reglas de precalificación (FHIR)"],
    "visita": ["calendario de visitas", "hojas de trabajo por visita", "agenda de pacientes en curso"],
    "procedimiento": ["hojas de trabajo por visita", "requisiciones de laboratorio", "calendario de visitas"],
    "dosis": ["manual de farmacia", "hoja de dispensación"],
    "concomitante": ["lista de medicación concomitante", "guion de revisión de medicación"],
}
ROLES = {"coordinador", "investigador", "farmacia", "laboratorio"}


def _sim(a: str, b: str) -> float:
    return SequenceMatcher(None, normalize(a), normalize(b)).ratio()


def compare(old: ProtocolSpec, new: ProtocolSpec) -> list[dict]:
    changes: list[dict] = []

    def add(kind, ref, change, before, after):
        changes.append({"change_id": f"C{len(changes) + 1}", "kind": kind, "ref": ref, "change": change, "before": before, "after": after,
                        "materials": MATERIALS[kind]})

    oc = {c.id: c for c in old.criteria}
    nc = {c.id: c for c in new.criteria}
    for cid in sorted(set(oc) | set(nc)):
        if cid not in nc:
            add("criterio", cid, "eliminado", oc[cid].text, "")
        elif cid not in oc:
            add("criterio", cid, "agregado", "", nc[cid].text)
        elif _sim(oc[cid].text, nc[cid].text) < 0.999:
            add("criterio", cid, "modificado", oc[cid].text, nc[cid].text)

    ov = {v.visit_id: v for v in old.visits}
    nv = {v.visit_id: v for v in new.visits}
    for vid in sorted(set(ov) | set(nv)):
        if vid not in nv:
            add("visita", vid, "eliminada", ov[vid].name, "")
            continue
        if vid not in ov:
            add("visita", vid, "agregada", "", f"{nv[vid].name}, día {nv[vid].day}")
            continue
        a, b = ov[vid], nv[vid]
        if (a.day, a.window_minus, a.window_plus) != (b.day, b.window_minus, b.window_plus):
            add("visita", vid, "día o ventana", f"día {a.day} (-{a.window_minus}/+{a.window_plus})", f"día {b.day} (-{b.window_minus}/+{b.window_plus})")
        for p in sorted(set(b.procedures) - set(a.procedures)):
            add("procedimiento", vid, "agregado", "", p)
        for p in sorted(set(a.procedures) - set(b.procedures)):
            add("procedimiento", vid, "eliminado", p, "")

    od = {normalize(d.drug + d.arm): d for d in old.dosing}
    for d in new.dosing:
        o = od.get(normalize(d.drug + d.arm))
        now = f"{d.dose} {d.route} {d.frequency}; {d.adjustments}"
        if not o:
            add("dosis", d.drug, "agregada", "", now)
        elif normalize(f"{o.dose} {o.route} {o.frequency}; {o.adjustments}") != normalize(now):
            add("dosis", d.drug, "modificada", f"{o.dose} {o.route} {o.frequency}; {o.adjustments}", now)

    om = {normalize(m.description): m for m in old.concomitant}
    for m in new.concomitant:
        if normalize(m.description) not in om:
            best = max(om.values(), key=lambda x: _sim(x.description, m.description), default=None)
            if best and _sim(best.description, m.description) > 0.6:
                add("concomitante", m.status, "modificada", best.description, m.description)
            else:
                add("concomitante", m.status, "agregada", "", m.description)
    return changes


def explain(changes: list[dict], llm: LLMProvider) -> tuple[AmendmentImpact, list[str]]:
    import json

    if not changes:
        return AmendmentImpact(summary="Sin cambios en criterios, calendario, dosis ni medicación concomitante.", impacts=[]), []
    imp = llm.generate_json(prompts.load(__file__, "amendment"), wrap_untrusted(json.dumps(changes, ensure_ascii=False), "cambios"),
                            AmendmentImpact, max_tokens=3000)
    ids = {c["change_id"] for c in changes}
    issues = []
    good = []
    for i in imp.impacts:
        if i.change_id not in ids:
            issues.append(f"impacto sobre un cambio inexistente ({i.change_id}) descartado")
            continue
        bad = [r for r in i.roles if r not in ROLES]
        if bad:
            issues.append(f"{i.change_id}: roles desconocidos {bad} ignorados")
            i.roles = [r for r in i.roles if r in ROLES]
        good.append(i)
    covered = {i.change_id for i in good}
    issues += [f"{c} sin explicación del modelo: revisar manualmente" for c in sorted(ids - covered)]
    imp.impacts = good
    return imp, issues
