"""Proveedores de modelo con una interfaz común.

Todos exponen:
  generate_text(system, user, model_id=None, max_tokens=4096) -> str
  generate_json(system, user, schema, model_id=None, max_tokens=4096) -> instancia de schema

generate_json valida la salida contra el modelo Pydantic y, si falla, reintenta una vez
enviando el error de validación al modelo. Si vuelve a fallar, lanza StructuredOutputError.
"""

from __future__ import annotations

from .base import LLMProvider, StructuredOutputError
from .fake import FakeProvider


def get_provider(cloud: str | None = None) -> LLMProvider:
    from ..config import get_settings

    settings = get_settings()
    cloud = (cloud or settings.cloud).lower()
    if cloud == "aws":
        from .bedrock import BedrockProvider

        return BedrockProvider(settings)
    if cloud == "gcp":
        from .gemini import GeminiProvider

        return GeminiProvider(settings)
    if cloud == "azure":
        from .foundry import FoundryProvider

        return FoundryProvider(settings)
    if cloud == "local":
        return FakeProvider()
    raise ValueError(f"AGENT_CLOUD no soportado: {cloud}")


__all__ = ["LLMProvider", "StructuredOutputError", "FakeProvider", "get_provider"]
