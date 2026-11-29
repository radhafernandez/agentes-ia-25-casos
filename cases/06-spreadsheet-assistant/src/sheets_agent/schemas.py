"""Esquemas del caso 6: perfil de datos, plan de análisis en un lenguaje restringido, fórmulas y respuesta."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Agg = Literal["sum", "mean", "median", "min", "max", "count", "nunique"]


class ColumnProfile(BaseModel):
    name: str
    dtype: str
    nulls: int
    unique: int
    sample: list[str]
    min: str | None = None
    max: str | None = None


class SheetProfile(BaseModel):
    sheet: str
    rows: int
    columns: list[ColumnProfile]
    issues: list[str] = Field(default_factory=list)


class Aggregation(BaseModel):
    column: str
    func: Agg
    alias: str


class Step(BaseModel):
    """Un paso del plan. Solo se usan los campos del 'op' elegido."""

    op: Literal["load", "filter", "compute", "clean", "group", "sort", "select", "dedupe", "pivot", "join", "limit"]
    sheet: str | None = Field(None, description="load/join: hoja de origen")
    expr: str | None = Field(None, description="filter/compute: expresión restringida, ej. col('cantidad') * col('precio_unitario')")
    name: str | None = Field(None, description="compute: nombre de la nueva columna")
    column: str | None = Field(None, description="clean: columna")
    action: Literal["trim", "to_number", "to_date", "upper", "lower", "fill_null"] | None = None
    value: str | None = Field(None, description="clean fill_null: valor de reemplazo")
    by: list[str] = Field(default_factory=list, description="group/sort/dedupe: columnas")
    aggs: list[Aggregation] = Field(default_factory=list)
    ascending: bool = True
    columns: list[str] = Field(default_factory=list, description="select: columnas; pivot: columna de encabezados en columns[0]")
    index: list[str] = Field(default_factory=list, description="pivot: filas")
    values: str | None = Field(None, description="pivot: columna de valores")
    func: Agg | None = Field(None, description="pivot: agregación")
    on: list[str] = Field(default_factory=list, description="join: columnas clave")
    how: Literal["left", "inner"] = "left"
    n: int | None = Field(None, description="limit: filas")


class Chart(BaseModel):
    type: Literal["bar", "line", "pie"]
    x: str
    y: list[str]
    title: str


class Plan(BaseModel):
    steps: list[Step]
    output_name: str = Field(description="Nombre corto de la hoja de resultado (máx. 28 caracteres)")
    chart: Chart | None = None
    assumptions: list[str] = Field(default_factory=list, description="Supuestos tomados ante ambigüedad")


class Answer(BaseModel):
    answer: str = Field(description="Respuesta en español; cada cifra debe salir de la tabla de resultado")
    caveats: list[str] = Field(default_factory=list)


class Formula(BaseModel):
    formula: str = Field(description="Fórmula de Excel que empieza con =")
    target_cell: str = Field(description="Celda destino, ej. H2")
    fill_down: bool = Field(False, description="Copiar hacia abajo hasta la última fila con datos")
    explanation: str
