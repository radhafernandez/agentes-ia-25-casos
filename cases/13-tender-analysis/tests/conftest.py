"""Bases y evaluación de ofertas grabadas (modo replay)."""

import re
import shutil
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"
TID = "ayto-2026-01"


def C(page, quote, doc="pliego"):
    return {"doc_id": doc, "page": page, "quote": quote}


SPEC = {
    "title": "AYTO-CCC-CP-2026-0001 Adquisición de 120 portátiles", "budget": 6000000, "currency": "DOP", "bid_guarantee_pct": 1,
    "criteria": [
        {"id": "x", "name": "Especificaciones técnicas mínimas", "kind": "cumple_no_cumple", "max_points": 0,
         "description": "8 núcleos, 16 GB RAM, 512 GB SSD", "citation": C(2, "procesador de 8 núcleos, 16 GB de RAM y 512 GB SSD (cumple / no cumple)")},
        {"id": "x", "name": "Experiencia en suministros similares", "kind": "puntaje_tecnico", "max_points": 20, "description": "Contratos similares",
         "citation": C(2, "Experiencia en suministros similares: hasta 20 puntos")},
        {"id": "x", "name": "Garantía y soporte técnico", "kind": "puntaje_tecnico", "max_points": 20, "description": "Meses y respuesta",
         "citation": C(2, "Garantía y soporte técnico: hasta 20 puntos")},
        {"id": "x", "name": "Plazo de entrega", "kind": "puntaje_tecnico", "max_points": 10, "description": "Días", "citation": C(2, "Plazo de entrega: hasta 10 puntos")},
        {"id": "x", "name": "Oferta económica", "kind": "economico", "max_points": 50, "description": "Proporcional al menor precio",
         "citation": C(2, "Oferta económica: hasta 50 puntos")},
    ],
    "required_docs": [
        {"name": "Garantía de seriedad de la oferta", "disqualifying": True, "citation": C(2, "Garantía de seriedad de la oferta (no subsanable)")},
        {"name": "Registro de Proveedores del Estado", "disqualifying": True, "citation": C(2, "inscripción en el Registro de Proveedores del Estado (no subsanable)")},
        {"name": "Certificación TSS al día", "disqualifying": False, "citation": C(2, "Tesorería de la Seguridad Social al día (subsanable)")},
    ],
    "penalties": ["0.5% por día de atraso"],
}


def D(name, present, quote=None, page=1):
    return {"name": name, "present": present, "citation": C(page, quote, "oferta") if quote else None}


def E(cid, pts, quote, page=2, complies=None):
    return {"criterion_id": cid, "proposed_points": pts, "complies": complies, "rationale": "según la oferta", "citation": C(page, quote, "oferta")}


GS, RP, TSS = "Garantía de seriedad de la oferta", "Registro de Proveedores del Estado", "Certificación TSS al día"
BIDS = {
    "alfa-tech": {"total_price": 5400000, "price_citation": C(3, "monto total ofertado RD$5,400,000.00", "oferta"),
                  "guarantee_amount": 54000, "guarantee_citation": C(1, "póliza de fianza por RD$54,000.00", "oferta"),
                  "documents": [D(GS, True, "Garantía de seriedad: póliza de fianza"), D(RP, True, "Registro de Proveedores del Estado número RPE-11111"), D(TSS, True, "Certificación de la TSS al día")],
                  "evidence": [E("C1", 0, "procesador de 8 núcleos, 16 GB de memoria RAM", complies=True), E("C2", 18, "9 contratos públicos similares"),
                               E("C3", 16, "Garantía de 36 meses en sitio"), E("C4", 8, "Plazo de entrega: 20 días calendario")]},
    "beta-sistemas": {"total_price": 5100000, "price_citation": C(3, "monto total ofertado RD$5,100,000.00", "oferta"),
                      "guarantee_amount": 40000, "guarantee_citation": C(1, "garantía bancaria por RD$40,000.00", "oferta"),
                      "documents": [D(GS, True, "Garantía de seriedad: garantía bancaria"), D(RP, True, "Registro de Proveedores del Estado número RPE-22222"), D(TSS, True, "Certificación de la TSS al día")],
                      "evidence": [E("C1", 0, "procesador de 8 núcleos, 16 GB de RAM y 512 GB SSD", complies=True), E("C2", 12, "5 contratos similares"),
                                   E("C3", 12, "Garantía de 24 meses"), E("C4", 6, "Entrega en 30 días")]},
    "gamma-digital": {"total_price": 3900000, "price_citation": C(3, "monto total ofertado RD$3,900,000.00", "oferta"),
                      "guarantee_amount": 39000, "guarantee_citation": C(1, "póliza por RD$39,000.00", "oferta"),
                      "documents": [D(GS, True, "Garantía de seriedad: póliza"), D(RP, True, "Registro de Proveedores del Estado número RPE-33333"), D(TSS, True, "Certificación de la TSS al día")],
                      "evidence": [E("C1", 0, "procesador de 8 núcleos, 16 GB de RAM y 512 GB SSD", complies=True), E("C2", 10, "3 contratos similares"),
                                   E("C3", 12, "Garantía de 24 meses con respuesta en 72 horas"), E("C4", 12, "Entrega en 10 días")]},
    "delta-soluciones": {"total_price": 5600000, "price_citation": C(3, "monto total ofertado RD$5,600,000.00", "oferta"),
                         "guarantee_amount": 56000, "guarantee_citation": C(1, "póliza de fianza por RD$56,000.00", "oferta"),
                         "documents": [D(GS, True, "Garantía de seriedad: póliza de fianza"), D(RP, True, "Registro de Proveedores del Estado número RPE-44444"), D(TSS, True, "Certificación de la TSS al día")],
                         "evidence": [E("C1", 0, "procesador de 8 núcleos, 16 GB de memoria RAM", complies=True), E("C2", 14, "6 contratos similares"),
                                      E("C3", 16, "Garantía de 36 meses"), E("C4", 8, "Entrega en 25 días")]},
}


def _bid(s, u):
    name = re.search(r'oferta de "([^"]+)"', s).group(1)
    return {"bidder": name, **BIDS[name]}


def make_llm() -> FakeProvider:
    llm = FakeProvider()
    llm.on_json("TenderSpec", lambda s, u: SPEC)
    llm.on_json("BidExtraction", _bid)
    return llm


@pytest.fixture
def store(tmp_path):
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    return LocalStore(tmp_path)
