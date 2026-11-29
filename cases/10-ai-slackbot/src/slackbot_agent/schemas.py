"""Esquemas del caso 10: intención del mensaje, respuesta con fuentes, resumen de hilo y solicitud enrutada."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from agentkit.citations import Citation


class Intent(BaseModel):
    intent: Literal["pregunta", "resumir_hilo", "solicitud", "saludo", "fuera_de_alcance"]
    topic: str | None = Field(None, description="Tema principal en pocas palabras")
    team: str | None = Field(None, description="Equipo destino para solicitudes: ti, rrhh, finanzas, compras, legal")


class KbAnswer(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    found: bool = Field(description="False si los fragmentos no contienen la respuesta")


class ThreadPoint(BaseModel):
    text: str
    message_ts: str = Field(description="ts del mensaje del hilo que lo respalda")
    quote: str = Field(description="Fragmento literal de ese mensaje")


class ThreadSummary(BaseModel):
    summary: str
    decisions: list[ThreadPoint] = Field(default_factory=list)
    action_items: list[ThreadPoint] = Field(default_factory=list, description="Tareas con responsable si se menciona")
    open_questions: list[str] = Field(default_factory=list)


class Ticket(BaseModel):
    team: Literal["ti", "rrhh", "finanzas", "compras", "legal"]
    title: str
    description: str
    priority: Literal["baja", "media", "alta"] = "media"
    requester: str = ""


class Reply(BaseModel):
    text: str
    kind: str
    sources: list[str] = Field(default_factory=list)
    ticket_id: str | None = None
    flags: list[str] = Field(default_factory=list)
