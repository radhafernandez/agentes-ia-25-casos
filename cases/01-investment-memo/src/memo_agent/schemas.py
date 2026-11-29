"""Esquemas de datos del caso 1: Investment Memo Generator.

Todos los modelos se validan con Pydantic y se exportan a JSON Schema
(ver `python -m memo_agent.schemas > schemas/memo.schema.json`).
"""

from __future__ import annotations

import json
from enum import Enum

from pydantic import BaseModel, Field, field_validator

from agentkit.citations import Citation, Claim


class Severity(str, Enum):
    low = "baja"
    medium = "media"
    high = "alta"
    critical = "crítica"


class PeriodFinancials(BaseModel):
    """Estados financieros normalizados de un periodo, en la moneda y unidad indicadas."""

    period: str = Field(description="Etiqueta del periodo, ej. FY2024 o LTM jun-2025")
    revenue: float | None = Field(None, description="Ingresos netos")
    cogs: float | None = Field(None, description="Costo de ventas (positivo)")
    gross_profit: float | None = None
    ebitda: float | None = Field(None, description="EBITDA reportado o ajustado según indique la fuente")
    ebit: float | None = None
    net_income: float | None = None
    operating_cash_flow: float | None = None
    capex: float | None = Field(None, description="Inversiones de capital (positivo)")
    cash: float | None = None
    total_debt: float | None = None
    citations: list[Citation] = Field(default_factory=list, description="Una cita por cifra relevante")


class ExtractedFinancials(BaseModel):
    company: str
    currency: str = Field(description="Código ISO 4217, ej. USD o DOP")
    unit: str = Field(description="unidades, miles o millones")
    ebitda_is_adjusted: bool = False
    periods: list[PeriodFinancials] = Field(min_length=1)
    notes: list[str] = Field(default_factory=list, description="Ambigüedades encontradas al normalizar")

    @field_validator("unit")
    @classmethod
    def _unit(cls, v: str) -> str:
        v = v.lower().strip()
        if v not in {"unidades", "miles", "millones"}:
            raise ValueError("unit debe ser unidades, miles o millones")
        return v


class Metrics(BaseModel):
    period: str
    revenue_growth: float | None = None
    gross_margin: float | None = None
    ebitda_margin: float | None = None
    net_margin: float | None = None
    cash_conversion: float | None = Field(None, description="(OCF - capex) / EBITDA")
    net_debt: float | None = None
    net_leverage: float | None = Field(None, description="Deuda neta / EBITDA")


class RiskFinding(BaseModel):
    title: str
    description: str
    severity: Severity
    mitigant: str | None = None
    citations: list[Citation] = Field(min_length=1)


class RiskReport(BaseModel):
    risks: list[RiskFinding]
    open_questions: list[str] = Field(default_factory=list, description="Preguntas para la gerencia o el vendedor")


class MarketFinding(BaseModel):
    statement: str
    source: str = Field(description="URL o identificador del proveedor de datos")
    as_of: str | None = None


class MarketReport(BaseModel):
    market_size: str | None = None
    growth_drivers: list[str] = Field(default_factory=list)
    competitors: list[str] = Field(default_factory=list)
    findings: list[MarketFinding] = Field(default_factory=list)
    data_gaps: list[str] = Field(default_factory=list)


class MemoSection(BaseModel):
    key: str = Field(description="Clave de la sección de la plantilla")
    title: str
    paragraphs: list[Claim] = Field(description="Cada párrafo es una afirmación con sus citas")


class InvestmentMemo(BaseModel):
    company: str
    recommendation_draft: str = Field(description="Postura preliminar para discusión; la decide el comité")
    sections: list[MemoSection]


class VerifiedMemo(BaseModel):
    memo: InvestmentMemo
    financials: ExtractedFinancials
    metrics: list[Metrics]
    risks: RiskReport
    market: MarketReport
    unverified_claims: list[dict]
    verification_rate: float


TEMPLATE_SECTIONS = [
    ("thesis", "Tesis de inversión"),
    ("company", "Descripción de la empresa"),
    ("market", "Mercado y competencia"),
    ("financials", "Desempeño financiero"),
    ("valuation", "Consideraciones de valoración"),
    ("risks", "Riesgos y mitigantes"),
    ("bear_case", "Caso bajista"),
    ("open_questions", "Preguntas abiertas y próximos pasos"),
]


if __name__ == "__main__":
    print(json.dumps({m.__name__: m.model_json_schema() for m in (ExtractedFinancials, RiskReport, MarketReport, InvestmentMemo)}, ensure_ascii=False, indent=2))
