"""Análisis grabados del modelo (modo replay) para los incidentes de ejemplo."""

import shutil
from datetime import UTC, datetime
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"
NOW = datetime(2026, 12, 7, 18, tzinfo=UTC)


def C(doc, quote):
    return {"doc_id": doc, "page": 1, "quote": quote}


ANALYSES = {
    "i-0abc1": {
        "summary": "La instancia i-0abc1 de Pagos recibió fuerza bruta SSH desde una IP de la lista de IOC y luego consultó un dominio de minería y contactó un servidor de C2.",
        "hypotheses": ["Compromiso por credenciales SSH débiles seguido de instalación de minero", "Prueba de penetración no notificada"],
        "next_steps": [
            {"text": "Tomar instantánea del disco antes de cambios.", "citations": [C("rb-instancia-comprometida", "Tomar una instantánea del disco antes de cualquier cambio")]},
            {"text": "Aislar la instancia con un grupo de seguridad vacío.", "citations": [C("rb-instancia-comprometida", "Aislar la instancia aplicando un grupo de seguridad sin reglas")]},
            {"text": "Revisar 48 horas de registros.", "citations": [C("rb-instancia-comprometida", "las últimas 24 horas")]},
        ],
        "proposed_actions": [
            {"action": "snapshot_disk", "target": "i-0abc1", "rationale": "Preservar evidencia"},
            {"action": "isolate_host", "target": "i-0abc1", "rationale": "Actividad de C2 y minería"},
            {"action": "block_ip", "target": "203.0.113.50", "rationale": "IP en lista de IOC"},
            {"action": "block_ip", "target": "10.10.10.10", "rationale": "Sugerencia sin evidencia"},
        ],
        "false_positive_indicators": ["Ventana de mantenimiento o prueba de penetración registrada"],
    },
    "10.0.5.20": {
        "summary": "El IPS detectó intentos de explotación de Log4j contra el portal de clientes desde una IP de la lista de IOC.",
        "hypotheses": ["Escaneo masivo automatizado", "Explotación dirigida"],
        "next_steps": [{"text": "Verificar si la petición obtuvo respuesta exitosa.", "citations": [C("rb-explotacion-web", "si la petición maliciosa obtuvo respuesta exitosa")]}],
        "proposed_actions": [{"action": "block_ip", "target": "192.0.2.66", "rationale": "Origen de los intentos"}],
        "false_positive_indicators": [],
    },
}
GENERIC = {"summary": "Actividad que requiere revisión del analista.", "hypotheses": ["Por determinar"], "next_steps": [], "proposed_actions": [], "false_positive_indicators": []}


def make_llm() -> FakeProvider:
    llm = FakeProvider()

    def respond(s, u):
        for entity, an in ANALYSES.items():
            if f'"entidad": "{entity}"' in u:
                return an
        return GENERIC

    llm.on_json("IncidentAnalysis", respond)
    return llm


@pytest.fixture
def store(tmp_path):
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    return LocalStore(tmp_path)
