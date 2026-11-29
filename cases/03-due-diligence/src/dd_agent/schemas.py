"""Esquemas del caso 3: Due Diligence Assistant (transaccional y de contraparte)."""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field

from agentkit.citations import Citation


class DocType(str, Enum):
    customer_contract = "contrato_cliente"
    supplier_contract = "contrato_proveedor"
    employment = "laboral"
    lease = "arrendamiento"
    financing = "financiamiento"
    ip = "propiedad_intelectual"
    litigation = "litigio"
    permit = "permiso_regulatorio"
    corporate = "societario"
    financial = "financiero"
    other = "otro"


class Classification(BaseModel):
    doc_type: DocType
    counterparty: str | None = Field(None, description="Contraparte principal si es un contrato")
    confidence: float = Field(ge=0, le=1)


class Field_(BaseModel):
    """Valor extraído con su cita. value es None si el documento no lo menciona."""

    value: str | float | bool | None = None
    citation: Citation | None = None


class ContractTerms(BaseModel):
    parties: list[str] = Field(default_factory=list)
    effective_date: Field_ = Field(default_factory=Field_)
    expiry_date: Field_ = Field(default_factory=Field_)
    auto_renewal: Field_ = Field(default_factory=Field_)
    termination_for_convenience: Field_ = Field(default_factory=Field_)
    termination_notice_days: Field_ = Field(default_factory=Field_)
    change_of_control_clause: Field_ = Field(default_factory=Field_, description="True si existe cláusula de cambio de control")
    change_of_control_consent_required: Field_ = Field(default_factory=Field_)
    exclusivity: Field_ = Field(default_factory=Field_)
    non_compete: Field_ = Field(default_factory=Field_)
    liability_cap: Field_ = Field(default_factory=Field_, description="Texto del límite de responsabilidad o 'ilimitada'")
    assignment_restricted: Field_ = Field(default_factory=Field_)
    governing_law: Field_ = Field(default_factory=Field_)
    annual_value: Field_ = Field(default_factory=Field_, description="Valor anual si se indica, en la moneda del contrato")


class LitigationTerms(BaseModel):
    case_type: Field_ = Field(default_factory=Field_)
    status: Field_ = Field(default_factory=Field_)
    claimed_amount: Field_ = Field(default_factory=Field_)
    provisioned: Field_ = Field(default_factory=Field_)


class Extraction(BaseModel):
    doc_id: str
    classification: Classification
    contract: ContractTerms | None = None
    litigation: LitigationTerms | None = None
    summary: str = Field(description="Resumen de 2 a 3 oraciones")


class Finding(BaseModel):
    rule_id: str
    severity: str = Field(description="roja | amarilla | verde")
    title: str
    doc_id: str
    counterparty: str | None = None
    evidence: Citation | None = None
    recommendation: str
    status: str = "abierto"
    owner: str | None = None


class SanctionsHit(BaseModel):
    list_name: str
    listed_name: str
    score: float
    program: str | None = None
    entry_id: str | None = None


class KycResult(BaseModel):
    name: str
    country: str | None
    sanctions_hits: list[SanctionsHit]
    pep: bool | None = None
    adverse_media: list[str] = Field(default_factory=list)
    risk_rating: str = Field(description="bajo | medio | alto")
    rationale: list[str]
    requires_human_review: bool
