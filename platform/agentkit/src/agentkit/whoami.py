"""Identidad de la nube de quien ejecuta un script (aprobaciones humanas fuera del agente).

Los pasos que deciden (publicar un modelo, aprobar o publicar contenido) no son herramientas del agente: los ejecuta
una persona con su sesión de la nube (IAM Identity Center, Workforce Identity Federation o Entra ID), y esa
identidad queda como aprobador. Así el modelo de lenguaje no puede aprobar y el aprobador no es un dato declarado.
"""

from __future__ import annotations

import base64
import json
import os
import subprocess


def cloud_principal(cloud: str | None = None) -> str:
    cloud = cloud or os.getenv("AGENT_CLOUD", "local")
    if cloud == "aws":
        import boto3

        return boto3.client("sts").get_caller_identity()["Arn"]
    if cloud == "gcp":
        import google.auth
        from google.auth.transport.requests import Request

        creds, _ = google.auth.default()
        creds.refresh(Request())
        email = getattr(creds, "service_account_email", None)
        if email and email != "default":
            return email
        # usuario de Google o federado: la cuenta activa de gcloud (principal://... con Workforce Identity Federation)
        return subprocess.run(["gcloud", "config", "get-value", "account"], capture_output=True, text=True, check=True).stdout.strip()
    if cloud == "azure":
        from azure.identity import DefaultAzureCredential

        tok = DefaultAzureCredential().get_token("https://storage.azure.com/.default").token
        claims = json.loads(base64.urlsafe_b64decode(tok.split(".")[1] + "=="))
        return claims.get("upn") or claims.get("preferred_username") or claims.get("unique_name") or claims.get("oid")
    raise RuntimeError("sin identidad de nube en modo local: indique el aprobador explícitamente")


def approver(explicit: str | None = None) -> str:
    """En la nube, siempre la identidad real; en local (pruebas), el nombre indicado."""
    if os.getenv("AGENT_CLOUD", "local") == "local":
        if not explicit:
            raise RuntimeError("en modo local indique --approver")
        return explicit
    return cloud_principal()
