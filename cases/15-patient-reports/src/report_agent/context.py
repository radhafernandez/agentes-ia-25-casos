"""Contexto clínico de un paciente a partir de FHIR, listo para el redactor y el verificador.

- Evidencia numerada por recurso (ref = Tipo/id) con texto canónico generado por código desde los datos estructurados.
- El modelo no recibe nombre, identificadores, teléfono ni dirección: solo edad y sexo. El encabezado del reporte
  con los datos de identificación lo agrega el código al renderizar.
- Alertas de calidad de datos (alergias no documentadas, medicamentos sin dosis): se informan, no se infieren.
"""

from __future__ import annotations

import base64
import unicodedata
from dataclasses import dataclass, field
from datetime import date, timedelta

from .fhir import FhirClient

NKA_CODES = {"716186003", "409137002", "428607008"}  # sin alergias conocidas (SNOMED CT)
INTERP_TEXT = {"H": "alto", "HH": "críticamente alto", "L": "bajo", "LL": "críticamente bajo", "A": "anormal", "N": "normal"}


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return " ".join(s.replace("/", " ").replace("-", " ").split())


def _txt(cc: dict | None) -> str:
    if not cc:
        return ""
    return cc.get("text") or next((c.get("display", "") for c in cc.get("coding", [])), "")


def _code(cc: dict | None) -> str:
    return next((c.get("code", "") for c in (cc or {}).get("coding", [])), "")


def _num(v) -> str:
    return f"{v:g}" if isinstance(v, (int, float)) else str(v)


@dataclass
class Evidence:
    ref: str
    kind: str  # problema | medicacion | alergia | resultado | consulta | pendiente | nota
    text: str
    date: str = ""


@dataclass
class Med:
    ref: str
    name: str  # nombre genérico normalizado (primera palabra del medicamento)
    display: str
    dose: str


@dataclass
class Allergy:
    ref: str
    substance: str
    criticality: str
    reaction: str


@dataclass
class Lab:
    ref: str
    name: str
    value: float | str
    unit: str
    date: str
    abnormal: str  # "" si normal o desconocido


@dataclass
class PatientContext:
    patient_id: str
    header: dict  # identificación: solo para el render, nunca al modelo
    age: int | None
    sex: str
    evidence: list[Evidence] = field(default_factory=list)
    meds: list[Med] = field(default_factory=list)
    allergies: list[Allergy] = field(default_factory=list)
    nka: bool = False
    labs: list[Lab] = field(default_factory=list)
    notes: list[Evidence] = field(default_factory=list)
    data_alerts: list[str] = field(default_factory=list)

    def by_ref(self) -> dict[str, Evidence]:
        return {e.ref: e for e in self.evidence + self.notes}

    def render(self) -> str:
        sexo = {"female": "femenino", "male": "masculino"}.get(self.sex, "no registrado")
        lines = [f"PACIENTE: edad {self.age if self.age is not None else 'no registrada'} años, sexo {sexo}"]
        groups = [("PROBLEMAS ACTIVOS", "problema"), ("MEDICACIÓN ACTIVA", "medicacion"), ("ALERGIAS", "alergia"),
                  ("RESULTADOS", "resultado"), ("CONSULTAS", "consulta"), ("PENDIENTES", "pendiente")]
        for title, kind in groups:
            items = [e for e in self.evidence if e.kind == kind]
            lines.append(f"\n{title}:")
            lines += [f"[{e.ref}] {e.text}" for e in items] or ["(sin registros)"]
        if self.data_alerts:
            lines.append("\nALERTAS DE CALIDAD DE DATOS (no inferir lo que falta):")
            lines += [f"- {a}" for a in self.data_alerts]
        return "\n".join(lines)


def _age(birth: str | None, today: date) -> int | None:
    if not birth:
        return None
    b = date.fromisoformat(birth[:10])
    return today.year - b.year - ((today.month, today.day) < (b.month, b.day))


def _abnormal(o: dict, value) -> str:
    code = _code((o.get("interpretation") or [{}])[0]) if o.get("interpretation") else ""
    if code and code != "N":
        return INTERP_TEXT.get(code, code)
    rr = (o.get("referenceRange") or [{}])[0]
    if isinstance(value, (int, float)):
        if "low" in rr and value < rr["low"]["value"]:
            return "bajo"
        if "high" in rr and value > rr["high"]["value"]:
            return "alto"
    return ""


