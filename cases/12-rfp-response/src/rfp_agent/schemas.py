"""Esquemas del caso 12: requisitos del pliego, metadatos, respuestas propuestas, biblioteca y decisión de participar."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from agentkit.citations import Citation

Category = Literal["tecnico", "seguridad", "servicio", "comercial", "legal", "experiencia", "otro"]
Compliance = Literal["cumple", "parcial", "no_cumple", "requiere_sme"]


class Requirement(BaseModel):
    id: str = Field(description="Se reemplaza por el sistema (R-001...)")
    text: str
    category: Category
    mandatory: bool = Field(description="True si el pliego lo exige (deberá, obligatorio, excluyente)")
    citation: Citation | None = None


class RequirementList(BaseModel):
    requirements: list[Requirement]


class Dated(BaseModel):
    value: str | None = None
    citation: Citation | None = None


class RfpMeta(BaseModel):
    issuer: Dated = Field(default_factory=Dated)
    title: Dated = Field(default_factory=Dated)
    due_date: Dated = Field(default_factory=Dated, description="Fecha límite de presentación AAAA-MM-DD")
    questions_deadline: Dated = Field(default_factory=Dated, description="Fecha límite de consultas AAAA-MM-DD")
    submission_format: Dated = Field(default_factory=Dated)
    evaluation_criteria: list[str] = Field(default_factory=list)


class LibraryAnswer(BaseModel):
    id: str
    question: str
    answer: str
    tags: list[str] = Field(default_factory=list)
    approved_by: str
    expires: str | None = Field(None, description="AAAA-MM-DD; vencidas no se usan")


class DraftAnswer(BaseModel):
    requirement_id: str
    answer: str = Field(description="Respuesta propuesta en tono formal; vacía si requiere_sme")
    compliance: Compliance
    library_ids: list[str] = Field(default_factory=list, description="IDs de respuestas aprobadas usadas")
    doc_citations: list[Citation] = Field(default_factory=list, description="Citas a fichas técnicas o certificaciones")
    gaps: list[str] = Field(default_factory=list, description="Qué falta confirmar con un especialista")


class DraftBatch(BaseModel):
    answers: list[DraftAnswer]


class ReviewedAnswer(DraftAnswer):
    category: str
    mandatory: bool
    requirement: str
    sme: str | None = None
    issues: list[str] = Field(default_factory=list)


class BidDecision(BaseModel):
    score: float
    recommendation: Literal["participar", "participar_con_condiciones", "no_participar"]
    factors: dict[str, float]
    reasons: list[str]
