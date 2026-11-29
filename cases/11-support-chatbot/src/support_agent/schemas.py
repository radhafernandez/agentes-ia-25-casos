"""Esquemas del caso 11: ruteo del mensaje, respuesta de la base de conocimiento, sesión y traspaso a agente humano."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from agentkit.citations import Citation


class Route(BaseModel):
    intent: Literal["faq", "estado_pedido", "estado_caso", "crear_caso", "agente_humano", "saludo", "fuera_de_alcance"]
    sentiment: Literal["negativo", "neutral", "positivo"] = "neutral"
    language: Literal["es", "en"] = "es"
    order_id: str | None = Field(None, description="Número de pedido si el cliente lo menciona")
    case_id: str | None = Field(None, description="Número de caso si el cliente lo menciona")
    sensitive: bool = Field(False, description="Fraude, amenaza legal, queja formal, cancelación o datos personales de terceros")


class KbAnswer(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    found: bool


class CaseDraft(BaseModel):
    category: Literal["facturacion", "entrega", "producto", "cuenta", "otro"]
    title: str
    description: str


class HandoffSummary(BaseModel):
    summary: str = Field(description="Qué necesita el cliente y qué se intentó, en 2 a 4 oraciones")
    customer_goal: str
    attempted: list[str] = Field(default_factory=list)
    suggested_next_step: str


class Turn(BaseModel):
    role: Literal["cliente", "bot", "sistema"]
    text: str
    at: str
    meta: dict = Field(default_factory=dict)


class Session(BaseModel):
    id: str
    customer_id: str | None = None
    language: str = "es"
    turns: list[Turn] = Field(default_factory=list)
    not_found: int = 0
    negative: int = 0
    status: Literal["activa", "traspasada", "cerrada"] = "activa"
    handoff_reason: str | None = None
    csat: int | None = None


class BotReply(BaseModel):
    text: str
    intent: str
    sources: list[str] = Field(default_factory=list)
    handoff: bool = False
    handoff_reason: str | None = None
    case_id: str | None = None
    ask_csat: bool = False
