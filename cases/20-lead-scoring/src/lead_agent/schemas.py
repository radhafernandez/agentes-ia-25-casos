"""Esquemas de salida del modelo de lenguaje. El modelo extrae y redacta; nunca puntúa ni asigna."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Timeline = Literal["inmediato", "trimestre", "semestre", "sin_fecha", "desconocido"]
Role = Literal["decisor", "influenciador", "usuario", "desconocido"]


class LeadSignals(BaseModel):
    """Señales del texto libre del prospecto. Cada señal positiva trae la frase textual que la respalda."""

    budget_mentioned: bool = False
    budget_amount: float | None = None
    budget_quote: str = ""
    timeline: Timeline = "desconocido"
    timeline_quote: str = ""
    decision_role: Role = "desconocido"
    role_quote: str = ""
    use_case: str = Field("", description="Proyecto o necesidad en una frase corta, en el idioma del prospecto")
    use_case_quote: str = ""
    competitor_mentioned: bool = False
    competitor_quote: str = ""


class Narrative(BaseModel):
    explanation: str = Field(description="Máximo 3 líneas para el vendedor: por qué esta puntuación, con los factores dados")
    first_message: str = Field("", description="Primer mensaje sugerido al prospecto; vacío si no corresponde")
