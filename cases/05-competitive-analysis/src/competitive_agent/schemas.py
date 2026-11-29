"""Esquemas del caso 5: señales competitivas, precios y tarifas, benchmark financiero y digest."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from agentkit.citations import Citation, Claim


class SignalType(str, Enum):
    price_change = "cambio_precio"
    new_product = "nuevo_producto"
    feature = "funcionalidad"
    partnership = "alianza"
    leadership = "liderazgo"
    hiring = "contratacion"
    funding = "financiamiento"
    regulatory = "regulatorio"
    expansion = "expansion"
    other = "otro"


class Signal(BaseModel):
    type: SignalType
    summary: str = Field(description="Una oración en español: qué hizo el competidor")
    citation: Citation


class PricePoint(BaseModel):
    product: str = Field(description="Producto o plan, tal como lo nombra el competidor")
    metric: str = Field(description="tasa, comision, precio, cargo_anual, etc.")
    value: float
    unit: str = Field(description="'% anual', 'RD$', 'USD/mes', etc.")
    conditions: str | None = Field(None, description="Monto mínimo, plazo, segmento")
    citation: Citation


class PageExtraction(BaseModel):
    signals: list[Signal] = Field(default_factory=list)
    prices: list[PricePoint] = Field(default_factory=list)


class StoredSignal(BaseModel):
    competitor: str
    source: str
    detected_at: str
    type: SignalType
    summary: str
    impact: str
    citation: Citation
    url: str


class PriceChange(BaseModel):
    competitor: str
    product: str
    metric: str
    unit: str
    old: float | None
    new: float | None
    delta: float | None
    citation: Citation | None = None


class Battlecard(BaseModel):
    competitor: str
    their_moves: list[Claim] = Field(description="Movimientos del competidor en el período, con cita")
    how_we_win: list[str] = Field(description="Argumentos basados SOLO en el documento de posicionamiento propio")
    watch_items: list[str] = Field(default_factory=list)


class DigestReport(BaseModel):
    executive_summary: str
    highlights: list[Claim]
    battlecards: list[Battlecard]
