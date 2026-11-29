"""Proveedor Google: modelos Gemini y de terceros vía Agent Platform (Vertex AI), SDK google-genai.

Usa response_json_schema para salida estructurada nativa. Autenticación con
Application Default Credentials (gcloud auth application-default login o la cuenta de
servicio del runtime).
"""

from __future__ import annotations

from pydantic import BaseModel

from ..config import Settings
from .base import LLMProvider


class GeminiProvider(LLMProvider):
    name = "gemini"

    def __init__(self, settings: Settings, client=None):
        settings.require("model_id", "gcp_project", "gcp_location")
        self.settings = settings
        if client is None:
            from google import genai

            client = genai.Client(vertexai=True, project=settings.gcp_project, location=settings.gcp_location)
        self.client = client

    def generate_text(self, system: str, user: str, model_id: str | None = None, max_tokens: int = 4096) -> str:
        from google.genai import types

        response = self.client.models.generate_content(
            model=model_id or self.settings.model_id,
            contents=user,
            config=types.GenerateContentConfig(
                system_instruction=system, temperature=0.2, max_output_tokens=max_tokens
            ),
        )
        return response.text or ""

    def _generate_json_raw(self, system, user, schema: type[BaseModel], model_id, max_tokens) -> str:
        from google.genai import types

        response = self.client.models.generate_content(
            model=model_id or self.settings.model_id,
            contents=user,
            config=types.GenerateContentConfig(
                system_instruction=system,
                temperature=0,
                max_output_tokens=max_tokens,
                response_mime_type="application/json",
                response_json_schema=schema.model_json_schema(),
            ),
        )
        return response.text or ""
