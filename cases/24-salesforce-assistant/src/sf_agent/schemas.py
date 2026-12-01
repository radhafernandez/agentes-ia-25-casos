"""Salidas estructuradas del modelo."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ProposedChange(BaseModel):
    field: str = Field(description="Nombre API del campo de Opportunity")
    value: str | float | None = Field(description="Valor nuevo; fechas AAAA-MM-DD; montos como número")
    evidence: str = Field(description="Frase copiada literalmente de la nota que justifica el cambio")


class ProposedTask(BaseModel):
    subject: str
    due_date: str = Field(description="AAAA-MM-DD")
    evidence: str = Field(description="Frase literal de la nota")


class CallUpdate(BaseModel):
    summary: str = Field(description="Resumen de la llamada en 3 a 5 oraciones")
    changes: list[ProposedChange]
    tasks: list[ProposedTask] = Field(default_factory=list)
    follow_up_subject: str = ""
    follow_up_body: str = Field("", description="Borrador de correo de seguimiento; no se envía")
    risks: list[str] = Field(default_factory=list)


class BriefItem(BaseModel):
    text: str
    records: list[str] = Field(description="Id de los registros que sostienen el punto")


class BriefSection(BaseModel):
    title: str
    items: list[BriefItem]


class Brief(BaseModel):
    summary: str
    sections: list[BriefSection]
    questions: list[str] = Field(default_factory=list, description="Preguntas para la reunión")


class Condition(BaseModel):
    field: str
    op: str
    value: str | float | bool | list[str] | None


class Aggregate(BaseModel):
    fn: str
    field: str = "Id"
    alias: str


class Order(BaseModel):
    field: str
    dir: str = "ASC"


class QueryPlan(BaseModel):
    object: str
    fields: list[str] = Field(default_factory=list)
    where: list[Condition] = Field(default_factory=list)
    group_by: list[str] = Field(default_factory=list)
    aggregates: list[Aggregate] = Field(default_factory=list)
    order_by: list[Order] = Field(default_factory=list)
    limit: int = 50


class Answer(BaseModel):
    text: str
    record_ids: list[str] = Field(default_factory=list)
