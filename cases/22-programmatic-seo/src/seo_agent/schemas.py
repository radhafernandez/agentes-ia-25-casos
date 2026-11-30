"""Salidas del modelo de lenguaje: agrupación de intenciones y bloques de texto por página."""

from __future__ import annotations

from pydantic import BaseModel, Field


class IntentCluster(BaseModel):
    name: str
    queries: list[str]
    page_type_idea: str = Field(description="Tipo de página que respondería estas búsquedas")
    data_needed: str = Field(description="Datos propios que harían única cada página de ese tipo")


class IntentClusters(BaseModel):
    clusters: list[IntentCluster]


class PageBlocks(BaseModel):
    intro: str = Field(description="Introducción de la página, solo con los datos entregados")
    market_summary: str = Field(description="Resumen del mercado de la combinación, solo con los datos entregados")
