"""Gateway del asistente de ventas: API para Teams, Copilot Studio o la web, con la identidad de cada persona.

El cliente pide a Microsoft Entra ID un token para el recurso de Snowflake (Application ID URI del recurso, alcance
session:role-any) y lo envía en Authorization. El gateway valida firma, emisor, audiencia, inquilino, vencimiento y
alcance, y reenvía el mismo token a Cortex Agents (External OAuth). Snowflake vuelve a validarlo, encuentra el usuario
por LOGIN_NAME = upn y aplica su rol, el acceso por territorio y el enmascaramiento. El gateway no guarda secretos de
Snowflake ni el token: no lo escribe en registros, auditoría ni errores.

Rutas:
  POST /api/ask              {"question"}                              respuesta, SQL, tablas, citas, verificación, tarjeta
  POST /api/feedback         {"request_id", "correct", "comment", "expected"}
  POST /api/share            {"request_id", "channel"}                propuesta para compartir en Teams (solo verificadas)
  POST /api/share/confirm    {"proposal_id"}                          publica en el canal
  POST /api/share/cancel     {"proposal_id"}
  POST /api/card-action      Action.Execute de las tarjetas (verbos feedback, share, share_confirm, share_cancel)
  GET  /api/weekly           último resumen semanal del supervisor que llama
  GET  /healthz
Variables: ENTRA_TENANT_ID, ENTRA_AUDIENCE (Application ID URI del recurso de Snowflake), SNOWFLAKE_SCOPE,
SNOWFLAKE_ACCOUNT_URL, ALLOWED_ORIGINS, TEAMS_WEBHOOKS_SECRET_ID. Sin SNOWFLAKE_ACCOUNT_URL (solo local) usa la cuenta
simulada con el upn del token.

- AWS Lambda (URL de función): snow_agent.serve.lambda_handler
- Cloud Run y Container Apps: gunicorn "snow_agent.serve:create_flask_app()" -b 0.0.0.0:8080
"""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path

from agentkit import auth
from agentkit.auth import AuthError

from . import app, snowflake

MAX_BODY = 64 * 1024
ROUTES = {("POST", "/api/ask"), ("POST", "/api/feedback"), ("POST", "/api/share"), ("POST", "/api/share/confirm"), ("POST", "/api/share/cancel"),
          ("POST", "/api/card-action"), ("GET", "/api/weekly")}


def identity(header: str | None) -> dict:
    """Token de Entra ID para el recurso de Snowflake, con el alcance configurado y el claim upn (lo usa Snowflake)."""
    ident = auth.verify_oidc(header, auth.entra_from_env())
    scope = os.environ.get("SNOWFLAKE_SCOPE", "session:role-any").lower()
    scopes = str(ident.claims.get("scp", "")).lower().split()
    if scope not in scopes:
        raise AuthError("el token no trae el alcance de Snowflake configurado")
    upn = ident.claims.get("upn")
    if not upn:
        raise AuthError("el token no trae upn (Snowflake lo usa para encontrar al usuario)")
    return {"oid": ident.subject, "user": str(upn).lower(), "token": auth.bearer(header)}


def client_for(ident: dict):
    if app.snowflake_live():
        return snowflake.CortexClient(os.environ["SNOWFLAKE_ACCOUNT_URL"], ident["token"])
    from datetime import date

    as_of = os.environ.get("SNOW_AS_OF")
    return snowflake.FakeSnowflake(Path(os.environ.get("SNOW_SAMPLE_ROOT", app.SAMPLE)), ident["user"], date.fromisoformat(as_of) if as_of else None)


def _cors(origin: str | None) -> dict:
    allowed = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]
    if origin and origin in allowed:
        return {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Headers": "Authorization, Content-Type",
                "Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Vary": "Origin"}
    return {}


