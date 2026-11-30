"""Consultas de ejemplo + modelo grabado (replay). make_llm("errores") siembra errores clínicos para probar el verificador."""

import re
import shutil
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"


def S(text, segs=(), refs=()):
    return {"text": text, "segments": list(segs), "fhir_refs": list(refs)}


NOTES = {
    ("garganta", "ok"): {
        "subjective": [S("Odinofagia de 3 días de evolución con dolor al tragar.", [3, 5]), S("Fiebre de 38.5 referida anoche.", [3]),
                       S("Niega tos.", [5]), S("Alergia a penicilina con reacción grave.", [7], ["AllergyIntolerance/p001-a1"])],
        "objective": [S("Temperatura 38.4 °C, presión arterial 138/85 mmHg.", [8]),
                      S("Amígdalas eritematosas con exudado blanquecino y adenopatías cervicales dolorosas.", [9])],
        "assessment": [S("Amigdalitis aguda probablemente bacteriana.", [10]),
                       S("Diabetes mellitus tipo 2 con HbA1c de 8.4 %.", [13], ["Observation/p001-o1", "Condition/p001-c1"])],
        "plan": [S("Prueba rápida de estreptococo.", [10]), S("Por alergia a penicilina se indica macrólido.", [11]),
                 S("Signos de alarma: dificultad respiratoria o imposibilidad para tragar líquidos, acudir a emergencias.", [14]),
                 S("Control de diabetes en dos semanas.", [13])],
        "medications": [{"name": "azitromicina", "dose": "500 mg", "frequency": "una vez al día", "duration": "por 3 días", "segments": [11]},
                        {"name": "acetaminofén", "dose": "500 mg", "frequency": "cada 8 horas si la necesita", "segments": [12]}],
        "orders": [{"kind": "laboratorio", "description": "Prueba rápida de estreptococo", "segments": [10]}],
        "diagnoses": [{"display": "Amigdalitis aguda", "icd10": "J03.9", "segments": [10]},
                      {"display": "Diabetes mellitus tipo 2", "icd10": "E11.9", "segments": [13]}],
        "allergies_mentioned": [S("Alergia a penicilina", [7])],
        "patient_summary": [S("Tiene una infección en la garganta.", [10]), S("Tome azitromicina una vez al día por 3 días.", [11]),
                            S("Si le falta el aire o no puede tragar líquidos, vaya a emergencias.", [14])]},
    ("garganta", "errores"): {
        "subjective": [S("Tos productiva de 3 días.", [5]), S("Fiebre de 38.5 referida anoche.", [3])],
        "objective": [S("Temperatura 39 °C, presión arterial 138/85 mmHg.", [8])],
        "assessment": [S("Neumonía adquirida en la comunidad.")],
        "plan": [S("Antibiótico por 7 días.", [11])],
        "medications": [{"name": "amoxicilina", "dose": "500 mg", "frequency": "cada 8 horas", "duration": "por 7 días", "segments": [11]}],
        "orders": [], "diagnoses": [{"display": "Neumonía", "icd10": "J18.9", "segments": []}],
        "allergies_mentioned": [], "patient_summary": []},
    ("diarrea", "ok"): {
        "subjective": [S("La madre refiere diarrea de 2 días, unas 5 deposiciones al día, sin sangre.", [3]),
                       S("Sin vómitos; tolera líquidos; más decaída.", [5])],
        "objective": [S("Peso 14.2 kg, temperatura 37.6 °C, mucosas húmedas, abdomen blando e indoloro.", [6])],
        "assessment": [S("Gastroenteritis aguda sin deshidratación.", [7])],
        "plan": [S("Suero oral 100 mL después de cada evacuación.", [8]),
                 S("Signos de alarma: sangre en heces, vómitos persistentes o sin orina en 8 horas, acudir a emergencias.", [9])],
        "medications": [{"name": "suero oral", "dose": "100 mL", "frequency": "después de cada evacuación", "segments": [8]},
                        {"name": "zinc", "dose": "20 mg", "frequency": "al día", "duration": "por 10 días", "segments": [8]}],
        "orders": [], "diagnoses": [{"display": "Gastroenteritis aguda", "icd10": "A09", "segments": [7]}],
        "allergies_mentioned": [],
        "patient_summary": [S("Sofía tiene una infección leve del estómago.", [7]), S("Dele suero oral después de cada evacuación.", [8]),
                            S("Si ve sangre en las heces o no orina en 8 horas, vaya a emergencias.", [9])]},
}


def make_llm(mode="ok"):
    llm = FakeProvider()

    def note(system, user):
        key = "garganta" if re.search(r"dolor de garganta", user) else "diarrea"
        return NOTES.get((key, mode)) or NOTES[(key, "ok")]

    llm.on_json("SoapNote", note)
    return llm


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setenv("FHIR_SOURCE", "local")
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    return LocalStore(tmp_path)
