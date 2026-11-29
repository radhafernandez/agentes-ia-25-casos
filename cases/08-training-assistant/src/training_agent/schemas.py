"""Esquemas del caso 8: curso generado desde procedimientos internos, preguntas con cita, progreso y xAPI."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from agentkit.citations import Citation, Claim


class ModulePlan(BaseModel):
    id: str = Field(description="M1, M2, ...")
    title: str
    objectives: list[str] = Field(description="Objetivos observables: 'El agente podrá...'")
    doc_id: str
    pages: list[int]


class CourseOutline(BaseModel):
    title: str
    audience: str
    modules: list[ModulePlan]


class Question(BaseModel):
    id: str = Field(description="Se reemplaza por el sistema")
    objective: str
    stem: str
    options: list[str] = Field(min_length=2, max_length=5)
    correct_index: int = Field(ge=0)
    explanation: str
    citation: Citation
    difficulty: Literal["basica", "media", "avanzada"] = "media"


class ModuleContent(BaseModel):
    summary: list[Claim] = Field(description="Puntos clave del módulo, cada uno con cita")
    scenarios: list[str] = Field(default_factory=list, description="Situaciones de práctica breves")
    questions: list[Question]


class Module(BaseModel):
    plan: ModulePlan
    content: ModuleContent


class Course(BaseModel):
    id: str
    title: str
    audience: str
    version: str
    modules: list[Module]
    rejected: list[dict] = Field(default_factory=list)
    pass_score: float = 0.8


class TutorAnswer(BaseModel):
    answer: str
    citations: list[Citation]
    escalate: bool = Field(False, description="True si la respuesta no está en los documentos y debe responderla un supervisor")


class LearnerState(BaseModel):
    learner_id: str
    course_id: str
    boxes: dict[str, int] = Field(default_factory=dict, description="Leitner: caja 1 a 5 por pregunta")
    due: dict[str, str] = Field(default_factory=dict, description="Fecha en que vuelve a tocar cada pregunta")
    attempts: list[dict] = Field(default_factory=list)
    certified_at: str | None = None
