"""Esquemas del caso 16."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Segment(BaseModel):
    idx: int
    speaker: Literal["agente", "cliente"]
    start_s: float = 0.0
    end_s: float = 0.0
    text: str
    confidence: float = 1.0


class Transcript(BaseModel):
    interaction_id: str
    channel: Literal["voz", "chat", "whatsapp"]
    agent_id: str
    team: str = ""
    started_at: str = ""
    duration_s: float = 0.0
    language: str = "es"
    segments: list[Segment]


class CriterionResult(BaseModel):
    criterion_id: str
    answer: Literal["si", "no", "na"]
    segment_idx: int | None = Field(None, description="Índice del segmento que contiene la cita (obligatorio si answer = si)")
    quote: str = Field("", description="Fragmento literal del segmento citado")
    rationale: str = Field("", description="Una oración que justifica la respuesta")


class Risk(BaseModel):
    type: Literal["queja_formal", "amenaza_regulador", "abandono", "dato_sensible", "lenguaje_inapropiado"]
    segment_idx: int
    quote: str


class Evaluation(BaseModel):
    results: list[CriterionResult]
    contact_reason: str = Field(description="Motivo de contacto en 3 a 6 palabras")
    resolution: Literal["resuelto", "no_resuelto", "escalado"]
    sentiment_end: Literal["positivo", "neutral", "negativo"]
    summary: str = Field(description="Resumen de la interacción en dos oraciones")
    risks: list[Risk] = Field(default_factory=list)


class CoachingItem(BaseModel):
    criterion_id: str
    interaction_id: str
    quote: str = Field(description="Fragmento literal de esa interacción que ilustra el punto")
    text: str = Field(description="Observación concreta y accionable, en tono constructivo")


class Coaching(BaseModel):
    strengths: list[CoachingItem] = Field(description="Exactamente 2 fortalezas")
    opportunities: list[CoachingItem] = Field(description="Exactamente 2 oportunidades de mejora")
    message: str = Field(description="Mensaje breve para el agente, en segunda persona, motivador y específico")
