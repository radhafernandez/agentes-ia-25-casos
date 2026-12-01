"""Salidas estructuradas del modelo del runtime (el agente de Snowflake responde con su propio formato)."""

from pydantic import BaseModel, Field


class Priority(BaseModel):
    cliente: str = Field(description="Nombre del cliente tal como aparece en las filas")
    accion: str = Field(max_length=300, description="Acción concreta para el supervisor esta semana")


class WeeklyNote(BaseModel):
    resumen: str = Field(max_length=900, description="Dos a cuatro oraciones; solo cifras de las filas")
    prioridades: list[Priority] = Field(default_factory=list, max_length=5)
