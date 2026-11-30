"""Esquemas del brief y de las salidas del modelo de lenguaje."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Format = Literal["articulo", "newsletter", "comunicado", "ficha", "guion", "correo"]
Channel = Literal["linkedin", "x", "instagram", "email"]


class Brief(BaseModel):
    id: str
    topic: str = Field(min_length=10, max_length=300)
    format: Format = "articulo"
    audience: str = Field(min_length=3, max_length=300)
    goal: str = Field(min_length=3, max_length=300)
    length_words: int = Field(450, ge=100, le=3000)
    cta: str = ""
    required_sources: list[str] = []
    channels: list[Channel] = []
    domains: list[str] = []
    requested_by: str = ""

    @field_validator("id")
    @classmethod
    def _id(cls, v: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", v):
            raise ValueError("id inválido")
        return v


class Point(BaseModel):
    text: str
    source_ids: list[str] = []


class Section(BaseModel):
    heading: str
    points: list[Point]


class Outline(BaseModel):
    title: str
    angle: str = Field(description="Ángulo editorial en una frase")
    sections: list[Section]


class Draft(BaseModel):
    title: str
    body_markdown: str = Field(description="Cuerpo en Markdown; cada afirmación con dato lleva su marca [S#]")


class ClaimVerdict(BaseModel):
    index: int
    supported: bool
    quote: str = Field("", description="Frase textual de la fuente que respalda la afirmación")
    reason: str = ""


class ClaimReview(BaseModel):
    verdicts: list[ClaimVerdict]


class ChannelSet(BaseModel):
    linkedin: str = ""
    x_thread: list[str] = []
    instagram: str = ""
    email_subject: str = ""
    email_preheader: str = ""
    email_body: str = ""
