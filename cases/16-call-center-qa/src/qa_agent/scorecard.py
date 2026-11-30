"""Ficha de calidad: criterios verificables y reglas deterministas para los criterios objetivos.

method:
  regla           decide el código con patrones (regex) en la ventana y el hablante indicados
  modelo          decide el modelo, con cita literal obligatoria
  regla_o_modelo  si la regla encuentra el patrón, cumple por regla; si no, decide el modelo (cubre paráfrasis)
critical: si un criterio crítico no se cumple, la interacción queda en falla crítica (puntaje 0 si critical_zeroes_score).
"""

from __future__ import annotations

import re
import unicodedata

import yaml

from .schemas import CriterionResult, Transcript


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


def load(text: str | bytes) -> dict:
    sc = yaml.safe_load(text)
    ids = [c["id"] for c in sc["criteria"]]
    if len(ids) != len(set(ids)):
        raise ValueError("IDs de criterios duplicados en la ficha")
    for c in sc["criteria"]:
        if c.get("method", "modelo") in ("regla", "regla_o_modelo") and not c.get("patterns"):
            raise ValueError(f"{c['id']}: method {c['method']} requiere patterns")
    return sc


def applies(c: dict, t: Transcript) -> bool:
    return not c.get("channels") or t.channel in c["channels"]


def window(c: dict, t: Transcript):
    w = c.get("window_s")
    for s in t.segments:
        if c.get("speaker", "any") not in ("any", s.speaker):
            continue
        if w and s.start_s > w and t.channel == "voz":
            continue
        if c.get("window_messages") and t.channel != "voz" and s.idx >= c["window_messages"]:
            continue
        yield s


def rule_check(c: dict, t: Transcript) -> CriterionResult | None:
    """Devuelve el resultado si la regla decide; None si debe decidir el modelo."""
    pats = [re.compile(norm(p)) for p in c.get("patterns", [])]
    for s in window(c, t):
        for p in pats:
            m = p.search(norm(s.text))
            if m:
                return CriterionResult(criterion_id=c["id"], answer="si", segment_idx=s.idx, quote=s.text, rationale=f"regla: patrón «{m.group(0)}»")
    if c.get("method") == "regla":
        return CriterionResult(criterion_id=c["id"], answer="no", rationale="regla: no se encontró el patrón en la ventana")
    return None


def score(sc: dict, results: dict[str, CriterionResult], t: Transcript) -> dict:
    total = got = 0.0
    critical_fail = []
    for c in sc["criteria"]:
        r = results.get(c["id"])
        if not r or r.answer == "na" or not applies(c, t):
            continue
        total += c.get("weight", 1)
        if r.answer == "si":
            got += c.get("weight", 1)
        elif c.get("critical"):
            critical_fail.append(c["id"])
    pct = round(100 * got / total, 1) if total else None
    if critical_fail and sc.get("critical_zeroes_score", True):
        pct = 0.0
    return {"score": pct, "critical_fail": critical_fail}
