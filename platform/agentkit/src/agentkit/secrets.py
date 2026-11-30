"""Secretos de integraciones (tokens de CRM, llaves de proveedores de datos) desde el almacén de cada nube.

get_secret("CRM_TOKEN") resuelve, en orden:
  1. La variable CRM_TOKEN (solo desarrollo local; nunca en la nube).
  2. CRM_TOKEN_SECRET_ID, según AGENT_CLOUD:
     aws   -> ARN o nombre en AWS Secrets Manager (cifrado con la llave KMS del caso)
     gcp   -> projects/<p>/secrets/<s> o solo <s> (usa GOOGLE_CLOUD_PROJECT); versión latest
     azure -> nombre del secreto en el Key Vault del caso (KEY_VAULT_URI)
El agente lee el secreto con su propia identidad (rol, cuenta de servicio o identidad administrada); la
infraestructura del caso le da acceso solo a sus secretos. El valor se guarda en memoria del proceso 5 minutos.
Si el secreto es JSON y se pide `key`, devuelve ese campo.
"""

from __future__ import annotations

import json
import os
import time

_cache: dict[str, tuple[float, str]] = {}
TTL = 300


class SecretNotConfigured(RuntimeError):
    pass


def _fetch(secret_id: str, cloud: str) -> str:
    if cloud == "aws":
        import boto3

        return boto3.client("secretsmanager").get_secret_value(SecretId=secret_id)["SecretString"]
    if cloud == "gcp":
        from google.cloud import secretmanager

        name = secret_id if secret_id.startswith("projects/") else f"projects/{os.environ['GOOGLE_CLOUD_PROJECT']}/secrets/{secret_id}"
        if "/versions/" not in name:
            name += "/versions/latest"
        return secretmanager.SecretManagerServiceClient().access_secret_version(name=name).payload.data.decode()
    if cloud == "azure":
        from azure.identity import DefaultAzureCredential
        from azure.keyvault.secrets import SecretClient

        return SecretClient(os.environ["KEY_VAULT_URI"], DefaultAzureCredential()).get_secret(secret_id).value
    raise SecretNotConfigured(f"sin almacén de secretos para AGENT_CLOUD={cloud}")


def get_secret(name: str, key: str | None = None, required: bool = True) -> str | None:
    value = os.getenv(name)
    if not value:
        secret_id = os.getenv(f"{name}_SECRET_ID")
        if not secret_id:
            if required:
                raise SecretNotConfigured(f"configure {name}_SECRET_ID (o {name} solo en desarrollo local)")
            return None
        hit = _cache.get(secret_id)
        if hit and time.monotonic() - hit[0] < TTL:
            value = hit[1]
        else:
            value = _fetch(secret_id, os.getenv("AGENT_CLOUD", "local"))
            _cache[secret_id] = (time.monotonic(), value)
    if key:
        try:
            return json.loads(value)[key]
        except (ValueError, KeyError) as e:
            raise SecretNotConfigured(f"el secreto {name} no tiene el campo {key}") from e
    return value
