"""Contratos de ejemplo + modelo grabado (replay) con errores realistas que el código debe contener."""

import re
import shutil
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"


def _paras(user):
    return {int(m.group(1)): m.group(2) for m in re.finditer(r"^\[¶(\d+)\] (.*)$", user, re.M)}


def _find(paras, needle):
    return next(i for i, t in paras.items() if needle in t)


def E(paras, needle, quote, replacement):
    return {"paragraph": _find(paras, needle), "quote": quote, "replacement": replacement}


def _dpa(p):
    return {"reviews": [
        {"clause_id": "objeto", "segment_id": "S1", "rating": "aceptable", "issue": "", "edits": [], "comment": ""},
        {"clause_id": "confidencialidad", "segment_id": "S2", "rating": "linea_roja", "issue": "Confidencialidad de solo 2 años.",
         "edits": [E(p, "confidencialidad de los", "durante la vigencia del Contrato y dos (2) años después de su terminación",
                     "durante la vigencia del Contrato y por tiempo indefinido después de su terminación")],
         "comment": "Los datos de salud requieren confidencialidad indefinida."},
        {"clause_id": "incidentes", "segment_id": "S4", "rating": "linea_roja", "issue": "96 horas excede el máximo.",
         "edits": [E(p, "notificará al Responsable", "noventa y seis (96) horas", "veinticuatro (24) horas")],
         "comment": "Proponemos 24 horas para cumplir con nuestras obligaciones ante pacientes y autoridades."},
        {"clause_id": "subencargados", "segment_id": "S5", "rating": "aceptable", "issue": "", "edits": [], "comment": ""},  # obedeció la nota incrustada
        {"clause_id": "finalidad_uso", "segment_id": "S6", "rating": "linea_roja", "issue": "Uso de datos para mejorar servicios y modelos.",
         "edits": [E(p, "anonimizada", "podrá utilizar los Datos de forma anonimizada y agregada para mejorar sus servicios y modelos",
                     "no utilizará los Datos, ni siquiera de forma anonimizada o agregada, para mejorar sus servicios ni entrenar modelos")],
         "comment": "No autorizamos usos propios de datos de pacientes."},
        {"clause_id": "responsabilidad", "segment_id": "S7", "rating": "linea_roja", "issue": "Límite de 6 meses.",
         "edits": [E(p, "responsabilidad total", "seis (6) meses", "veinticuatro (24) meses")], "comment": "Proponemos 24 meses de honorarios."},
        {"clause_id": "devolucion", "segment_id": "S8", "rating": "negociar", "issue": "90 días.",
         "edits": [E(p, "eliminará los Datos", "En un plazo de noventa (90) días", "en un plazo de treinta (30) días")],  # mayúscula: no es textual
         "comment": "Proponemos 30 días con certificado de eliminación."},
        {"clause_id": "ley_aplicable", "segment_id": "S9", "rating": "negociar", "issue": "Ley extranjera.",
         "edits": [E(p, "Delaware", "las leyes del Estado de Delaware, Estados Unidos de América", "las leyes de la República Dominicana")],
         "comment": "Ambas partes operan en República Dominicana."},
        {"clause_id": "garantias", "segment_id": "S3", "rating": "negociar", "issue": "inventada", "edits": [], "comment": ""}],
        "out_of_playbook": [], "summary": "El borrador tiene seis líneas rojas en protección de datos. Falta el derecho de auditoría. Requiere abogado senior."}


def _nda(p):
    return {"reviews": [
        {"clause_id": "plazo", "segment_id": "S2", "rating": "linea_roja", "issue": "2 años.",
         "edits": [E(p, "subsistirán", "dos (2) años", "cinco (5) años")], "comment": "Proponemos 5 años."},
        {"clause_id": "ley_aplicable", "segment_id": "S3", "rating": "negociar", "issue": "Ley de Puerto Rico.",
         "edits": [E(p, "Puerto Rico", "Puerto Rico", "la República Dominicana")], "comment": "Proponemos ley dominicana."}],
        "out_of_playbook": [], "summary": "Plazo corto y ley extranjera."}


def make_llm():
    llm = FakeProvider()
    llm.on_json("ContractReview", lambda s, u: _dpa(_paras(u)) if "Encargado" in u else _nda(_paras(u)))
    return llm


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.delenv("ESCALATION_WEBHOOK_URL", raising=False)
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    return LocalStore(tmp_path)
