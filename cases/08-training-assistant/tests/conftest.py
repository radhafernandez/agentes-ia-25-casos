"""Curso, preguntas y respuestas del tutor grabadas (modo replay) para los procedimientos de ejemplo."""

import re
import shutil
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"
COURSE = "reclamos-tarjetas"
PR, PS = "procedimiento-reclamos", "seguridad-informacion-agentes"
OBJ_REG = "El agente podrá registrar un reclamo con los datos obligatorios."
OBJ_PLAZOS = "El agente podrá informar los plazos y el escalamiento correctos."
OBJ_ID = "El agente podrá verificar la identidad del cliente sin pedir datos prohibidos."


def C(doc, page, quote):
    return {"doc_id": doc, "page": page, "quote": quote}


def Q(obj, stem, options, correct, quote, doc=PR, page=1, diff="media"):
    return {"id": "x", "objective": obj, "stem": stem, "options": options, "correct_index": correct,
            "explanation": "Lo establece el procedimiento.", "citation": C(doc, page, quote), "difficulty": diff}


OUTLINE = {"title": "Atención de reclamos de tarjetas", "audience": "Agentes del centro de contacto", "modules": [
    {"id": "M1", "title": "Registro, plazos y escalamiento", "objectives": [OBJ_REG, OBJ_PLAZOS], "doc_id": PR, "pages": [1, 2]},
    {"id": "M2", "title": "Seguridad al atender", "objectives": [OBJ_ID], "doc_id": PS, "pages": [1]},
]}

M1 = {"summary": [
    {"text": "El reclamo se registra en el CRM durante la llamada con los datos obligatorios.", "citations": [C(PR, 1, "Todo reclamo se registra en el sistema CRM en el momento de la llamada")]},
    {"text": "El acuse se envía dentro de las 24 horas.", "citations": [C(PR, 1, "dentro de las 24 horas siguientes al registro")]},
    {"text": "La respuesta definitiva se emite en máximo 30 días calendario.", "citations": [C(PR, 2, "plazo máximo de 30 días calendario")]},
    {"text": "La respuesta se emite en 15 días.", "citations": [C(PR, 2, "plazo máximo de 30 días calendario")]},
], "scenarios": ["Un cliente llama por un consumo que no reconoce en un comercio en línea."], "questions": [
    Q(OBJ_REG, "¿Cuál de estos datos es obligatorio al registrar un reclamo?", ["El PIN de la tarjeta", "Los últimos cuatro dígitos de la tarjeta", "La dirección del comercio", "El saldo disponible"], 1,
      "últimos cuatro dígitos de la tarjeta"),
    Q(OBJ_PLAZOS, "¿En qué plazo máximo debe emitirse la respuesta definitiva al cliente?", ["10 días hábiles", "15 días calendario", "30 días calendario", "60 días calendario"], 2,
      "plazo máximo de 30 días calendario", page=2),
    Q(OBJ_PLAZOS, "Un reclamo es por RD$75,000. ¿Qué debe hacer el agente?", ["Escalarlo al supervisor de turno el mismo día", "Prometer el reembolso", "Esperar 30 días", "Cerrar el caso"], 0,
      "se escalan al supervisor de turno el mismo día", page=2, diff="avanzada"),
    Q(OBJ_PLAZOS, "¿Qué opción describe el acuse de recibo?", ["Se envía en 24 horas", "Se envía en 48 horas", "No se envía", "Todas las anteriores"], 0,
      "dentro de las 24 horas siguientes al registro"),
    Q(OBJ_REG, "¿Qué se hace ante un consumo no reconocido?", ["Bloquear la tarjeta con autorización verbal", "Nada", "Pedir el CVV", "Cerrar la cuenta"], 0,
      "bloquea la tarjeta al instante", page=2),
]}

M2 = {"summary": [
    {"text": "Antes de informar, se validan tres datos del cliente.", "citations": [C(PS, 1, "valida al menos tres datos del cliente")]},
], "scenarios": ["Un supuesto cliente insiste en recibir el saldo sin dar su fecha de nacimiento."], "questions": [
    Q(OBJ_ID, "¿Cuál dato nunca debe solicitar el agente?", ["Número de documento", "Fecha de nacimiento", "Código de seguridad CVV", "Nombre completo"], 2,
      "ni el código de seguridad CVV de la tarjeta", doc=PS),
    Q(OBJ_ID, "¿Cuántos datos del cliente se validan como mínimo antes de dar información?", ["Uno", "Dos", "Tres", "Cinco"], 2,
      "valida al menos tres datos del cliente", doc=PS, diff="basica"),
]}

TUTOR = {
    "plazo": {"answer": "La respuesta definitiva debe darse en un máximo de 30 días calendario desde el registro.", "citations": [C(PR, 2, "plazo máximo de 30 días calendario")], "escalate": False},
    "vacaciones": {"answer": "Puedes tomar 20 días.", "citations": [C(PR, 1, "política de vacaciones del personal")], "escalate": False},
}


def make_llm() -> FakeProvider:
    llm = FakeProvider()
    llm.on_json("CourseOutline", lambda s, u: OUTLINE)
    llm.on_json("ModuleContent", lambda s, u: M1 if "Módulo M1" in u else M2)
    llm.on_json("TutorAnswer", lambda s, u: TUTOR["plazo"] if re.search(r"plazo", u.split("Fragmentos")[0]) else TUTOR["vacaciones"])
    return llm


@pytest.fixture
def store(tmp_path):
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    return LocalStore(tmp_path)
