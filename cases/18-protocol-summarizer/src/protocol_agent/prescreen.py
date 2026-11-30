"""Precalificación determinista contra FHIR. Lista candidatos para revisión del investigador; nunca enrola ni declara elegibilidad.

Cada regla describe la condición que el criterio expresa (para una exclusión, la condición que excluye):
  verdadero  la condición se cumple con los datos
  falso      los datos muestran que no se cumple
  None       datos insuficientes o criterio manual: lo verifica el coordinador
Requiere prescreen_approved en study.yaml (aprobación del comité de ética) y una lista explícita de pacientes del sitio:
no se hacen búsquedas abiertas en la HCE.
"""

from __future__ import annotations

from datetime import date, timedelta

from .fhir import FhirClient
from .schemas import Criterion


def _codes(r: dict) -> list[str]:
    return [c.get("code", "") for c in (r.get("code") or {}).get("coding", [])]


def _age(birth: str | None, today: date) -> int | None:
    if not birth:
        return None
    b = date.fromisoformat(birth[:10])
    return today.year - b.year - ((today.month, today.day) < (b.month, b.day))


def evaluate_rule(c: Criterion, data: dict, today: date, lookback: int) -> tuple[bool | None, str]:
    r = c.rule
    if r.type == "manual":
        return None, "verificación manual"
    if r.type == "age":
        a = _age(data["patient"].get("birthDate"), today)
        if a is None:
            return None, "sin fecha de nacimiento"
        return (r.min is None or a >= r.min) and (r.max is None or a <= r.max), f"edad {a}"
    if r.type == "sex":
        g = data["patient"].get("gender")
        return (None, "sexo no registrado") if not g else (g == r.sex, f"sexo {g}")
    if r.type in ("condition_present", "condition_absent"):
        codes = [code for cond in data["conditions"] for code in _codes(cond)]
        hit = [code for code in codes if any(code.startswith(p) for p in r.codes)]
        present = bool(hit)
        return (present if r.type == "condition_present" else not present), (f"códigos {hit}" if hit else f"sin {r.codes}")
    if r.type == "lab_range":
        since = (today - timedelta(days=r.days or lookback)).isoformat()
        obs = sorted([o for o in data["observations"] if r.loinc in _codes(o) and o.get("effectiveDateTime", "")[:10] >= since],
                     key=lambda o: o["effectiveDateTime"])
        if not obs:
            return None, f"sin resultado {r.loinc} en {r.days or lookback} días"
        v = obs[-1]["valueQuantity"]["value"]
        return (r.min is None or v >= r.min) and (r.max is None or v <= r.max), f"{v} {obs[-1]['valueQuantity'].get('unit', '')} ({obs[-1]['effectiveDateTime'][:10]})"
    if r.type in ("medication_present", "medication_recent"):
        since = (today - timedelta(days=r.days)).isoformat() if r.days else ""
        hits = []
        for m in data["medications"]:
            name = ((m.get("medicationCodeableConcept") or {}).get("text") or "").lower()
            start = (m.get("effectivePeriod") or {}).get("start", "")[:10]
            # medication_present: activo hoy (cubre "en los N días previos"); medication_recent: iniciado dentro de la ventana
            if any(d in name for d in r.drugs) and (r.type == "medication_present" or start >= since):
                hits.append(f"{name} desde {start}")
        return bool(hits), ("; ".join(hits) if hits else "sin coincidencias")
    return None, "regla no soportada"


def prescreen(client: FhirClient, patient_ids: list[str], criteria: list[Criterion], today: date, lookback: int) -> list[dict]:
    rows = []
    for pid in patient_ids:
        q = {"patient": pid}
        data = {"patient": client.read("Patient", pid), "conditions": client.search("Condition", q),
                "observations": client.search("Observation", q), "medications": [m for m in client.search("MedicationStatement", q) if m.get("status") == "active"]}
        detail, fails, unknown = [], [], []
        for c in criteria:
            val, why = evaluate_rule(c, data, today, lookback)
            ok = None if val is None else (val if c.kind == "inclusion" else not val)
            detail.append({"criterion_id": c.id, "result": {True: "cumple", False: "no cumple", None: "verificar"}[ok], "evidence": why})
            if ok is False:
                fails.append(f"{c.id}: {why}")
            elif ok is None:
                unknown.append(c.id)
        rows.append({"patient_id": pid, "status": "no_candidato" if fails else "posible_candidato", "reasons": fails, "to_verify": unknown, "detail": detail})
    return rows
