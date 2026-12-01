"""Gateway del asistente: API para Teams, Slack o la web, con la identidad de cada usuario.

Rutas (todas las /api/* exigen un token de Microsoft Entra ID, salvo el retorno de OAuth de Salesforce):
  POST /api/salesforce/connect      -> {"authorize_url"}: el usuario conecta su cuenta de Salesforce (OAuth con PKCE)
  GET  /api/salesforce/callback     retorno de Salesforce (state de un solo uso, 10 minutos, ligado al usuario de Entra ID)
  POST /api/salesforce/disconnect   revoca el token en Salesforce y lo borra de la bóveda
  GET  /api/me                      usuario de Salesforce conectado
  POST /api/brief                   {"account_id"}                       brief de cuenta (solo lectura)
  POST /api/post-call               {"opportunity_id", "notes"}         propuesta de actualización + tarjeta adaptativa
  POST /api/proposals/confirm       {"proposal_id", "fields": [...], "tasks": [0, 1]}
  POST /api/proposals/reject        {"proposal_id", "reason"}
  POST /api/card-action             acción de la tarjeta (Action.Execute: verb confirm o reject, entradas f_<campo>, t_<n>)
  POST /api/ask                     {"question"}                         preguntas del pipeline
  GET  /api/hygiene                 último reporte de higiene del gerente conectado
  GET  /healthz

Cada llamada a Salesforce usa el access token del usuario, obtenido en el momento con su refresh token (cifrado con la
llave de la nube, vault.py). Salesforce aplica sus permisos y reglas de compartición: el gateway no amplía nada.
Variables: ENTRA_TENANT_ID, ENTRA_AUDIENCE, ALLOWED_ORIGINS, SF_LOGIN_URL, SF_CLIENT_ID, SF_REDIRECT_URI,
TOKEN_KMS_KEY_ID | TOKEN_KMS_KEY | TOKEN_KEY_ID. Sin SF_LOGIN_URL (solo local) usa la org de ejemplo (sf/org.json).

- AWS Lambda (URL de función): sf_agent.serve.lambda_handler
- Cloud Run y Container Apps: gunicorn "sf_agent.serve:create_flask_app()" -b 0.0.0.0:8080
"""

from __future__ import annotations

import base64
import json
import os
import secrets as pysecrets
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs

from agentkit import auth
from agentkit.auth import AuthError

from . import app, oauth, salesforce, vault

MAX_BODY = 256 * 1024
HTML_OK = "<!DOCTYPE html><html lang='es'><meta charset='utf-8'><title>Salesforce conectado</title><p>Su cuenta de Salesforce quedó conectada. Puede cerrar esta ventana.</p></html>"
HTML_ERR = "<!DOCTYPE html><html lang='es'><meta charset='utf-8'><title>No se pudo conectar</title><p>No se pudo conectar Salesforce. Vuelva a intentarlo desde el asistente.</p></html>"


class NotConnected(PermissionError):
    pass


def identity(header: str | None) -> dict:
    ident = auth.verify_oidc(header, auth.entra_from_env())
    return {"oid": ident.subject, "user": ident.user}


def _live() -> bool:
    return app.salesforce_live()


def user_client(store, ident: dict):
    """(cliente de Salesforce con el token del usuario, me)."""
    rec = vault.load(store, ident["oid"])
    if not rec:
        raise NotConnected("conecte su cuenta de Salesforce (POST /api/salesforce/connect)")
    me = {"oid": ident["oid"], "sf_user_id": rec["sf_user_id"], "name": ident["user"]}
    if not _live():
        return salesforce.FakeOrg(json.loads(store.get("sf/org.json")), rec["sf_user_id"]), me
    try:
        tok = oauth.refresh(rec["refresh_token"])
    except PermissionError as e:
        vault.forget(store, ident["oid"])
        raise NotConnected("la conexión con Salesforce venció o fue revocada: vuelva a conectar") from e
    if tok.get("refresh_token") and tok["refresh_token"] != rec["refresh_token"]:  # rotación de refresh tokens
        vault.save(store, ident["oid"], tok["refresh_token"], tok["instance_url"], rec["sf_user_id"])
    return salesforce.RestClient(tok["instance_url"], tok["access_token"], app._cfg(store)["api_version"]), me


