"""Formatos comunes: transcripción normalizada y salidas estructuradas del modelo."""

from __future__ import annotations

from pydantic import BaseModel, Field


class Segment(BaseModel):
    idx: int
    speaker: str = Field(description="Etiqueta de diarización (spk_0, spk_1, ...)")
    start_s: float
    end_s: float
    text: str


class Transcript(BaseModel):
    video_id: str
    provider: str
    language: str = "es-US"
    duration_s: float
    segments: list[Segment]
    vocabulary_fixes: dict[str, int] = Field(default_factory=dict)


# ------------------------------------------------------------------ modelo
class SpeakerGuess(BaseModel):
    label: str = Field(description="Etiqueta de diarización")
    name: str = Field(description="Nombre exacto de la lista de participantes")
    evidence_segment: int = Field(description="Segmento donde se presenta o la presentan")
    evidence_text: str = Field(description="Frase literal de ese segmento que lo demuestra")
    kind: str = Field(description="self si se presenta a sí misma; introduced si otra persona la presenta justo antes de que hable")


class SpeakerMap(BaseModel):
    speakers: list[SpeakerGuess]


class Chapter(BaseModel):
    start_segment: int
    title: str
    kind: str = Field(description="tema | demo | diapositivas | preguntas | cierre")


class Chapters(BaseModel):
    chapters: list[Chapter]


class Paragraph(BaseModel):
    text: str
    sources: list[int] = Field(description="Segmentos de la transcripción que sostienen el párrafo")


class Section(BaseModel):
    heading: str
    paragraphs: list[Paragraph]


class Quote(BaseModel):
    speaker: str = Field(description="Nombre del hablante")
    text: str = Field(description="Cita literal, copiada de la transcripción, sin cortes ni puntos suspensivos")
    segment: int = Field(description="Segmento donde empieza la cita")
    after_section: int = Field(description="Índice de la sección tras la cual va la cita (0 = primera)")


class Article(BaseModel):
    title: str
    meta_description: str
    slug: str
    thesis: str = Field(description="Idea central en una o dos oraciones")
    sections: list[Section]
    quotes: list[Quote]
    internal_links: list[str] = Field(default_factory=list, description="URL del catálogo de enlaces internos")
    tags: list[str] = Field(default_factory=list)


class ParagraphVerdict(BaseModel):
    section: int
    paragraph: int
    supported: bool
    reason: str = ""


class Verification(BaseModel):
    verdicts: list[ParagraphVerdict]


class Slide(BaseModel):
    title: str
    text: str


class Derivatives(BaseModel):
    newsletter_subject: str
    newsletter_preheader: str
    newsletter_body: str
    linkedin: str
    x_thread: list[str]
    instagram_slides: list[Slide]
    instagram_caption: str
    youtube_description: str = Field(description="Resumen para la descripción del video, sin capítulos (los agrega el código)")
