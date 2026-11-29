"""Esquemas del caso 15."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from agentkit.citations import Citation


class Statement(BaseModel):
    text: str = Field(description="Una afirmación clínica en una oración")
    refs: list[str] = Field(default_factory=list, description="Referencias Tipo/id de la evidencia que la respalda, por ejemplo Observation/abc")


class Section(BaseModel):
    title: str = Field(description="Título exacto de la sección de la plantilla")
    statements: list[Statement] = Field(default_factory=list)


class ReportDraft(BaseModel):
    sections: list[Section]


class Finding(BaseModel):
    severity: Literal["critico", "mayor", "menor"]
    rule: str
    message: str
    section: str = ""


class LabResult(BaseModel):
    test: str = Field(description="Nombre del análisis tal como aparece")
    value: float
    unit: str = ""
    ref_low: float | None = None
    ref_high: float | None = None
    flag: str = Field("", description="H, L o vacío según el informe")
    citation: Citation = Field(description="Línea literal del informe que contiene el análisis y su valor")


class LabExtraction(BaseModel):
    lab_name: str = ""
    collected_date: str = Field(description="Fecha de toma de muestra AAAA-MM-DD")
    results: list[LabResult]