def _persist_fake(store, sf) -> None:
    if isinstance(sf, salesforce.FakeOrg) and sf.writes:
        store.put("sf/org.json", json.dumps(sf.data, ensure_ascii=False).encode(), "application/json")


def connect(ident: dict, store, data: dict | None = None) -> dict:
    live = _live()
    state = pysecrets.token_urlsafe(24)
    verifier, challenge = oauth.pkce()
    app._put(store, f"sf/oauth-state/{state}.json", {"oid": ident["oid"], "verifier": verifier, "exp": (datetime.now(UTC) + timedelta(minutes=10)).isoformat()})
    if not live:  # solo local: simula el retorno de Salesforce con un usuario de la org de ejemplo
        sf_user = salesforce.valid_id(str((data or {}).get("local_sf_user_id", "")))
        return {"authorize_url": f"/api/salesforce/callback?state={state}&code=local:{sf_user}"}
    return {"authorize_url": oauth.authorize_url(state, challenge)}


def callback(query: dict, store) -> bool:
    state, code = (query.get("state") or [""])[0], (query.get("code") or [""])[0]
    if not state or not code or not state.replace("-", "").replace("_", "").isalnum() or len(state) > 64:
        return False
    key = f"sf/oauth-state/{state}.json"
    st = app._get(store, key)
    if not st:
        return False
    store.delete(key)  # un solo uso
    if datetime.fromisoformat(st["exp"]) < datetime.now(UTC):
        return False
    if not _live():
        if not code.startswith("local:"):
            return False
        vault.save(store, st["oid"], "local", "https://local.invalid", salesforce.valid_id(code[6:]))
        app._audit(store, "conexion_salesforce", st["oid"], sf_user_id=code[6:])
        return True
    tok = oauth.exchange_code(code, st["verifier"])
    if not tok.get("refresh_token"):
        raise PermissionError("la app de Salesforce no entregó refresh token: agregue el alcance refresh_token")
    sf_user = oauth.user_id(tok)
    vault.save(store, st["oid"], tok["refresh_token"], tok["instance_url"], sf_user)
    app._audit(store, "conexion_salesforce", st["oid"], sf_user_id=sf_user)
    return True


def disconnect(ident: dict, store) -> dict:
    rec = vault.load(store, ident["oid"])
    if rec and _live():
        oauth.revoke(rec["refresh_token"])
    vault.forget(store, ident["oid"])
    app._audit(store, "desconexion_salesforce", ident["oid"])
    return {"connected": False}


def _card_inputs(data: dict) -> tuple[str, str, list[str], list[int]]:
    action = data.get("action") or {}
    verb, d = action.get("verb", ""), {**(action.get("data") or {}), **{k: v for k, v in data.items() if k != "action"}}
    fields = [k[2:] for k, v in d.items() if k.startswith("f_") and str(v).lower() == "true"]
    tasks = [int(k[2:]) for k, v in d.items() if k.startswith("t_") and k[2:].isdigit() and str(v).lower() == "true"]
    return verb, str(d.get("proposal_id", "")), fields, tasks


def _cors(origin: str | None) -> dict:
    allowed = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
    if origin and origin in allowed:
        return {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Headers": "Content-Type, Authorization",
                "Access-Control-Allow-Methods": "POST, GET, OPTIONS", "Access-Control-Max-Age": "600", "Vary": "Origin"}
    return {}


def _json(status: int, obj, cors: dict) -> tuple[int, dict, bytes]:
    return status, {"Content-Type": "application/json", "Cache-Control": "no-store", **cors}, json.dumps(obj, ensure_ascii=False, default=str).encode()


def _html(status: int, page: str) -> tuple[int, dict, bytes]:
    return status, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store", "Content-Security-Policy": "default-src 'none'",
                    "X-Content-Type-Options": "nosniff"}, page.encode()


ROUTES = {("POST", "/api/salesforce/connect"), ("POST", "/api/salesforce/disconnect"), ("GET", "/api/me"), ("POST", "/api/brief"), ("POST", "/api/post-call"),
          ("POST", "/api/proposals/confirm"), ("POST", "/api/proposals/reject"), ("POST", "/api/card-action"), ("POST", "/api/ask"), ("GET", "/api/hygiene")}


