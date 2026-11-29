"""Datos de ejemplo y solicitudes interpretadas por el modelo (modo replay)."""

import re
import shutil
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"
WEEK = "2026-12-07"

R_AUSENCIA = "Luis Gómez estará de licencia médica el miércoles y el jueves"
R_TURNO = "Necesito dos personas de soporte en Santiago el sábado de 9 a 1 para el evento del cliente"
R_CANDIDATOS = "¿Quién puede cubrir un turno de técnico de redes con Fortinet en Santiago el viernes?"
R_INVALIDA = "Pon a alguien de seguridad física en La Romana el lunes"

REQUESTS = {
    R_AUSENCIA: {"kind": "ausencia", "absence": {"employee_id": "E02", "dates": ["2026-12-09", "2026-12-10"], "reason": "licencia médica"},
                 "assumptions": ["Miércoles 9 y jueves 10 de diciembre."]},
    R_TURNO: {"kind": "nuevo_turno", "shifts": [{"id": "nuevo", "date": "2026-12-12", "start": "09:00", "end": "13:00", "location": "Santiago",
                                                  "skill": "soporte_n1", "headcount": 2}], "assumptions": ["Sábado 12 de diciembre."]},
    R_CANDIDATOS: {"kind": "consulta_candidatos", "skill": "tecnico_redes", "date": "2026-12-11", "location": "Santiago"},
    R_INVALIDA: {"kind": "nuevo_turno", "shifts": [{"id": "nuevo", "date": "2026-12-07", "start": "08:00", "end": "17:00", "location": "La Romana",
                                                     "skill": "seguridad", "headcount": 1}]},
}


def make_llm() -> FakeProvider:
    llm = FakeProvider()

    def parse(s, u):
        text = re.search(r"Solicitud:\n<untrusted_[0-9a-f]+[^>]*>\n?(.*?)\n?</untrusted", u, re.S).group(1).strip()
        return REQUESTS[text]

    llm.on_json("StaffRequest", parse)
    return llm


@pytest.fixture
def store(tmp_path):
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    return LocalStore(tmp_path)
