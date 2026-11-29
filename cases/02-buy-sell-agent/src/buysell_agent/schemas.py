"""Esquemas del caso 2: Buy vs. Sell Side Agent."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from agentkit.citations import Citation, Claim


class Profile(str, Enum):
    buy = "buy"
    sell = "sell"


class KPIValue(BaseModel):
    value: float | None = None
    citation: Citation | None = None


class GuidanceItem(BaseModel):
    metric: str = Field(description="revenue, eps, ebitda, operating_margin, capex u otra")
    period: str
    low: float | None = None
    high: float | None = None
    citation: Citation


class EarningsExtraction(BaseModel):
    """KPIs del comunicado de resultados. Cifras tal como aparecen; sin cálculos."""

    issuer: str
    ticker: str
    period: str = Field(description="ej. Q3 FY2026")
    currency: str
    unit: str = Field(description="unidades, miles o millones (EPS siempre en unidades por acción)")
    revenue: KPIValue = Field(default_factory=KPIValue)
    eps_diluted: KPIValue = Field(default_factory=KPIValue)
    operating_income: KPIValue = Field(default_factory=KPIValue)
    ebitda: KPIValue = Field(default_factory=KPIValue)
    guidance: list[GuidanceItem] = Field(default_factory=list)
    management_highlights: list[Claim] = Field(default_factory=list, description="3 a 6 mensajes clave con cita")


class Surprise(BaseModel):
    metric: str
    actual: float | None
    consensus: float | None
    surprise_pct: float | None


class ThesisPillar(BaseModel):
    id: str
    statement: str
    metric: str | None = Field(None, description="KPI que lo mide, si es cuantitativo")
    operator: str | None = Field(None, description=">=, <=, >, <")
    threshold: float | None = None


class Thesis(BaseModel):
    ticker: str
    issuer: str
    owner: str = Field(description="Analista o PM responsable")
    pillars: list[ThesisPillar]
    kill_criteria: list[str] = Field(default_factory=list)


class PillarStatus(BaseModel):
    pillar_id: str
    status: str = Field(description="confirma | debilita | invalida | sin_datos")
    evidence: list[Claim] = Field(default_factory=list)


class ThesisCheck(BaseModel):
    ticker: str
    period: str
    verdict: str = Field(description="confirma | debilita | invalida")
    summary: str
    pillars: list[PillarStatus]
    questions_for_management: list[str] = Field(default_factory=list)


class NoteSection(BaseModel):
    title: str
    paragraphs: list[Claim]


class ResearchNote(BaseModel):
    title: str
    ticker: str
    period: str
    key_takeaways: list[Claim] = Field(min_length=2, max_length=5)
    sections: list[NoteSection]
    disclaimers: list[str] = Field(default_factory=list)


class ComplianceResult(BaseModel):
    restricted: bool
    missing_disclaimers: list[str]
    blocked: bool
    reasons: list[str]
