"""Esquemas del caso 17."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class Segment(BaseModel):
    idx: int
    speaker: Literal["medico", "paciente"]  # "paciente" incluye al acompañante (madre, padre, cuidador)
    start_s: float = 0.0
    end_s: float = 0.0
    text: str
    confidence: float = 1.0


class Consent(BaseModel):
    obtained: bool
    method: Literal["verbal_grabado", "escrito"]
    recorded_by: str
    at: str


class Encounter(BaseModel):
    encounter_id: str
    patient_id: str
    practitioner_id: str
    specialty: str
    date: str
    consent: Consent
    segments: list[Segment]


class Statement(BaseModel):
    text: str = Field(description="Una afirmación clínica breve")
    segments: list[int] = Field(default_factory=list, description="Índices de los segmentos de la transcripción que la respaldan")
    fhir_refs: list[str] = Field(default_factory=list, description="Recursos de la historia que la respaldan (antecedentes), por ejemplo Condition/x")


class MedicationOrder(BaseModel):
    name: str = Field(description="Principio activo")
    dose: str = Field(description="Dosis tal como la dijo el médico, por ejemplo 500 mg")
    route: str = ""
    frequency: str = ""
    duration: str = ""
    segments: list[int]


class OtherOrder(BaseModel):
    kind: Literal["laboratorio", "imagen", "referencia", "procedimiento"]
    description: str
    segments: list[int]


class Diagnosis(BaseModel):
    display: str
    icd10: str = Field(description="Código CIE-10 propuesto (lo confirma el médico o el codificador)")
    segments: list[int]


class SoapNote(BaseModel):
    subjective: list[Statement]
    objective: list[Statement]
    assessment: list[Statement]
    plan: list[Statement]
    medications: list[MedicationOrder] = Field(default_factory=list)
    orders: list[OtherOrder] = Field(default_factory=list)
    diagnoses: list[Diagnosis] = Field(default_factory=list)
    allergies_mentioned: list[Statement] = Field(default_factory=list, description="Alergias dichas en la consulta, con segmento")
    patient_summary: list[Statement] = Field(default_factory=list, description="Resumen para el paciente en lenguaje sencillo")


class Finding(BaseModel):
    severity: Literal["critico", "mayor", "menor"]
    rule: str
    message: str
    where: str = ""
