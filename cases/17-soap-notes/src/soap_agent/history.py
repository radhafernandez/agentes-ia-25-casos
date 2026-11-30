"""Antecedentes del paciente desde FHIR para contexto y verificación (alergias, medicación activa, problemas)."""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

from .fhir import FhirClient

NKA = {"716186003", "409137002", "428607008"}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return " ".join(s.replace("/", " ").split())


def _txt(cc):
    return (cc or {}).get("text") or next((c.get("display", "") for c in (cc or {}).get("coding", [])), "")


def _code(cc):
    return next((c.get("code", "") for c in (cc or {}).get("coding", [])), "")


@dataclass
class History:
    age: int | None
    sex: str
    allergies: dict[str, str] = field(default_factory=dict)  # ref -> sustancia
    nka: bool = False
    meds: dict[str, str] = field(default_factory=dict)  # ref -> medicamento y dosis
    problems: dict[str, str] = field(default_factory=dict)  # ref -> problema
    labs: dict[str, str] = field(default_factory=dict)  # ref -> resultado
    header: dict = field(default_factory=dict)

    def refs(self) -> dict[str, str]:
        return {**self.allergies, **self.meds, **self.problems, **self.labs}

    def render(self) -> str:
        out = [f"Edad: {self.age} años; sexo: {self.sex or 'no registrado'}"]
        for title, d in (("Alergias", self.allergies), ("Medicación activa", self.meds), ("Problemas activos", self.problems), ("Resultados", self.labs)):
            out.append(f"{title}:")
            out += [f"[{r}] {t}" for r, t in d.items()] or (["Sin alergias conocidas (documentado)"] if title == "Alergias" and self.nka else ["(sin registros)"])
        return "\n".join(out)


def load(client: FhirClient, patient_id: str, on_date: str) -> History:
    from datetime import date

    p = client.read("Patient", patient_id)
    today = date.fromisoformat(on_date[:10])
    b = p.get("birthDate")
    age = None
    if b:
        bd = date.fromisoformat(b)
        age = today.year - bd.year - ((today.month, today.day) < (bd.month, bd.day))
    name = (p.get("name") or [{}])[0]
    h = History(age=age, sex=p.get("gender", ""), header={"nombre": " ".join(name.get("given", []) + [name.get("family", "")]).strip(),
                                                         "historia_clinica": next((i["value"] for i in p.get("identifier", [])), ""),
                                                         "fecha_nacimiento": b or ""})
    q = {"patient": patient_id}
    for a in client.search("AllergyIntolerance", q):
        if _code(a.get("clinicalStatus")) not in ("active", ""):
            continue
        if _code(a.get("code")) in NKA:
            h.nka = True
        else:
            h.allergies[f"AllergyIntolerance/{a['id']}"] = _txt(a.get("code"))
    for m in client.search("MedicationStatement", q):
        if m.get("status") in ("active", "intended", "on-hold"):
            dose = " ".join(d.get("text", "") for d in m.get("dosage", []))
            h.meds[f"MedicationStatement/{m['id']}"] = f"{_txt(m.get('medicationCodeableConcept'))}: {dose}".strip(": ")
    for c in client.search("Condition", q):
        if _code(c.get("clinicalStatus")) in ("active", "recurrence", "relapse"):
            h.problems[f"Condition/{c['id']}"] = _txt(c.get("code"))
    for o in client.search("Observation", q):
        vq = o.get("valueQuantity") or {}
        h.labs[f"Observation/{o['id']}"] = f"{_txt(o.get('code'))}: {vq.get('value', '')} {vq.get('unit', '')} ({o.get('effectiveDateTime', '')[:10]})"
    return h
