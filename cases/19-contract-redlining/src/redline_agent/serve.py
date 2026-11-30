"""Gateway del complemento de Word: API JSON y archivos estáticos del panel.

Rutas:
  POST /api/review     {"filename", "docx_b64", "counterparty", "amount", "contract_type"?, "team"?}
  POST /api/outcome    {"contract_id", "decisions": {"C1": "aceptado"}, "counterparty_response"?: {...}}
  GET  /addin/<archivo> panel del complemento (taskpane.html, taskpane.js, taskpane.css, icon-*.png)
  GET  /healthz

Identidad (obligatoria en /api/*): JWT de Microsoft Entra ID que el complemento obtiene con Office SSO
(Office.auth.getAccessToken). Se valida firma (JWKS público del inquilino), emisor, audiencia y vencimiento.
No hay secretos compartidos. El equipo sale de los roles de aplicación "Equipo.<equipo>" del token; un usuario
sin rol de equipo recibe 403. El cuerpo nunca decide el usuario ni el equipo (solo puede elegir entre sus roles).

Variables: ENTRA_TENANT_ID, ENTRA_AUDIENCE ("api://<host>/<client-id>,<client-id>": los tokens v1 traen el URI como
audiencia y los v2 el client-id; se aceptan ambos emisores), ALLOWED_ORIGINS,
GATEWAY_MAX_BYTES (10 MB por defecto; 4 MB en Lambda por el límite de 6 MB de la URL de función).

- AWS Lambda (URL de función): redline_agent.serve.lambda_handler
- Cloud Run y Container Apps: gunicorn "redline_agent.serve:create_flask_app()" -b 0.0.0.0:8080
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

ADDIN = Path(__file__).parent / "addin"
STATIC = {"taskpane.html": "text/html; charset=utf-8", "taskpane.js": "text/javascript; charset=utf-8",
          "taskpane.css": "text/css; charset=utf-8", "icon-32.png": "image/png", "icon-80.png": "image/png"}
CSP = ("default-src 'self'; script-src 'self' https://appsforoffice.microsoft.com; style-src 'self'; "
       "img-src 'self' data:; connect-src 'self'; frame-ancestors https://*.officeapps.live.com https://*.office.com "
       "https://*.microsoft365.com https://*.sharepoint.com 'self'")
TEAM_ROLE = "Equipo."


class AuthError(Exception):
    pass


class TooLarge(ValueError):
    pass


def max_bytes() -> int:
    return int(os.getenv("GATEWAY_MAX_BYTES", str(10 * 1024 * 1024)))


@lru_cache(maxsize=4)
def _jwks(url: str):
    import jwt

    return jwt.PyJWKClient(url, cache_keys=True, lifespan=3600)


def identity(header: str | None) -> dict:
    """Valida el token de Entra ID y devuelve usuario y equipos. Lanza AuthError si algo no cuadra."""
    if not header or not header.lower().startswith("bearer "):
        raise AuthError("falta el token")
    import jwt

    tenant = os.environ.get("ENTRA_TENANT_ID", "")
    audience = [a.strip() for a in os.environ.get("ENTRA_AUDIENCE", "").split(",") if a.strip()]
    if not tenant or not audience:
        raise AuthError("gateway sin ENTRA_TENANT_ID o ENTRA_AUDIENCE")
    token = header.split(" ", 1)[1]
    try:
        key = _jwks(f"https://login.microsoftonline.com/{tenant}/discovery/v2.0/keys").get_signing_key_from_jwt(token).key
        claims = jwt.decode(token, key, algorithms=["RS256"], audience=audience,
                            issuer=[f"https://login.microsoftonline.com/{tenant}/v2.0", f"https://sts.windows.net/{tenant}/"],
                            options={"require": ["exp", "iat", "aud", "iss"]}, leeway=60)
    except Exception as e:
        raise AuthError(f"token inválido: {type(e).__name__}") from e
    if claims.get("tid") and claims["tid"] != tenant:
        raise AuthError("token de otro inquilino")
    teams = sorted(r[len(TEAM_ROLE):] for r in claims.get("roles", []) if r.startswith(TEAM_ROLE))
    user = claims.get("preferred_username") or claims.get("upn") or claims.get("unique_name") or claims.get("oid") or claims.get("sub")
    return {"user": str(user), "oid": claims.get("oid"), "teams": teams}


def _pick_team(ident: dict, requested: str | None) -> str:
    if not ident["teams"]:
        raise PermissionError("el usuario no tiene un rol de equipo (Equipo.<equipo>) en la aplicación")
    if requested:
        if requested not in ident["teams"]:
            raise PermissionError("el usuario no pertenece a ese equipo")
        return requested
    if len(ident["teams"]) > 1:
        raise ValueError(f"indique el equipo: {', '.join(ident['teams'])}")
    return ident["teams"][0]


def _contract_id(filename: str) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", Path(filename or "contrato").stem).strip("-._")[:50] or "contrato"
    return f"{stem}-{datetime.now(UTC):%Y%m%d%H%M%S%f}"[:80]


def review(data: dict, ident: dict, store=None, llm=None) -> dict:
    from agentkit.storage import get_store

    from . import app

    store = store or get_store()
    team = _pick_team(ident, data.get("team"))
    try:
        raw = base64.b64decode(data.get("docx_b64") or "", validate=True)
    except (binascii.Error, ValueError) as e:
        raise ValueError("docx_b64 no es base64 válido") from e
    if not raw:
        raise ValueError("documento vacío")
    if len(raw) > max_bytes():
        raise TooLarge(f"el documento supera {max_bytes() / (1024 * 1024):.1f} MB")
    if not raw.startswith(b"PK"):
        raise ValueError("solo se aceptan documentos .docx")
    amount = data.get("amount")
    try:
        amount = float(amount) if amount not in (None, "") else None
    except (TypeError, ValueError) as e:
        raise ValueError("monto inválido") from e
    cid = _contract_id(data.get("filename", ""))
    meta = {"counterparty": str(data.get("counterparty") or "")[:200], "amount": amount, "team": team,
            "requested_by": ident["user"], "source": "word-addin", "filename": str(data.get("filename") or "")[:200]}
    store.put(f"contracts/inbox/{cid}.docx", raw, app.DOCX)
    store.put(f"contracts/inbox/{cid}.json", json.dumps(meta, ensure_ascii=False).encode(), "application/json")
    out = app.run_review({"contract_id": cid, "contract_type": data.get("contract_type") or None, "team": team, "user": ident["user"]}, store, llm)
    out["contract_id"] = cid
    if out.get("redline"):
        # out["redline"] es la URI (s3://, gs://, https://); se lee por clave, que es lo que entiende el almacenamiento
        out["redline_b64"] = base64.b64encode(store.get(f"contracts/reviews/{cid}/redline.docx")).decode()
    return out


def outcome(data: dict, ident: dict, store=None) -> dict:
    from agentkit.storage import get_store

    from . import app

    store = store or get_store()
    meta = json.loads(store.get(f"contracts/inbox/{app._id(data.get('contract_id', ''), 'contrato')}.json"))
    if meta.get("team") not in ident["teams"]:
        raise PermissionError("el contrato pertenece a otro equipo")
    return app.run_record_outcome({"contract_id": data["contract_id"], "decisions": data.get("decisions", {}),
                                   "counterparty_response": data.get("counterparty_response", {}),
                                   "team": meta["team"], "user": ident["user"]}, store)


def _cors(origin: str | None) -> dict:
    allowed = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
    if origin and origin in allowed:
        return {"Access-Control-Allow-Origin": origin, "Access-Control-Allow-Headers": "Content-Type, Authorization",
                "Access-Control-Allow-Methods": "POST, GET, OPTIONS", "Access-Control-Max-Age": "600", "Vary": "Origin"}
    return {}


def _json(status: int, obj, cors: dict) -> tuple[int, dict, bytes]:
    return status, {"Content-Type": "application/json", "Cache-Control": "no-store", **cors}, json.dumps(obj, ensure_ascii=False).encode()


def dispatch(method: str, path: str, headers: dict, body: bytes, store=None, llm=None) -> tuple[int, dict, bytes]:
    h = {k.lower(): v for k, v in headers.items()}
    cors = _cors(h.get("origin"))
    if method == "OPTIONS":
        return 204, cors, b""
    if method == "GET" and path == "/healthz":
        return _json(200, {"status": "ok"}, {})
    if method == "GET" and path.startswith("/addin/"):
        name = path[len("/addin/"):]
        if name not in STATIC or not (ADDIN / name).exists():
            return _json(404, {"error": "no encontrado"}, {})
        return 200, {"Content-Type": STATIC[name], "Content-Security-Policy": CSP, "X-Content-Type-Options": "nosniff",
                     "Cache-Control": "public, max-age=300"}, (ADDIN / name).read_bytes()
    if method != "POST" or path not in ("/api/review", "/api/outcome"):
        return _json(404, {"error": "no encontrado"}, cors)
    if len(body or b"") > max_bytes() * 4 // 3 + 64 * 1024:
        return _json(413, {"error": "solicitud demasiado grande"}, cors)
    try:
        ident = identity(h.get("authorization"))
    except AuthError as e:
        return _json(401, {"error": str(e)}, cors)
    try:
        data = json.loads(body or b"{}")
        if not isinstance(data, dict):
            raise ValueError("cuerpo inválido")
        out = review(data, ident, store, llm) if path == "/api/review" else outcome(data, ident, store)
        return _json(200, out, cors)
    except TooLarge as e:
        return _json(413, {"error": str(e)}, cors)
    except PermissionError as e:
        return _json(403, {"error": str(e)}, cors)
    except FileNotFoundError:
        return _json(404, {"error": "contrato no encontrado"}, cors)
    except (ValueError, KeyError) as e:
        return _json(400, {"error": str(e)}, cors)


def lambda_handler(event, context):
    """Evento de URL de función de Lambda (formato 2.0)."""
    http = event.get("requestContext", {}).get("http", {})
    body = event.get("body") or ""
    raw = base64.b64decode(body) if event.get("isBase64Encoded") else body.encode()
    status, headers, data = dispatch(http.get("method", "GET"), event.get("rawPath", "/"), event.get("headers") or {}, raw)
    if headers.get("Content-Type", "").startswith("image/"):
        return {"statusCode": status, "headers": headers, "body": base64.b64encode(data).decode(), "isBase64Encoded": True}
    return {"statusCode": status, "headers": headers, "body": data.decode()}


def create_flask_app():
    from flask import Flask, Response, request

    flask_app = Flask(__name__)
    flask_app.config["MAX_CONTENT_LENGTH"] = max_bytes() * 4 // 3 + 64 * 1024

    @flask_app.route("/<path:path>", methods=["GET", "POST", "OPTIONS"])
    def any_route(path):
        status, headers, data = dispatch(request.method, "/" + path, dict(request.headers), request.get_data())
        return Response(data, status=status, headers=headers)

    return flask_app
