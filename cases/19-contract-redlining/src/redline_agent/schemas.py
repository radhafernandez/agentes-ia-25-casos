"""Esquemas del caso 19."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Rating = Literal["aceptable", "negociar", "linea_roja"]


class ProposedEdit(BaseModel):
    paragraph: int = Field(description="Índice ¶ del párrafo a modificar")
    quote: str = Field(description="Fragmento EXACTO del párrafo que se reemplaza (copiado carácter por carácter)")
    replacement: str = Field(description="Texto nuevo, cambiando solo las palabras necesarias")


class ClauseReview(BaseModel):
    clause_id: str
    segment_id: str
    rating: Rating
    issue: str = Field(description="Qué se aparta del playbook, en una oración")
    edits: list[ProposedEdit] = Field(default_factory=list)
    comment: str = Field(description="Justificación para la contraparte, citando la posición preferida o de respaldo del playbook")


class OutOfPlaybook(BaseModel):
    segment_id: str
    risk: Literal["bajo", "medio", "alto"]
    reason: str


class ContractReview(BaseModel):
    reviews: list[ClauseReview]
    out_of_playbook: list[OutOfPlaybook] = Field(default_factory=list)
    summary: str = Field(description="Resumen de riesgos para el abogado en tres oraciones")