def dispatch(method: str, path: str, headers: dict, body: bytes, query: str = "", store=None, llm=None) -> tuple[int, dict, bytes]:
    from agentkit.storage import get_store

    store = store or get_store()
    h = {k.lower(): v for k, v in headers.items()}
    cors = _cors(h.get("origin"))
    if method == "OPTIONS":
        return 204, cors, b""
    if method == "GET" and path == "/healthz":
        return _json(200, {"status": "ok"}, {})
    if method == "GET" and path == "/api/salesforce/callback":
        try:
            return _html(200, HTML_OK) if callback(parse_qs(query), store) else _html(400, HTML_ERR)
        except Exception:
            return _html(400, HTML_ERR)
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
        if path == "/api/salesforce/connect":
            return _json(200, connect(ident, store, data), cors)
        if path == "/api/salesforce/disconnect":
            return _json(200, disconnect(ident, store), cors)
        if path == "/api/proposals/reject":
            return _json(200, app.reject(str(data.get("proposal_id", "")), str(data.get("reason", "")), {"oid": ident["oid"]}, store), cors)
        sf, me = user_client(store, ident)
        if path == "/api/me":
            out = {"connected": True, "salesforce": sf.get("User", me["sf_user_id"], ["Id", "Name", "Email"])}
        elif path == "/api/brief":
            out = app.brief(str(data.get("account_id", "")), sf, store, llm)
        elif path == "/api/post-call":
            notes = str(data.get("notes", ""))
            if not notes.strip():
                raise ValueError("notes vacío")
            out = app.post_call(str(data.get("opportunity_id", "")), notes, sf, me, store, llm)
        elif path == "/api/proposals/confirm":
            out = app.confirm(str(data.get("proposal_id", "")), [str(x) for x in data.get("fields", [])], [int(x) for x in data.get("tasks", [])], sf, me, store)
        elif path == "/api/card-action":
            verb, pid, fields, tasks = _card_inputs(data)
            if verb == "confirm":
                out = app.confirm(pid, fields, tasks, sf, me, store)
            elif verb == "reject":
                out = app.reject(pid, "descartada desde la tarjeta", me, store)
            else:
                raise ValueError("acción desconocida")
        elif path == "/api/ask":
            out = app.ask(str(data.get("question", ""))[:1000], sf, me, store, llm)
        else:
            out = app.hygiene_for(me["sf_user_id"], store) or {"mensaje": "no hay reportes de higiene para su equipo"}
        _persist_fake(store, sf)
        return _json(200, out, cors)
    except NotConnected as e:
        return _json(409, {"error": str(e), "connect": "/api/salesforce/connect"}, cors)
    except salesforce.Conflict as e:
        return _json(409, {"error": f"{e}: genere una nueva propuesta"}, cors)
    except salesforce.AccessDenied as e:
        return _json(403, {"error": str(e)}, cors)
    except salesforce.AuthExpired as e:
        return _json(409, {"error": str(e), "connect": "/api/salesforce/connect"}, cors)
    except PermissionError as e:
        return _json(403, {"error": str(e)}, cors)
    except (ValueError, KeyError, salesforce.SpecError) as e:
        return _json(400, {"error": str(e)}, cors)
    except salesforce.SalesforceError as e:
        return _json(502, {"error": str(e)}, cors)


def lambda_handler(event, context):
    """Evento de URL de función de Lambda (formato 2.0)."""
    http = event.get("requestContext", {}).get("http", {})
    body = event.get("body") or ""
    raw = base64.b64decode(body) if event.get("isBase64Encoded") else body.encode()
    status, headers, data = dispatch(http.get("method", "GET"), event.get("rawPath", "/"), event.get("headers") or {}, raw, event.get("rawQueryString", ""))
    return {"statusCode": status, "headers": headers, "body": data.decode()}


def create_flask_app():
    from flask import Flask, Response, request

    flask_app = Flask(__name__)
    flask_app.config["MAX_CONTENT_LENGTH"] = MAX_BODY

    @flask_app.route("/<path:path>", methods=["GET", "POST", "OPTIONS"])
    def any_route(path):
        status, headers, data = dispatch(request.method, "/" + path, dict(request.headers), request.get_data(), request.query_string.decode())
        return Response(data, status=status, headers=headers)

    return flask_app
