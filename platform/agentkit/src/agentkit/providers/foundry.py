"""Proveedor Microsoft Foundry.

Usa el cliente OpenAI que entrega el proyecto de Foundry (Responses API) con
autenticación Entra ID (DefaultAzureCredential: identidad administrada en Azure,
az login en desarrollo). AGENT_MODEL_ID es el nombre de la implementación del modelo
en el proyecto, no el nombre comercial del modelo.
"""

from __future__ import annotations

from pydantic import BaseModel

from ..config import Settings
from .base import LLMProvider


class FoundryProvider(LLMProvider):
    name = "foundry"

    def __init__(self, settings: Settings, client=None):
        settings.require("model_id", "foundry_endpoint")
        self.settings = settings
        if client is None:
            from azure.ai.projects import AIProjectClient
            from azure.identity import DefaultAzureCredential

            project = AIProjectClient(endpoint=settings.foundry_endpoint, credential=DefaultAzureCredential())
            client = project.get_openai_client()
        self.client = client

    def generate_text(self, system: str, user: str, model_id: str | None = None, max_tokens: int = 4096) -> str:
        response = self.client.responses.create(
            model=model_id or self.settings.model_id,
            instructions=system,
            input=user,
            max_output_tokens=max_tokens,
        )
        return response.output_text

    def _generate_json_raw(self, system, user, schema: type[BaseModel], model_id, max_tokens) -> str:
        response = self.client.responses.create(
            model=model_id or self.settings.model_id,
            instructions=system,
            input=user,
            max_output_tokens=max_tokens,
            text={
                "format": {
                    "type": "json_schema",
                    "name": schema.__name__[:64],
                    "schema": schema.model_json_schema(),
                    "strict": False,
                }
            },
        )
        return response.output_text
