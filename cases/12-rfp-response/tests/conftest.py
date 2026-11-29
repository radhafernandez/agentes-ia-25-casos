"""Respuestas grabadas del modelo (modo replay) para el pliego de ejemplo."""

import re
import shutil
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"
P = "pliego"


def R(text, cat, mand, page, quote):
    return {"id": "x", "text": text, "category": cat, "mandatory": mand, "citation": {"doc_id": P, "page": page, "quote": quote}}


REQS = {"requirements": [
    R("Disponibilidad mínima de 99.9% mensual.", "servicio", True, 2, "disponibilidad mínima de 99.9% mensual"),
    R("Datos cifrados en reposo y en tránsito.", "seguridad", True, 2, "almacenarse cifrados en reposo y en tránsito"),
    R("Certificación ISO/IEC 27001 vigente.", "seguridad", True, 2, "certificación ISO/IEC 27001 vigente"),
    R("Datos alojados en una región de América Latina (valorable).", "tecnico", False, 2, "región de América Latina"),
    R("Soporte técnico en español 24x7.", "servicio", True, 2, "soporte técnico en español 24 horas"),
    R("Tres contratos similares en los últimos cinco años.", "experiencia", True, 3, "al menos tres contratos similares"),
    R("Inscripción activa en el Registro de Proveedores del Estado.", "legal", True, 3, "Registro de Proveedores del Estado"),
    R("Tiempo de restauración de respaldos no mayor de 2 horas.", "tecnico", True, 3, "tiempo de restauración de respaldos no mayor de 2 horas"),
    R("Pago anticipado del 50%.", "comercial", True, 3, "pago anticipado del 50%"),
]}

META = {"issuer": {"value": "Instituto Nacional de Datos", "citation": {"doc_id": P, "page": 1, "quote": "INSTITUTO NACIONAL DE DATOS"}},
        "title": {"value": "IND-CCC-LPN-2026-0001", "citation": {"doc_id": P, "page": 1, "quote": "Proceso IND-CCC-LPN-2026-0001"}},
        "due_date": {"value": "2027-01-15", "citation": {"doc_id": P, "page": 1, "quote": "presentación de ofertas es el 2027-01-15"}},
        "questions_deadline": {"value": "2026-12-18", "citation": {"doc_id": P, "page": 1, "quote": "hasta el 2026-12-18"}},
        "submission_format": {"value": "Portal transaccional", "citation": {"doc_id": P, "page": 1, "quote": "portal transaccional de compras públicas"}},
        "evaluation_criteria": ["Técnica 70", "Económica 30"]}

FICHA = "ficha-respaldo"
RULES = [
    ("SOC 2", {"answer": "La empresa cuenta con informe SOC 2 Tipo II.", "compliance": "cumple", "library_ids": ["A-SOC-OLD"]}),
    ("penetración", {"answer": "Se realizan pruebas de penetración externas anuales y los hallazgos críticos se corrigen en 15 días.", "compliance": "cumple", "library_ids": ["A-PEN-01"]}),
    ("99.9", {"answer": "La solución ofrece un SLA de 99.95% de disponibilidad mensual con créditos de servicio.", "compliance": "cumple", "library_ids": ["LIB:A-SLA-01"]}),
    ("cifrados", {"answer": "Los datos se cifran en reposo con AES-256 y en tránsito con TLS 1.2 o superior.", "compliance": "cumple", "library_ids": ["A-CIF-01"]}),
    ("27001", {"answer": "La empresa mantiene certificación ISO/IEC 27001:2022 vigente.", "compliance": "cumple", "library_ids": ["A-ISO-01"]}),
    ("América Latina", {"answer": "Los datos pueden alojarse en la región de Brasil (São Paulo).", "compliance": "parcial",
                        "doc_citations": [{"doc_id": FICHA, "page": 1, "quote": "Brasil (São Paulo)"}]}),
    ("24x7", {"answer": "Soporte en español e inglés 24x7 por teléfono, correo y portal.", "compliance": "cumple", "library_ids": ["A-SOP-01"]}),
    ("contratos", {"answer": "La empresa ha ejecutado cinco contratos de servicios de nube para entidades públicas y financieras entre 2022 y 2026.", "compliance": "cumple", "library_ids": ["A-EXP-01"]}),
    ("Registro de Proveedores", {"answer": "", "compliance": "requiere_sme", "gaps": ["Adjuntar constancia de inscripción vigente"]}),
    ("restauración", {"answer": "El RTO del servicio de respaldo es de 4 horas para volúmenes de hasta 1 TB.", "compliance": "no_cumple",
                      "doc_citations": [{"doc_id": FICHA, "page": 1, "quote": "Tiempo objetivo de restauración (RTO) de 4 horas"}]}),
]


def _draft(s, u):
    out = []
    for rid, text in re.findall(r'"requirement_id": "(R-\d+)", "texto": "(.*?)"', u):
        spec = next((v for k, v in RULES if k.lower() in text.lower()), None)
        if spec:
            out.append({"requirement_id": rid, "library_ids": [], "doc_citations": [], "gaps": [], **spec})
    return {"answers": out}


def make_llm() -> FakeProvider:
    llm = FakeProvider()
    llm.on_json("RequirementList", lambda s, u: REQS)
    llm.on_json("RfpMeta", lambda s, u: META)
    llm.on_json("DraftBatch", _draft)
    return llm


@pytest.fixture
def store(tmp_path):
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    return LocalStore(tmp_path)
