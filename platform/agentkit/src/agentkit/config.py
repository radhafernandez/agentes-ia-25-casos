"""Configuración por variables de entorno.

Variables comunes:
  AGENT_CLOUD            aws | gcp | azure | local (local usa el proveedor falso para pruebas)
  AGENT_MODEL_ID         identificador del modelo principal en la nube elegida
  AGENT_FAST_MODEL_ID    identificador del modelo rápido (clasificación, extracción simple)
  AGENT_ENV              dev | staging | prod

AWS:   AWS_REGION, AGENT_BUCKET, BEDROCK_GUARDRAIL_ID, BEDROCK_GUARDRAIL_VERSION
GCP:   GOOGLE_CLOUD_PROJECT, AGENT_MODEL_LOCATION (región de los modelos; "global" si el modelo solo está en el
       endpoint global), AGENT_BUCKET. En Agent Engine no se define GOOGLE_CLOUD_LOCATION: la plataforma la reserva.
Azure: FOUNDRY_PROJECT_ENDPOINT, AZURE_STORAGE_ACCOUNT_URL, AGENT_CONTAINER

Los identificadores de modelo no se fijan en el código: cambian con cada lanzamiento y
varían por región. Consulte el catálogo vigente con:
  AWS:   aws bedrock list-inference-profiles --region $AWS_REGION
  GCP:   consola de Agent Platform > Model Garden
  Azure: portal de Foundry > Modelos > Implementaciones (use el nombre de la implementación)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache


def _env(name: str, default: str | None = None) -> str | None:
    value = os.getenv(name)
    return value if value not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    cloud: str = field(default_factory=lambda: _env("AGENT_CLOUD", "local"))
    env: str = field(default_factory=lambda: _env("AGENT_ENV", "dev"))
    model_id: str | None = field(default_factory=lambda: _env("AGENT_MODEL_ID"))
    fast_model_id: str | None = field(default_factory=lambda: _env("AGENT_FAST_MODEL_ID"))
    # AWS
    aws_region: str | None = field(default_factory=lambda: _env("AWS_REGION"))
    guardrail_id: str | None = field(default_factory=lambda: _env("BEDROCK_GUARDRAIL_ID"))
    guardrail_version: str | None = field(default_factory=lambda: _env("BEDROCK_GUARDRAIL_VERSION"))
    # GCP
    gcp_project: str | None = field(default_factory=lambda: _env("GOOGLE_CLOUD_PROJECT"))
    gcp_location: str | None = field(default_factory=lambda: _env("AGENT_MODEL_LOCATION") or _env("GOOGLE_CLOUD_LOCATION", "us-central1"))
    # Azure
    foundry_endpoint: str | None = field(default_factory=lambda: _env("FOUNDRY_PROJECT_ENDPOINT"))
    azure_storage_url: str | None = field(default_factory=lambda: _env("AZURE_STORAGE_ACCOUNT_URL"))
    # Almacenamiento (bucket en AWS y GCP, contenedor en Azure)
    bucket: str | None = field(default_factory=lambda: _env("AGENT_BUCKET") or _env("AGENT_CONTAINER"))

    def require(self, *names: str) -> None:
        missing = [n for n in names if not getattr(self, n)]
        if missing:
            raise RuntimeError(
                "Faltan variables de configuración: " + ", ".join(missing)
                + ". Revise el archivo .env.example del caso."
            )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
