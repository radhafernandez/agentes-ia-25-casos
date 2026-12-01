"""OAuth con Salesforce (External Client App).

Usuarios: Authorization Code con PKCE (S256). El gateway guarda el refresh token cifrado con la llave de la nube
(vault.py), ligado al usuario de Entra ID; los access tokens viven solo en memoria durante la solicitud.
Higiene programada: Client Credentials con un usuario de integración de solo lectura ("Run As" de la app).

Variables: SF_LOGIN_URL (https://<mi-dominio>.my.salesforce.com), SF_CLIENT_ID, SF_REDIRECT_URI,
SF_CLIENT_SECRET_ID (secreto opcional de la app de usuarios), SF_INTEGRATION_SECRET_ID (JSON {client_id, client_secret}).
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets as pysecrets
from urllib.parse import urlencode

from agentkit.secrets import get_secret

SCOPES = "api refresh_token"


def _login() -> str:
    url = os.environ["SF_LOGIN_URL"].rstrip("/")
    if not url.startswith("https://"):
        raise ValueError("SF_LOGIN_URL debe ser https (Mi dominio de Salesforce)")
    return url


def _http(client):
    import httpx

    return client or httpx.Client(timeout=30)


def pkce() -> tuple[str, str]:
    verifier = base64.urlsafe_b64encode(pysecrets.token_bytes(48)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def _redirect() -> str:
    uri = os.environ.get("SF_REDIRECT_URI", "")
    if not uri.startswith("https://") or not uri.endswith("/api/salesforce/callback"):
        raise ValueError("configure SF_REDIRECT_URI con <gateway_url>/api/salesforce/callback (la misma URL registrada en Salesforce)")
    return uri


def authorize_url(state: str, challenge: str) -> str:
    q = {"response_type": "code", "client_id": os.environ["SF_CLIENT_ID"], "redirect_uri": _redirect(), "scope": SCOPES,
         "state": state, "code_challenge": challenge, "code_challenge_method": "S256", "prompt": "login consent"}
    return f"{_login()}/services/oauth2/authorize?{urlencode(q)}"


def _token(data: dict, client=None) -> dict:
    secret = get_secret("SF_CLIENT_SECRET", required=False)
    if secret:
        data["client_secret"] = secret
    r = _http(client).post(f"{_login()}/services/oauth2/token", data=data, headers={"Accept": "application/json"})
    if r.status_code >= 400:
        err = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        raise PermissionError(f"Salesforce rechazó la autorización: {err.get('error', r.status_code)}")
    tok = r.json()
    if not tok.get("instance_url", "").startswith("https://"):
        raise PermissionError("respuesta de Salesforce sin instance_url https")
    return tok


def exchange_code(code: str, verifier: str, client=None) -> dict:
    return _token({"grant_type": "authorization_code", "code": code, "code_verifier": verifier, "client_id": os.environ["SF_CLIENT_ID"],
                   "redirect_uri": _redirect()}, client)


def user_id(tok: dict) -> str:
    """Id del usuario de Salesforce desde la URL de identidad de la respuesta de token (.../id/<org>/<usuario>).
    No requiere el alcance openid que exige /services/oauth2/userinfo."""
    from urllib.parse import urlparse

    from .salesforce import valid_id

    parts = urlparse(str(tok.get("id", ""))).path.strip("/").split("/")
    if len(parts) != 3 or parts[0] != "id" or not parts[2].startswith("005"):
        raise PermissionError("respuesta de Salesforce sin identidad de usuario")
    return valid_id(parts[2])


def refresh(refresh_token: str, client=None) -> dict:
    return _token({"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": os.environ["SF_CLIENT_ID"]}, client)


def integration_token(client=None) -> dict:
    """Usuario de integración (solo lectura) para la higiene programada."""
    c = json.loads(get_secret("SF_INTEGRATION"))
    r = _http(client).post(f"{_login()}/services/oauth2/token", data={"grant_type": "client_credentials", "client_id": c["client_id"],
                                                                      "client_secret": c["client_secret"]}, headers={"Accept": "application/json"})
    if r.status_code >= 400:
        raise PermissionError("el usuario de integración no pudo autenticarse (revise la External Client App y su usuario Run As)")
    return r.json()


def revoke(token: str, client=None) -> None:
    _http(client).post(f"{_login()}/services/oauth2/revoke", data={"token": token})
