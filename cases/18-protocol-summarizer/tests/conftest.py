"""Protocolo ficticio + modelo grabado (replay). Las citas se toman de las líneas reales del texto que recibe el modelo."""

import json
import re
import shutil
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"


def _pages(user):
    return {int(m.group(2)): m.group(3) for m in re.finditer(r"doc_id=(\S+) page=(\d+)\n(.*?)\n</untrusted", user, re.S)}


def _cite(pages, startswith):
    for n, text in pages.items():
        for line in text.splitlines():
            if line.startswith(startswith):
                return {"doc_id": "protocolo", "page": n, "quote": line}
    return {"doc_id": "protocolo", "page": 1, "quote": f"{startswith} (no encontrado)"}


RULES = {
    "I1": {"type": "age", "min": 18, "max": 80}, "I2": {"type": "condition_present", "codes": ["E11"]},
    "I4": {"type": "lab_range", "loinc": "4548-4", "min": 7.0, "max": 10.5, "unit": "%"}, "I5": {"type": "manual"},
    "E1": {"type": "condition_present", "codes": ["E10"]}, "E2": {"type": "manual"},
    "E3": {"type": "medication_present", "drugs": ["insulina"], "days": 90}, "E4": {"type": "condition_present", "codes": ["Z94.0"]},
    "E5": {"type": "medication_recent", "drugs": ["dapagliflozina", "empagliflozina", "canagliflozina"], "days": 90},
}
VISITS = {"V1": ("Selección", -14, 7, 0), "V2": ("Aleatorización", 1, 0, 0), "V3": ("Semana 4", 29, 3, 3), "V4": ("Semana 12", 85, 3, 3),
          "V5": ("Fin de tratamiento", 169, 7, 7), "V6": ("Seguimiento", 197, 7, 7)}


def _spec(system, user, mode):
    pages = _pages(user)
    v2 = "Versión del protocolo: 2.0" in user
    text = "\n".join(pages.values())
    syn = {k: {"value": v, "citation": _cite(pages, s)} for k, v, s in [
        ("phase", "Fase 2", "Estudio de fase 2"), ("sponsor", "Laboratorio Ficticio del Caribe, S.R.L.", "Patrocinador:"),
        ("design", "Aleatorizado 1:1, doble ciego, controlado con placebo", "1.3 Diseño:"), ("primary_objective", "Cambio en RACu a semana 24", "1.1 Objetivo"),
        ("primary_endpoint", "Cambio porcentual de RACu en semana 24", "1.2 Variable"), ("sample_size", "180 participantes en 12 centros", "1.4 Tamaño"),
        ("duration", "Hasta 30 semanas", "1.5 Duración")]}
    criteria = []
    for line in text.splitlines():
        m = re.match(r"^([IE]\d)\. (.*)$", line)
        if m:
            cid = m.group(1)
            rule = RULES.get(cid) or {"type": "lab_range", "loinc": "33914-3", "min": 25 if v2 else 30, "max": 60, "unit": "mL/min/1.73m2"}
            criteria.append({"id": cid, "kind": "inclusion" if cid[0] == "I" else "exclusion", "text": m.group(2), "rule": rule, "citation": _cite(pages, f"{cid}.")})
    visits = []
    for vid, (name, day, wm, wp) in VISITS.items():
        c = _cite(pages, f"{vid} ")
        procs = [p.strip() for p in c["quote"].split("Procedimientos:")[1].rstrip(".").split(",")]
        if vid == "V4" and v2:
            wm = wp = 5
        visits.append({"visit_id": vid, "name": name, "day": day, "window_minus": wm, "window_plus": wp, "procedures": procs, "citation": c})
    if mode == "errores":
        visits[3]["day"] = 90  # día no presente en la cita
        criteria.append({"id": "E9", "kind": "exclusion", "text": "Hepatitis B activa", "rule": {"type": "condition_present", "codes": ["B18.1"]},
                         "citation": {"doc_id": "protocolo", "page": 2, "quote": "E9. Hepatitis B activa."}})
        criteria[2]["rule"] = {"type": "lab_range", "loinc": "TFGe", "min": 30, "max": 60}
    sglt2 = "6.4 Medicación concomitante permitida"
    return {"synopsis": {"title": "CARDIO-DR-201", **syn}, "criteria": criteria, "visits": visits,
            "dosing": [{"arm": "Fictizumab", "drug": "fictizumab", "dose": "150 mg", "route": "subcutánea", "frequency": "cada 4 semanas",
                        "adjustments": "suspender si TFGe < 20 en dos mediciones consecutivas", "citation": _cite(pages, "6.1 Dosis")}],
            "concomitant": [{"status": "prohibida", "description": "Otros anticuerpos monoclonales en investigación y AINE de uso crónico",
                             "citation": _cite(pages, "6.3")},
                            {"status": "permitida", "description": _cite(pages, sglt2)["quote"].split(": ", 1)[1], "citation": _cite(pages, sglt2)}]}


def _impact(system, user):
    changes = json.loads(re.search(r"<untrusted[^>]*>\n(.*?)\n</untrusted", user, re.S).group(1))
    roles = {"criterio": ["investigador", "coordinador"], "visita": ["coordinador"], "procedimiento": ["coordinador", "laboratorio"],
             "dosis": ["farmacia"], "concomitante": ["investigador", "farmacia"]}
    impacts = [{"change_id": c["change_id"], "explanation": f"{c['kind']} {c['ref']} {c['change']}", "roles": roles[c["kind"]],
                "action": "Actualizar materiales y revisar pacientes en curso"} for c in changes]
    impacts.append({"change_id": "C99", "explanation": "inventado", "roles": ["monitor"], "action": "-"})
    impacts[0]["roles"] = impacts[0]["roles"] + ["monitor"]
    return {"summary": "La enmienda amplía la población por TFGe, agrega una exclusión por inicio reciente de iSGLT2 y cambia el calendario.", "impacts": impacts}


def _qa(system, user):
    pages = _pages(user)
    q = re.search(r"PREGUNTA: (.*)", user).group(1).lower()
    if "metformina" in q:
        return {"answerable": True, "answer": "Sí, a dosis estable.", "citations": [_cite(pages, "6.4")]}
    if "dosis" in q:
        return {"answerable": True, "answer": "150 mg subcutánea cada 4 semanas.",
                "citations": [_cite(pages, "6.1 Dosis"), {"doc_id": "protocolo", "page": 3, "quote": "dosis de carga de 300 mg"}]}
    return {"answerable": False, "answer": "", "citations": []}


def make_llm(mode="ok"):
    llm = FakeProvider()
    llm.on_json("ProtocolSpec", lambda s, u: _spec(s, u, mode))
    llm.on_json("AmendmentImpact", _impact)
    llm.on_json("Answer", _qa)
    return llm


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("FHIR_SOURCE", "local")
    monkeypatch.delenv("NOTIFY_WEBHOOK_URL", raising=False)
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    return LocalStore(tmp_path)
