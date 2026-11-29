"""Esquemas del caso 13: bases de la licitación, datos de cada oferta y evaluación del comité."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from agentkit.citations import Citation


class Criterion(BaseModel):
    id: str = Field(description="C1, C2... (lo reasigna el sistema)")
    name: str
    kind: Literal["puntaje_tecnico", "economico", "cumple_no_cumple"]
    max_points: float = Field(0, description="Puntaje máximo; 0 para cumple/no cumple")
    description: str
    citation: Citation


class RequiredDoc(BaseModel):
    name: str = Field(description="Documento exigido (garantía de seriedad, registro de proveedor, estados financieros...)")
    disqualifying: bool = Field(description="True si su ausencia descalifica")
    citation: Citation


class TenderSpec(BaseModel):
    title: str
    budget: float | None = Field(None, description="Presupuesto de referencia, si se publica")
    currency: str = "DOP"
    bid_guarantee_pct: float | None = Field(None, description="Garantía de seriedad de la oferta en % del monto ofertado")
    criteria: list[Criterion]
    required_docs: list[RequiredDoc]
    penalties: list[str] = Field(default_factory=list, description="Penalidades por atraso o incumplimiento")


class DocCheck(BaseModel):
    name: str = Field(description="Nombre exacto del documento exigido")
    present: bool
    citation: Citation | None = None


class CriterionEvidence(BaseModel):
    criterion_id: str
    proposed_points: float = Field(0, description="Puntaje propuesto (técnico); el sistema lo limita al máximo")
    complies: bool | None = Field(None, description="Para cumple/no cumple")
    rationale: str
    citation: Citation | None = None


class BidExtraction(BaseModel):
    bidder: str
    total_price: float | None = None
    price_citation: Citation | None = None
    guarantee_amount: float | None = None
    guarantee_citation: Citation | None = None
    documents: list[DocCheck]
    evidence: list[CriterionEvidence]


class BidResult(BaseModel):
    bidder: str
    price: float | None
    technical: dict[str, float]
    economic: float
    total: float
    disqualified: bool
    reasons: list[str]
    flags: list[str]
    rank: int | None = None
