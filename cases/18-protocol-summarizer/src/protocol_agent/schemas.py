"""Esquemas del caso 18."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from agentkit.citations import Citation


class Field_(BaseModel):
    value: str
    citation: Citation


class Synopsis(BaseModel):
    title: str
    phase: Field_
    sponsor: Field_
    design: Field_
    primary_objective: Field_
    primary_endpoint: Field_
    sample_size: Field_
    duration: Field_


class Rule(BaseModel):
    """Traducción estructurada de un criterio para la precalificación (la evalúa el código, nunca el modelo)."""
    type: Literal["age", "sex", "condition_present", "condition_absent", "lab_range", "medication_present", "medication_recent", "manual"]
    codes: list[str] = Field(default_factory=list, description="CIE-10 (prefijos) para condiciones")
    loinc: str = ""
    min: float | None = None
    max: float | None = None
    unit: str = ""
    drugs: list[str] = Field(default_factory=list, description="Principios activos en minúsculas")
    days: int | None = None
    sex: str = ""


class Criterion(BaseModel):
    id: str = Field(description="I1, I2... para inclusión; E1, E2... para exclusión, tal como en el protocolo")
    kind: Literal["inclusion", "exclusion"]
    text: str = Field(description="Criterio atómico, fiel al protocolo")
    rule: Rule
    citation: Citation


class Visit(BaseModel):
    visit_id: str
    name: str
    day: int
    window_minus: int = Field(description="Días permitidos antes del día objetivo (número positivo)")
    window_plus: int = Field(description="Días permitidos después del día objetivo")
    procedures: list[str]
    citation: Citation


class Dosing(BaseModel):
    arm: str
    drug: str
    dose: str
    route: str
    frequency: str
    adjustments: str = ""
    citation: Citation


class ConMed(BaseModel):
    status: Literal["prohibida", "permitida"]
    description: str
    citation: Citation


class ProtocolSpec(BaseModel):
    synopsis: Synopsis
    criteria: list[Criterion]
    visits: list[Visit]
    dosing: list[Dosing]
    concomitant: list[ConMed]


class ChangeImpact(BaseModel):
    change_id: str
    explanation: str = Field(description="Qué cambió y por qué importa, en una o dos oraciones")
    roles: list[str] = Field(description="Roles afectados: coordinador, investigador, farmacia, laboratorio")
    action: str = Field(description="Acción concreta para el sitio")


class AmendmentImpact(BaseModel):
    summary: str
    impacts: list[ChangeImpact]


class Answer(BaseModel):
    answerable: bool = Field(description="False si el protocolo no responde la pregunta")
    answer: str
    citations: list[Citation] = Field(default_factory=list)