def _json(status: int, obj, cors: dict) -> tuple[int, dict, bytes]:
    return status, {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", **cors}, json.dumps(obj, ensure_ascii=False, default=str).encode()


def _card_action(data: dict, ident: dict, store) -> dict:
    action = data.get("action") if isinstance(data.get("action"), dict) else data
    verb, d = action.get("verb", ""), action.get("data") or {}
    if verb == "feedback":
        return app.feedback(str(d.get("request_id", "")), bool(d.get("correct")), str(d.get("comment", "")), str(d.get("expected", "")), ident, store)
    if verb == "share":
        return app.propose_share(str(d.get("request_id", "")), str(d.get("channel", "")), ident, store)
    if verb == "share_confirm":
        return app.confirm_share(str(d.get("proposal_id", "")), ident, store)
    if verb == "share_cancel":
        return app.cancel_share(str(d.get("proposal_id", "")), ident, store)
    raise ValueError("acción desconocida")


def dispatch(method: str, path: str, headers: dict, body: bytes, store=None, post=None) -> tuple[int, dict, bytes]:
    from agentkit.storage import get_store

    store = store or get_store()
    h = {k.lower(): v for k, v in headers.items()}
    cors = _cors(h.get("origin"))
    if method == "OPTIONS":
        return 204, cors, b""
    if method == "GET" and path == "/healthz":
        return _json(200, {"status": "ok"}, {})
    if (method, path) not in ROUTES:
        return _json(404, {"error": "no encontrado"}, cors)
    if len(body or b"") > MAX_BODY:
        return _json(413, {"error": "solicitud demasiado grande"}, cors)
    try:
        ident = identity(h.get("authorization"))
    except AuthError as e:
        return _json(401, {"error": str(e)}, cors)
    try:
        data = json.loads(body or b"{}") if method == "POST" else {}
        if not isinstance(data, dict):
            raise ValueError("cuerpo inválido")
        if path == "/api/ask":
            out = app.ask(str(data.get("question", "")), client_for(ident), ident, store)
        elif path == "/api/feedback":
            out = app.feedback(str(data.get("request_id", "")), bool(data.get("correct")), str(data.get("comment", "")), str(data.get("expected", "")), ident, store)
        elif path == "/api/share":
            out = app.propose_share(str(data.get("request_id", "")), str(data.get("channel", "")), ident, store)
        elif path == "/api/share/confirm":
            out = app.confirm_share(str(data.get("proposal_id", "")), ident, store, post)
        elif path == "/api/share/cancel":
            out = app.cancel_share(str(data.get("proposal_id", "")), ident, store)
        elif path == "/api/card-action":
            out = _card_action(data, ident, store)
        else:
            out = app.weekly_for(ident["user"], store) or {"mensaje": "no hay resumen semanal para usted (solo supervisores de zona)"}
        return _json(200, out, cors)
    except snowflake.AuthRejected as e:
        return _json(401, {"error": str(e)}, cors)
    except snowflake.AccessDenied as e:
        return _json(403, {"error": str(e)}, cors)
    except snowflake.Busy as e:
        return _json(503, {"error": str(e)}, cors)
    except PermissionError as e:
        return _json(403, {"error": str(e)}, cors)
    except (ValueError, KeyError) as e:
        return _json(400, {"error": str(e)}, cors)
    except snowflake.SnowflakeError as e:
        return _json(502, {"error": str(e)}, cors)


def lambda_handler(event, context):
    """Evento de URL de función de Lambda (formato 2.0)."""
    http = event.get("requestContext", {}).get("http", {})
    body = event.get("body") or ""
    raw = base64.b64decode(body) if event.get("isBase64Encoded") else body.encode()
    status, headers, data = dispatch(http.get("method", "GET"), event.get("rawPath", "/"), event.get("headers") or {}, raw)
    return {"statusCode": status, "headers": headers, "body": data.decode()}


def create_flask_app():
    from flask import Flask, Response, request

    flask_app = Flask(__name__)
    flask_app.config["MAX_CONTENT_LENGTH"] = MAX_BODY

    @flask_app.route("/<path:path>", methods=["GET", "POST", "OPTIONS"])
    def any_route(path):
        status, headers, data = dispatch(request.method, "/" + path, dict(request.headers), request.get_data())
        return Response(data, status=status, headers=headers)

    return flask_app
