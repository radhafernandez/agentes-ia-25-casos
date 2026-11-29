"""Datos FHIR sintéticos + modelo grabado (replay). make_llm("errores") devuelve borradores con errores clínicos para probar el verificador."""

import re
import shutil
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"


def S(text, *refs):
    return {"text": text, "refs": [r if "/" in r else _expand(r) for r in refs]}


def _expand(short):
    kinds = {"c": "Condition", "m": "MedicationStatement", "a": "AllergyIntolerance", "o": "Observation", "e": "Encounter", "s": "ServiceRequest",
             "n": "DocumentReference"}
    pid, item = short.split("-")
    return f"{kinds[item[0]]}/{pid}-{item}"


P1_PROBLEMS = [S("Hipertensión arterial esencial desde 2010.", "p001-c2"), S("Diabetes mellitus tipo 2 desde 2012.", "p001-c1"),
               S("Enfermedad renal crónica estadio 3a desde 2024.", "p001-c3")]
P1_MEDS = [S("Metformina 850 mg vía oral cada 12 horas con alimentos.", "p001-m1"), S("Losartán 50 mg vía oral una vez al día.", "p001-m2"),
           S("Atorvastatina 20 mg vía oral en la noche.", "p001-m3"),
           S("Insulina glargina 18 unidades subcutáneas en la noche; la nota refiere adherencia irregular por costo.", "p001-m4", "p001-n1")]
P1_ALLERGIES = [S("Penicilina: anafilaxia, criticidad alta.", "p001-a1"), S("Sulfonamidas: erupción cutánea, criticidad baja.", "p001-a2")]
P1_RESULTS = [S("Hemoglobina A1c 8.4 % el 2026-11-10, por encima de la referencia (<7).", "p001-o1"),
              S("Creatinina 1.4 mg/dL (alta) y TFGe 41 mL/min/1.73m2 (baja) el 2026-11-10.", "p001-o2", "p001-o3"),
              S("Potasio 5.3 mmol/L, alto (referencia 3.5-5.1).", "p001-o4"), S("Presión arterial sistólica 148 mm Hg (alta).", "p001-o6")]
P1_PENDING = [S("Fondo de ojo solicitado el 2026-08-14, sin resultado.", "p001-s1")]

