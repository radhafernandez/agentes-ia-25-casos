"""Gateway web del chatbot: API JSON y widget embebible.

Rutas: POST /api/chat, POST /api/csat, GET /widget (HTML), GET /healthz.
Identidad: si llega "Authorization: Bearer <JWT>", se verifica con JWT_SECRET (HS256) o con el JWKS del IdP (JWT_JWKS_URL,
RS256; con JWT_ISSUER se valida también el emisor) mediante agentkit.auth (docs/identidad.md), y customer_id sale de
la reclamación "sub". Sin token, el cliente es anónimo (solo centro de ayuda).

- AWS Lambda (URL de función): support_agent.serve.lambda_handler
- Cloud Run y Container Apps: gunicorn "support_agent.serve:create_flask_app()" -b 0.0.0.0:8080
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from agentkit import auth

WIDGET = (Path(__file__).parent / "widget.html").read_text(encoding="utf-8")


def load_secrets() -> None:
    """AWS: JWT_SECRET y BACKEND_API_KEY desde Secrets Manager (SUPPORT_SECRET_ARN) si no vienen como variables."""
    if os.getenv("SUPPORT_SECRET_ARN") and not os.getenv("JWT_SECRET"):
        import boto3

        val = json.loads(boto3.client("secretsmanager").get_secret_value(SecretId=os.environ["SUPPORT_SECRET_ARN"])["SecretString"])
        os.environ["JWT_SECRET"] = val.get("jwt_secret", "")
        if val.get("backend_api_key"):
            os.environ["BACKEND_API_KEY"] = val["backend_api_key"]


def customer_from_auth(header: str | None) -> str | None:
    """customer_id desde el JWT del sitio (agentkit.auth): JWKS del IdP (RS256/ES256) o HS256 con JWT_SECRET. Sin token: anónimo."""
    if not header or not header.lower().startswith("bearer "):
        return None
    audience = os.getenv("JWT_AUDIENCE", "")
    if os.getenv("JWT_JWKS_URL"):
        ident = auth.verify_oidc(header, auth.oidc_config(os.environ["JWT_JWKS_URL"], os.getenv("JWT_ISSUER", ""), audience))
    else:
        ident = auth.verify_hs256(header, os.getenv("JWT_SECRET", ""), audience or None)
    return str(ident.claims["sub"])


def _cors(origin: str | None) -> dict:
    allowed = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
    if origin and (origin in allowed or "*" in allowed):
        return {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Headers": "Content-Type, Authorization",
                "Access-Control-Allow-Methods": "POST, GET, OPTIONS", "Vary": "Origin"}
    return {}


def dispatch(method: str, path: str, headers: dict, body: bytes) -> tuple[int, dict, str]:
    from . import app

    h = {k.lower(): v for k, v in headers.items()}
    cors = _cors(h.get("origin"))
    if method == "OPTIONS":
        return 204, cors, ""
    if method == "GET" and path == "/healthz":
        return 200, {"Content-Type": "application/json"}, '{"status":"ok"}'
    if method == "GET" and path == "/widget":
        return 200, {"Content-Type": "text/html; charset=utf-8", "Content-Security-Policy": "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'"}, WIDGET
    if method != "POST" or path not in ("/api/chat", "/api/csat"):
        return 404, cors, '{"error":"no encontrado"}'
    try:
        customer = customer_from_auth(h.get("authorization"))
    except Exception:
        return 401, cors, '{"error":"token inválido"}'
    try:
        data = json.loads(body or b"{}")
        data["customer_id"] = customer  # nunca se acepta customer_id del cuerpo
        out = app.chat(data) if path == "/api/chat" else app.csat(data)
        return 200, {"Content-Type": "application/json", **cors}, json.dumps(out, ensure_ascii=False)
    except PermissionError:
        return 403, cors, '{"error":"sesión de otro cliente"}'
    except ValueError as e:
        return 400, cors, json.dumps({"error": str(e)}, ensure_ascii=False)


def lambda_handler(event, context):
    """Evento de URL de función de Lambda (formato 2.0)."""
    load_secrets()
    http = event.get("requestContext", {}).get("http", {})
    body = event.get("body") or ""
    raw = base64.b64decode(body) if event.get("isBase64Encoded") else body.encode()
    status, headers, text = dispatch(http.get("method", "GET"), event.get("rawPath", "/"), event.get("headers") or {}, raw)
    return {"statusCode": status, "headers": headers, "body": text}


def create_flask_app():
    from flask import Flask, Response, request

    flask_app = Flask(__name__)

    @flask_app.route("/<path:path>", methods=["GET", "POST", "OPTIONS"])
    def any_route(path):
        status, headers, text = dispatch(request.method, "/" + path, dict(request.headers), request.get_data())
        return Response(text, status=status, headers=headers)

    return flask_app
