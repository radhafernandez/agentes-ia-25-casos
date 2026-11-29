"""Proveedor Amazon Bedrock (API Converse).

La salida estructurada se fuerza con una herramienta cuyo esquema de entrada es el esquema
Pydantic, y toolChoice obliga al modelo a llamarla. Es el patrón más fiable en Converse.
Si BEDROCK_GUARDRAIL_ID está configurado, cada llamada pasa por Bedrock Guardrails.
"""

from __future__ import annotations

import json

from pydantic import BaseModel

from ..config import Settings
from .base import LLMProvider, StructuredOutputError


class BedrockProvider(LLMProvider):
    name = "bedrock"

    def __init__(self, settings: Settings, client=None):
        settings.require("model_id", "aws_region")
        self.settings = settings
        if client is None:
            import boto3
            from botocore.config import Config

            client = boto3.client(
                "bedrock-runtime",
                region_name=settings.aws_region,
                config=Config(retries={"max_attempts": 6, "mode": "adaptive"}, read_timeout=300),
            )
        self.client = client

    def _guardrail(self) -> dict:
        if self.settings.guardrail_id:
            return {
                "guardrailConfig": {
                    "guardrailIdentifier": self.settings.guardrail_id,
                    "guardrailVersion": self.settings.guardrail_version or "DRAFT",
                }
            }
        return {}

    def generate_text(self, system: str, user: str, model_id: str | None = None, max_tokens: int = 4096) -> str:
        response = self.client.converse(
            modelId=model_id or self.settings.model_id,
            system=[{"text": system}],
            messages=[{"role": "user", "content": [{"text": user}]}],
            inferenceConfig={"maxTokens": max_tokens, "temperature": 0.2},
            **self._guardrail(),
        )
        blocks = response["output"]["message"]["content"]
        return "".join(b.get("text", "") for b in blocks)

    def _generate_json_raw(self, system, user, schema: type[BaseModel], model_id, max_tokens) -> str:
        tool_name = f"emit_{schema.__name__.lower()}"[:64]
        response = self.client.converse(
            modelId=model_id or self.settings.model_id,
            system=[{"text": system}],
            messages=[{"role": "user", "content": [{"text": user}]}],
            inferenceConfig={"maxTokens": max_tokens, "temperature": 0},
            toolConfig={
                "tools": [
                    {
                        "toolSpec": {
                            "name": tool_name,
                            "description": f"Devuelve el resultado con el esquema {schema.__name__}.",
                            "inputSchema": {"json": schema.model_json_schema()},
                        }
                    }
                ],
                "toolChoice": {"tool": {"name": tool_name}},
            },
            **self._guardrail(),
        )
        for block in response["output"]["message"]["content"]:
            if "toolUse" in block:
                return json.dumps(block["toolUse"]["input"])
        raise StructuredOutputError("Bedrock no devolvió la llamada a la herramienta de salida.")