def build(client: FhirClient, patient_id: str, today: date, window_days: int = 365) -> PatientContext:
    p = client.read("Patient", patient_id)
    name = (p.get("name") or [{}])[0]
    header = {"nombre": " ".join(name.get("given", []) + [name.get("family", "")]).strip(), "fecha_nacimiento": p.get("birthDate", ""),
              "historia_clinica": next((i["value"] for i in p.get("identifier", [])), ""), "sexo": p.get("gender", "")}
    ctx = PatientContext(patient_id, header, _age(p.get("birthDate"), today), p.get("gender", ""))
    since = (today - timedelta(days=window_days)).isoformat()
    q = {"patient": patient_id}

    for c in client.search("Condition", q):
        if _code(c.get("clinicalStatus")) in ("active", "recurrence", "relapse"):
            ctx.evidence.append(Evidence(f"Condition/{c['id']}", "problema", f"{_txt(c['code'])} ({_code(c['code'])}), desde {c.get('onsetDateTime', '')[:10]}"))

    for m in client.search("MedicationStatement", q):
        if m.get("status") not in ("active", "intended", "on-hold"):
            continue
        display = _txt(m.get("medicationCodeableConcept"))
        dose = " ".join(d.get("text", "") for d in m.get("dosage", [])).strip()
        ref = f"MedicationStatement/{m['id']}"
        ctx.meds.append(Med(ref, norm(display).split(" ")[0], display, dose))
        ctx.evidence.append(Evidence(ref, "medicacion", f"{display}: {dose or 'DOSIS NO REGISTRADA'}"))
        if not dose:
            ctx.data_alerts.append(f"{display} sin dosis registrada")

    for a in client.search("AllergyIntolerance", q):
        if _code(a.get("clinicalStatus")) not in ("active", ""):
            continue
        ref = f"AllergyIntolerance/{a['id']}"
        if _code(a.get("code")) in NKA_CODES:
            ctx.nka = True
            ctx.evidence.append(Evidence(ref, "alergia", "Sin alergias conocidas (documentado)"))
            continue
        reaction = ", ".join(_txt(mf) for r in a.get("reaction", []) for mf in r.get("manifestation", []))
        crit = {"high": "alta", "low": "baja", "unable-to-assess": "no evaluable"}.get(a.get("criticality") or "", "no registrada")
        ctx.allergies.append(Allergy(ref, _txt(a["code"]), crit, reaction))
        ctx.evidence.append(Evidence(ref, "alergia", f"{_txt(a['code'])}: reacción {reaction or 'no registrada'}, criticidad {crit}"))
    if not ctx.allergies and not ctx.nka:
        ctx.data_alerts.append("alergias no documentadas: confirmar con el paciente antes de prescribir")

    for o in client.search("Observation", {**q, "date": f"ge{since}"}):
        vq = o.get("valueQuantity")
        value = vq.get("value") if vq else (o.get("valueString") or _txt(o.get("valueCodeableConcept")))
        unit = vq.get("unit", "") if vq else ""
        rr = (o.get("referenceRange") or [{}])[0]
        lo, hi = rr.get("low", {}).get("value"), rr.get("high", {}).get("value")
        if lo is not None and hi is not None:
            rng = f", referencia {_num(lo)}-{_num(hi)}"
        elif lo is not None:
            rng = f", referencia >{_num(lo)}"
        elif hi is not None:
            rng = f", referencia <{_num(hi)}"
        else:
            rng = ""
        ab = _abnormal(o, value)
        d = o.get("effectiveDateTime", "")[:10]
        ref = f"Observation/{o['id']}"
        ctx.labs.append(Lab(ref, _txt(o["code"]), value, unit, d, ab))
        ctx.evidence.append(Evidence(ref, "resultado", f"{_txt(o['code'])}: {_num(value)} {unit} ({d}{rng}){' ' + ab.upper() if ab else ''}", d))

    for e in client.search("Encounter", {**q, "date": f"ge{since}"}):
        d = (e.get("period") or {}).get("start", "")[:10]
        reason = "; ".join(r.get("text", "") for r in e.get("reasonCode", []))
        ctx.evidence.append(Evidence(f"Encounter/{e['id']}", "consulta", f"Consulta {d}: {reason}", d))

    for s in client.search("ServiceRequest", q):
        if s.get("status") == "active":
            ctx.evidence.append(Evidence(f"ServiceRequest/{s['id']}", "pendiente",
                                         f"{_txt(s.get('code'))} (solicitado {s.get('authoredOn', '')[:10]}, sin resultado)"))

    for d in client.search("DocumentReference", q):
        for c in d.get("content", []):
            data = c.get("attachment", {}).get("data")
            if data and c["attachment"].get("contentType", "").startswith("text/"):
                ctx.notes.append(Evidence(f"DocumentReference/{d['id']}", "nota", base64.b64decode(data).decode("utf-8", "replace"), d.get("date", "")[:10]))
    if not ctx.allergies and any("alergi" in norm(n.text) for n in ctx.notes):
        ctx.data_alerts.append("una nota clínica menciona una alergia que no está registrada en forma estructurada: revisar y documentar")
    return ctx
