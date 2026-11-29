"""Esquemas del caso 14: catálogo de la base, propuesta de SQL, respuesta y sugerencias de rendimiento."""

from __future__ import annotations

from pydantic import BaseModel, Field


class Column(BaseModel):
    name: str
    type: str
    comment: str = ""
    pii: bool = False


class ForeignKey(BaseModel):
    columns: list[str]
    ref_table: str  # esquema.tabla
    ref_columns: list[str]


class Table(BaseModel):
    schema_name: str
    name: str
    comment: str = ""
    columns: list[Column]
    primary_key: list[str] = Field(default_factory=list)
    foreign_keys: list[ForeignKey] = Field(default_factory=list)
    indexes: list[list[str]] = Field(default_factory=list, description="Columnas de cada índice, en orden")
    row_estimate: int = 0

    @property
    def fq(self) -> str:
        return f"{self.schema_name}.{self.name}"


class Catalog(BaseModel):
    database: str = ""
    tables: dict[str, Table] = Field(default_factory=dict)  # clave: esquema.tabla


class SqlProposal(BaseModel):
    needs_clarification: bool = Field(False, description="True si la pregunta es ambigua y no puede responderse con seguridad")
    clarification_question: str = Field("", description="Pregunta breve al usuario cuando needs_clarification es true")
    sql: str = Field("", description="Una sola sentencia SELECT de PostgreSQL con nombres esquema.tabla")
    explanation: str = Field("", description="Qué calcula la consulta, en una o dos oraciones")
    assumptions: list[str] = Field(default_factory=list, description="Supuestos tomados (periodo, estado de factura, definición de métrica)")


class Answer(BaseModel):
    text: str = Field(description="Respuesta en español para negocio, 2 a 4 oraciones, solo con cifras que aparezcan en el resultado")


class PlanExplanation(BaseModel):
    summary: str = Field(description="Qué hace el plan en lenguaje claro")
    concerns: list[str] = Field(default_factory=list, description="Pasos costosos observados en el plan")


class IndexSuggestion(BaseModel):
    table: str
    columns: list[str]
    reason: str
    source: str = Field(description="regla que la originó: seq_scan_filtro | fk_sin_indice")
    sql: str
