"""Respuestas grabadas del modelo para el data room demo-logistica (modo replay)."""

import re
import shutil
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"
DEAL = "demo-logistica"

SUP, FLOTA, ALM, LIT = "contrato-cliente-supermercados", "contrato-proveedor-flota", "arrendamiento-almacen", "litigio-laboral-perez"


def F(value, doc, page, quote):
    return {"value": value, "citation": {"doc_id": doc, "page": page, "quote": quote}}


CLASSIFICATIONS = {
    SUP: {"doc_type": "contrato_cliente", "counterparty": "Supermercados del Caribe, S.A.", "confidence": 0.97},
    FLOTA: {"doc_type": "contrato_proveedor", "counterparty": "Flota Andina Leasing, S.A.", "confidence": 0.95},
    ALM: {"doc_type": "arrendamiento", "counterparty": "Inmobiliaria Haina Norte, S.R.L.", "confidence": 0.96},
    LIT: {"doc_type": "litigio", "counterparty": "J. Pérez", "confidence": 0.93},
}

CONTRACTS = {
    SUP: {
        "parties": ["Logística Integral del Este, S.R.L.", "Supermercados del Caribe, S.A."],
        "effective_date": F("2024-07-01", SUP, 1, "entra en vigor el 1 de julio de 2024"),
        "expiry_date": F("2027-06-30", SUP, 1, "vence el 30 de junio de 2027"),
        "auto_renewal": F(False, SUP, 1, "El contrato no se renovará automáticamente"),
        "change_of_control_clause": F(True, SUP, 2, "Si el Prestador experimenta un cambio de control"),
        "change_of_control_consent_required": F(True, SUP, 2, "deberá obtener el consentimiento previo y por escrito del Cliente"),
        "exclusivity": F(True, SUP, 2, "el Cliente contratará exclusivamente al Prestador"),
        "non_compete": {"value": None},
        "liability_cap": F("honorarios de los últimos 12 meses", SUP, 2, "no excederá los honorarios pagados en los últimos doce (12) meses"),
        "assignment_restricted": {"value": None},
        "governing_law": F("República Dominicana", SUP, 2, "se rige por las leyes de la República Dominicana"),
        "annual_value": F(96000000, SUP, 1, "RD$ 96,000,000"),
    },
    FLOTA: {
        "parties": ["Flota Andina Leasing, S.A.", "Logística Integral del Este, S.R.L."],
        "expiry_date": F("2029-01-14", FLOTA, 1, "vence el 14 de enero de 2029"),
        "auto_renewal": F(True, FLOTA, 1, "con renovación automática por períodos de un año"),
        "change_of_control_clause": {"value": False},
        "liability_cap": F("ilimitada", FLOTA, 1, "la responsabilidad del Cliente será ilimitada"),
        "assignment_restricted": F(True, FLOTA, 1, "no podrá ceder este contrato ni sus derechos sin el consentimiento previo"),
        "governing_law": F("República Dominicana", FLOTA, 1, "Leyes de la República Dominicana"),
    },
    ALM: {
        "parties": ["Inmobiliaria Haina Norte, S.R.L.", "Logística Integral del Este, S.R.L."],
        "expiry_date": F("2032-02-28", ALM, 1, "con vencimiento el 28 de febrero de 2032"),
        "change_of_control_clause": F(True, ALM, 1, "El Arrendatario notificará al Arrendador cualquier cambio de control"),
        "change_of_control_consent_required": F(False, ALM, 1, "dentro de los treinta (30) días siguientes a su ocurrencia"),
        "assignment_restricted": F(True, ALM, 1, "Queda prohibida la cesión o el subarrendamiento sin autorización escrita"),
    },
}

LITIGATION = {
    LIT: {
        "case_type": F("laboral", LIT, 1, "demanda laboral por despido injustificado"),
        "status": F("abierto", LIT, 1, "Estado: abierto, pendiente de audiencia de fondo"),
        "claimed_amount": F("RD$ 4,500,000", LIT, 1, "Monto reclamado: RD$ 4,500,000"),
        "provisioned": F(False, LIT, 1, "la empresa no ha registrado provisión contable"),
    }
}

REPORT = {
    "executive_summary": (
        "Se revisaron cuatro documentos del data room de Logística Integral del Este. Se identifican tres banderas rojas: "
        "consentimiento de cambio de control en el contrato con Supermercados del Caribe (31 % de ingresos), responsabilidad "
        "ilimitada frente a Flota Andina y un litigio laboral sin provisión. Se recomienda condicionar el cierre al consentimiento "
        "del cliente y negociar indemnidades específicas."
    ),
    "key_issues": [
        {"text": "El contrato con Supermercados del Caribe exige consentimiento previo ante cambio de control.",
         "citations": [{"doc_id": SUP, "page": 2, "quote": "deberá obtener el consentimiento previo y por escrito del Cliente"}]},
        {"text": "La responsabilidad frente a Flota Andina es ilimitada.",
         "citations": [{"doc_id": FLOTA, "page": 1, "quote": "la responsabilidad del Cliente será ilimitada"}]},
        {"text": "Demanda laboral de RD$ 4,500,000 sin provisión contable.",
         "citations": [{"doc_id": LIT, "page": 1, "quote": "Monto reclamado: RD$ 4,500,000"}]},
    ],
    "information_requests": [
        "Anexos y condiciones generales del contrato con Supermercados del Caribe.",
        "Opinión del abogado externo sobre la demanda del Sr. J. Pérez.",
        "Pólizas de seguro que cubran la flota arrendada.",
    ],
}

_DOC = re.compile(r"doc_id=([A-Za-z0-9_.-]+)")


def _doc_of(user: str) -> str:
    return _DOC.search(user).group(1)


def make_llm() -> FakeProvider:
    llm = FakeProvider()
    llm.on_json("Classification", lambda s, u: CLASSIFICATIONS[_doc_of(u)])
    llm.on_json("ContractTerms", lambda s, u: CONTRACTS[_doc_of(u)])
    llm.on_json("LitigationTerms", lambda s, u: LITIGATION[_doc_of(u)])
    llm.on_json("ReportSummary", lambda s, u: REPORT)
    return llm


@pytest.fixture
def store(tmp_path):
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    return LocalStore(tmp_path)


@pytest.fixture
def llm():
    return make_llm()