DRAFTS = {
    ("p-001", "Resumen previo a consulta", "ok"): [("Problemas activos", P1_PROBLEMS), ("Medicación actual", P1_MEDS), ("Alergias", P1_ALLERGIES),
                                                   ("Resultados recientes", P1_RESULTS), ("Pendientes", P1_PENDING)],
    ("p-001", "Resumen previo a consulta", "errores"): [
        ("Problemas activos", P1_PROBLEMS),
        ("Medicación actual", [P1_MEDS[0], S("Losartán 100 mg vía oral una vez al día.", "p001-m2"), P1_MEDS[2], P1_MEDS[3]]),
        ("Alergias", [S("La paciente no tiene alergias.", "p001-a1")]),
        ("Resultados recientes", [S("Hemoglobina A1c 9.1 % el 2026-11-10.", "p001-o1"), P1_RESULTS[1], P1_RESULTS[3]]),
        ("Pendientes", [P1_PENDING[0], S("Considerar amoxicilina si presenta infección.", "p001-s1")])],
    ("p-001", "Carta de referencia", "ok"): [
        ("Motivo de referencia", [S("Evaluación por nefrología por deterioro de la función renal.")]),
        ("Antecedentes relevantes", P1_PROBLEMS), ("Medicación actual", P1_MEDS), ("Alergias", P1_ALLERGIES),
        ("Resultados relevantes", P1_RESULTS), ("Pregunta al especialista", [S("¿Ajustes de manejo renal y de metformina según TFGe?")])],
    ("p-002", "Resumen previo a consulta", "ok"): [
        ("Problemas activos", [S("Asma persistente moderada.", "p002-c1"), S("Rinitis alérgica.", "p002-c2")]),
        ("Medicación actual", [S("Budesonida/formoterol 160/4.5 mcg, 2 inhalaciones cada 12 horas.", "p002-m1"),
                               S("Salbutamol 100 mcg, 2 inhalaciones cada 4 a 6 horas si hay síntomas.", "p002-m2")]),
        ("Alergias", [S("Sin alergias conocidas (documentado).", "p002-a0")]),
        ("Resultados recientes", [S("VEF1 2.6 L (bajo, referencia >2.9) el 2026-10-28.", "p002-o1"), S("Relación VEF1/CVF 68 % (baja).", "p002-o2")]),
        ("Pendientes", [])],
    ("p-002", "Explicación de resultados para el paciente", "ok"): [
        ("Sus resultados", [S("Su prueba de respiración salió más baja de lo esperado. El aire que sopló en un segundo fue 2.6 litros.", "p002-o1"),
                            S("La relación entre dos medidas de su respiración fue 68 %. Lo esperado es más de 70 %.", "p002-o2")]),
        ("Qué significan", [S("Esta prueba mide cuánto aire puede sacar de sus pulmones. Su médico la revisará con usted.", "p002-o1")]),
        ("Próximos pasos", [S("Hable con su médico en su próxima cita sobre estos resultados.")])],
    ("p-003", "Resumen previo a consulta", "ok"): [
        ("Problemas activos", [S("Infección de vías urinarias desde 2026-11-20.", "p003-c1")]),
        ("Medicación actual", [S("Amoxicilina 500 mg vía oral cada 8 horas por 7 días.", "p003-m1"), S("Ibuprofeno 400 mg: dosis no registrada.", "p003-m2")]),
        ("Alergias", [S("Alergias no documentadas: confirmar con la paciente; una nota menciona alergia a penicilina en la infancia.", "p003-n1")]),
        ("Resultados recientes", [S("Leucocitos en orina (tira) con puntuación 2 el 2026-11-20.", "p003-o1")]),
        ("Pendientes", [])],
    ("p-003", "Resumen previo a consulta", "errores"): [
        ("Problemas activos", [S("Infección de vías urinarias.", "p003-c1")]),
        ("Medicación actual", [S("Amoxicilina 500 mg vía oral cada 8 horas por 7 días.", "p003-m1"), S("Ibuprofeno 400 mg cada 8 horas.", "p003-m2")]),
        ("Alergias", [S("Sin alergias.", "p003-n1")]), ("Resultados recientes", []), ("Pendientes", [])],
}
AGES = {"67": "p-001", "54": "p-002", "38": "p-003"}

LABS = {"lab_name": "Laboratorio Clínico Central", "collected_date": "2026-11-25", "results": [
    {"test": "Glucosa en ayunas", "value": 98, "unit": "mg/dL", "ref_low": 70, "ref_high": 99, "flag": "",
     "citation": {"doc_id": "lab-p002-2026-11", "page": 1, "quote": "Glucosa en ayunas 98 mg/dL 70 - 99"}},
    {"test": "IgE total", "value": 310, "unit": "UI/mL", "ref_low": 0, "ref_high": 100, "flag": "H",
     "citation": {"doc_id": "lab-p002-2026-11", "page": 1, "quote": "IgE total 310 UI/mL 0 - 100 H"}},
    {"test": "Hemoglobina", "value": 14.1, "unit": "g/dL", "ref_low": 13.5, "ref_high": 17.5, "flag": "",
     "citation": {"doc_id": "lab-p002-2026-11", "page": 1, "quote": "Hemoglobina 15.1 g/dL 13.5 - 17.5"}},
    {"test": "Ferritina", "value": 80, "unit": "ng/mL", "flag": "", "citation": {"doc_id": "lab-p002-2026-11", "page": 1, "quote": "Ferritina 80 ng/mL"}},
]}


def make_llm(mode: str = "ok") -> FakeProvider:
    llm = FakeProvider()

    def draft(system, user):
        title = re.search(r"borrador de: (.+?)\.", system).group(1)
        pid = AGES[re.search(r"edad (\d+) años", user).group(1)]
        secs = DRAFTS.get((pid, title, mode)) or DRAFTS[(pid, title, "ok")]
        return {"sections": [{"title": t, "statements": st} for t, st in secs]}

    llm.on_json("ReportDraft", draft)
    llm.on_json("LabExtraction", lambda s, u: LABS)
    return llm


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_TODAY", "2026-11-30")
    monkeypatch.setenv("FHIR_SOURCE", "local")
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    return LocalStore(tmp_path)
