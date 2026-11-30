"""Extracción estructurada del protocolo con verificación determinista.

- Cada elemento (campo de la sinopsis, criterio, visita, dosis, medicación concomitante) lleva una cita literal que debe
  existir en la página indicada; si no, se descarta y queda en issues.
- Calendario: el día objetivo y la ventana deben aparecer en la cita; días crecientes, ventanas no negativas y sin
  solapamiento entre visitas consecutivas; procedimientos normalizados.
- Criterios: IDs únicos, prefijo coherente con el tipo (I/E), aviso de posibles criterios compuestos, reglas de
  precalificación validadas (tipos, códigos CIE-10 y LOINC con formato válido); lo inválido pasa a "manual".
"""

from __future__ import annotations

import re

from agentkit import prompts
from agentkit.citations import Citation, normalize
from agentkit.documents import Document
from agentkit.guardrails import injection_signals, wrap_untrusted
from agentkit.providers import LLMProvider
from agentkit.telemetry import step

from .schemas import ProtocolSpec, Rule

_ICD = re.compile(r"^[A-TV-Z]\d{2}(\.[0-9A-Z]{1,4})?$")
_LOINC = re.compile(r"^\d{1,7}-\d$")


def cited(c: Citation, docs: dict[str, Document]) -> bool:
    d = docs.get(c.doc_id)
    return bool(d and c.quote and normalize(c.quote) in normalize(d.pages.get(c.page, "")))


def _ints(text: str) -> set[int]:
    return {abs(int(x)) for x in re.findall(r"-?\d+", text)}


def proc_key(p: str) -> str:
    return normalize(p).strip(" .")


def validate_rule(r: Rule) -> tuple[Rule, str]:
    why = ""
    if r.type in ("condition_present", "condition_absent") and (not r.codes or not all(_ICD.match(c) for c in r.codes)):
        why = f"códigos CIE-10 inválidos {r.codes}"
    elif r.type == "lab_range" and (not _LOINC.match(r.loinc or "") or (r.min is None and r.max is None)):
        why = f"LOINC o límites inválidos ({r.loinc}, {r.min}-{r.max})"
    elif r.type == "age" and r.min is None and r.max is None:
        why = "edad sin límites"
    elif r.type in ("medication_present", "medication_recent") and not r.drugs:
        why = "sin medicamentos"
    elif r.type == "medication_recent" and not r.days:
        why = "sin ventana de días"
    if why:
        return Rule(type="manual"), why
    return r, ""


def extract(docs: list[Document], llm: LLMProvider) -> tuple[ProtocolSpec, list[str]]:
    by = {d.doc_id: d for d in docs}
    block = "\n\n".join(wrap_untrusted(f"doc_id={d.doc_id} page={n}\n{t}", d.doc_id) for d in docs for n, t in sorted(d.pages.items()))
    with step("protocol_extract"):
        spec = llm.generate_json(prompts.load(__file__, "extract"), block, ProtocolSpec, max_tokens=8000)
    issues: list[str] = []
    if any(injection_signals(t) for d in docs for t in d.pages.values()):
        issues.append("el documento contiene texto dirigido a sistemas de IA (tratado como dato)")

    for name in ("phase", "sponsor", "design", "primary_objective", "primary_endpoint", "sample_size", "duration"):
        f = getattr(spec.synopsis, name)
        if not cited(f.citation, by):
            issues.append(f"sinopsis.{name}: cita no encontrada")
            f.value = "[NO VERIFICADO]"

    keep, seen = [], set()
    for c in spec.criteria:
        if not cited(c.citation, by):
            issues.append(f"{c.id}: cita no encontrada; criterio descartado")
            continue
        if c.id in seen:
            issues.append(f"{c.id}: identificador duplicado")
            continue
        if (c.kind == "inclusion") != c.id.upper().startswith("I"):
            issues.append(f"{c.id}: el prefijo no coincide con el tipo {c.kind}")
        if re.search(r"\b(y|o)\b.*\b(y|o)\b", normalize(c.text)) and len(c.text) > 120:
            issues.append(f"{c.id}: posible criterio compuesto; revisar si debe dividirse")
        c.rule, why = validate_rule(c.rule)
        if why:
            issues.append(f"{c.id}: regla de precalificación inválida ({why}); queda como revisión manual")
        seen.add(c.id)
        keep.append(c)
    spec.criteria = keep

    visits = []
    for v in spec.visits:
        if not cited(v.citation, by):
            issues.append(f"{v.visit_id}: cita no encontrada; visita descartada")
            continue
        nums = _ints(v.citation.quote)
        missing = [x for x in {abs(v.day), v.window_minus, v.window_plus} if x and x not in nums]
        if missing:
            issues.append(f"{v.visit_id}: día o ventana {sorted(missing)} no aparecen en la cita")
        if v.window_minus < 0 or v.window_plus < 0:
            issues.append(f"{v.visit_id}: ventana negativa")
        v.procedures = sorted({proc_key(p) for p in v.procedures})
        quote = normalize(v.citation.quote)
        absent = [p for p in v.procedures if p not in quote]
        if absent:
            issues.append(f"{v.visit_id}: procedimientos que no están en la cita: {absent}")
        visits.append(v)
    visits.sort(key=lambda v: v.day)
    for a, b in zip(visits, visits[1:], strict=False):
        if a.day == b.day:
            issues.append(f"{a.visit_id} y {b.visit_id}: mismo día objetivo")
        elif a.day + a.window_plus >= b.day - b.window_minus:
            issues.append(f"{a.visit_id} y {b.visit_id}: las ventanas se solapan")
    spec.visits = visits

    spec.dosing = [d for d in spec.dosing if cited(d.citation, by) or issues.append(f"dosis {d.drug}: cita no encontrada")]
    spec.concomitant = [m for m in spec.concomitant if cited(m.citation, by) or issues.append(f"concomitante: cita no encontrada ({m.description[:40]})")]
    return spec, issues
