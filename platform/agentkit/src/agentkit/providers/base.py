from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from typing import TypeVar

from pydantic import BaseModel, ValidationError

T = TypeVar("T", bound=BaseModel)


class StructuredOutputError(RuntimeError):
    """El modelo no produjo una salida válida contra el esquema tras el reintento."""


def extract_json(text: str) -> str:
    """Extrae el primer objeto JSON de un texto (tolera bloques ```json)."""
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.S)
    if fenced:
        return fenced.group(1)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise StructuredOutputError("La respuesta no contiene un objeto JSON.")
    return text[start : end + 1]


class LLMProvider(ABC):
    """Interfaz común de proveedores de modelo."""

    name: str = "base"

    @abstractmethod
    def generate_text(self, system: str, user: str, model_id: str | None = None, max_tokens: int = 4096) -> str: ...

    @abstractmethod
    def _generate_json_raw(
        self, system: str, user: str, schema: type[BaseModel], model_id: str | None, max_tokens: int
    ) -> str:
        """Devuelve el JSON crudo producido por el modelo para el esquema dado."""

    def generate_json(
        self,
        system: str,
        user: str,
        schema: type[T],
        model_id: str | None = None,
        max_tokens: int = 4096,
    ) -> T:
        raw = self._generate_json_raw(system, user, schema, model_id, max_tokens)
        try:
            return schema.model_validate_json(extract_json(raw))
        except (ValidationError, StructuredOutputError, json.JSONDecodeError) as first_error:
            retry_user = (
                f"{user}\n\nTu respuesta anterior no cumplió el esquema. Error:\n{first_error}\n"
                "Devuelve solo el objeto JSON corregido."
            )
            raw = self._generate_json_raw(system, retry_user, schema, model_id, max_tokens)
            try:
                return schema.model_validate_json(extract_json(raw))
            except (ValidationError, StructuredOutputError, json.JSONDecodeError) as second_error:
                raise StructuredOutputError(str(second_error)) from second_error
