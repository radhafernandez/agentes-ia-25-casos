"""Esquemas del caso 4: hechos XBRL, factores de riesgo, MD&A y estados financieros en PDF."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from agentkit.citations import Citation, Claim


class XbrlFact(BaseModel):
    metric: str
    concept: str
    value: float
    unit: str
    period_start: str | None = None
    period_end: str
    fy: int | None = None
    fp: str | None = None
    form: str
    accession: str


class Check(BaseModel):
    name: str
    passed: bool
    detail: str


class RiskCategory(str, Enum):
    macro = "macroeconómico"
    market = "mercado y competencia"
    operational = "operativo"
    financial = "financiero"
    regulatory = "regulatorio y legal"
    technology = "tecnología y ciberseguridad"
    esg = "ESG y clima"
    people = "personas"
    strategic = "estratégico"
    other = "otro"


class RiskFactor(BaseModel):
    title: str = Field(description="Encabezado del factor de riesgo, tal como aparece o resumido en una línea")
    category: RiskCategory
    summary: str = Field(description="Una o dos oraciones")
    citation: Citation


class RiskFactors(BaseModel):
    risk_factors: list[RiskFactor]


class RiskDiff(BaseModel):
    new: list[str] = Field(default_factory=list)
    removed: list[str] = Field(default_factory=list)
    persisting: list[str] = Field(default_factory=list)
    compared_with: str | None = None


class Direction(str, Enum):
    up = "aumento"
    down = "disminución"
    flat = "estable"


class MdaDriver(BaseModel):
    metric: str = Field(description="Ingresos, margen bruto, gastos operativos, flujo de caja, etc.")
    direction: Direction
    explanation: Claim = Field(description="Causa explicada por la gerencia, con cita")


class MdaAnalysis(BaseModel):
    drivers: list[MdaDriver]
    outlook: list[Claim] = Field(default_factory=list, description="Perspectivas o guía cualitativa de la gerencia")
    liquidity: list[Claim] = Field(default_factory=list, description="Liquidez, deuda, recompras, dividendos")
    legal_proceedings: list[Claim] = Field(default_factory=list)


class FilingExtraction(BaseModel):
    ticker: str
    cik: str
    form: str
    accession: str
    fiscal_year: int
    period_end: str
    source_url: str
    facts: dict[str, XbrlFact]
    derived: dict[str, float | None]
    risk_factors: list[RiskFactor]
    risk_diff: RiskDiff
    mda: MdaAnalysis
    sections_found: list[str]
    checks: list[Check]
    invalid_citations: list[dict] = Field(default_factory=list)
    security_alerts: list[str] = Field(default_factory=list)


# ------------------------------------------------------------------ estados financieros en PDF
class Num(BaseModel):
    value: float | None = None
    citation: Citation | None = None


class FinancialStatements(BaseModel):
    """Estados financieros de emisores sin XBRL (ej. reportes a la SIMV o a la bolsa local)."""

    company: str
    period_end: str = Field(description="AAAA-MM-DD")
    currency: str
    unit: str = Field(description="unidades, miles o millones, tal como indica el encabezado")
    total_assets: Num = Field(default_factory=Num)
    current_assets: Num = Field(default_factory=Num)
    cash: Num = Field(default_factory=Num)
    total_liabilities: Num = Field(default_factory=Num)
    current_liabilities: Num = Field(default_factory=Num)
    total_debt: Num = Field(default_factory=Num, description="Préstamos y bonos, corto más largo plazo")
    total_equity: Num = Field(default_factory=Num)
    revenue: Num = Field(default_factory=Num)
    gross_profit: Num = Field(default_factory=Num)
    operating_income: Num = Field(default_factory=Num)
    net_income: Num = Field(default_factory=Num)
    operating_cash_flow: Num = Field(default_factory=Num)
    capex: Num = Field(default_factory=Num, description="Adquisición de propiedad, planta y equipo, en positivo")
    net_income_cash_flow: Num = Field(default_factory=Num, description="Utilidad neta tal como aparece al inicio del flujo de efectivo, si aplica")


class StatementsResult(BaseModel):
    doc_id: str
    statements: FinancialStatements
    derived: dict[str, float | None]
    checks: list[Check]
    invalid_citations: list[dict] = Field(default_factory=list)
