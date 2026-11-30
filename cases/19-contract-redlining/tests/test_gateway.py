"""Gateway del complemento de Word: autenticación Entra ID (firma, audiencia, emisor), equipos por rol, límites y estáticos."""

import base64
import io
import json
import time
import xml.etree.ElementTree as ET

import pytest
from docx import Document

from agentkit import auth
from agentkit.storage import LocalStore
from redline_agent import serve

from .conftest import make_llm

jwt = pytest.importorskip("jwt")
rsa = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.rsa")

TENANT = "11111111-2222-3333-4444-555555555555"
CLIENT = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
AUD = f"api://redline.example.com/{CLIENT}"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


class _Jwk:
    def __init__(self, key):
        self.key = key


class _Client:
    def get_signing_key_from_jwt(self, token):
        return _Jwk(KEY.public_key())


@pytest.fixture(autouse=True)
def entra(monkeypatch):
    monkeypatch.setenv("ENTRA_TENANT_ID", TENANT)
    monkeypatch.setenv("ENTRA_AUDIENCE", AUD)
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://redline.example.com")
    monkeypatch.setattr(auth, "_jwks", lambda url: _Client())


def token(roles=("Equipo.legal-compras",), aud=AUD, iss=None, key=KEY, exp=3600, tid=TENANT):
    now = int(time.time())
    claims = {"aud": aud, "iss": iss or f"https://login.microsoftonline.com/{TENANT}/v2.0", "iat": now, "nbf": now, "exp": now + exp,
              "tid": tid, "oid": "u-1", "preferred_username": "abogada@empresa.com", "roles": list(roles)}
    return "Bearer " + jwt.encode(claims, key, algorithm="RS256")


def call(store, path, body, auth=None, method="POST"):
    headers = {"Origin": "https://redline.example.com"}
    if auth:
        headers["Authorization"] = auth
    status, h, data = serve.dispatch(method, path, headers, json.dumps(body).encode(), store, make_llm())
    return status, h, json.loads(data) if h.get("Content-Type") == "application/json" and data else data


def body(store, **kw):
    raw = store.get("contracts/inbox/dpa-nubesalud.docx")
    return {"filename": "DPA NubeSalud v3.docx", "docx_b64": base64.b64encode(raw).decode(), "counterparty": "NubeSalud", "amount": 1200000, **kw}


@pytest.mark.parametrize("auth,why", [
    (None, "sin token"),
    ("Bearer abc", "token mal formado"),
])
def test_rejects_missing_or_malformed_token(store, auth, why):
    assert call(store, "/api/review", body(store), auth)[0] == 401, why


@pytest.mark.parametrize("kw", [
    {"aud": "api://otra-app"},
    {"iss": "https://login.microsoftonline.com/otro/v2.0"},
    {"key": OTHER},
    {"exp": -600},
])
def test_rejects_wrong_audience_issuer_signature_or_expired(store, kw):
    assert call(store, "/api/review", body(store), token(**kw))[0] == 401


def test_user_without_team_role_gets_403(store):
    assert call(store, "/api/review", body(store), token(roles=("Lector",)))[0] == 403


def test_team_must_be_one_of_the_users_roles(store):
    assert call(store, "/api/review", body(store, team="legal-ventas"), token())[0] == 403
    status, _, out = call(store, "/api/review", body(store), token(roles=("Equipo.legal-compras", "Equipo.legal-ventas")))
    assert status == 400 and "indique el equipo" in out["error"]


class UriStore(LocalStore):
    """Como S3, GCS o Blob: put devuelve una URI, no una ruta legible con get."""

    def put(self, key, data, content_type="application/octet-stream"):
        super().put(key, data, content_type)
        return f"s3://bucket-de-prueba/{key}"


def test_review_returns_redline_and_stores_metadata_from_token(store):
    store = UriStore(store.root)
    status, h, out = call(store, "/api/review", body(store), token())
    assert status == 200 and h["Access-Control-Allow-Origin"] == "https://redline.example.com"
    assert out["status"] == "escalado" and out["contract_type"] == "dpa"
    assert out["contract_id"].startswith("DPA-NubeSalud-v3-")
    red = Document(io.BytesIO(base64.b64decode(out["redline_b64"])))
    assert red.paragraphs
    meta = json.loads(store.get(f"contracts/inbox/{out['contract_id']}.json"))
    assert meta["team"] == "legal-compras" and meta["requested_by"] == "abogada@empresa.com"
    audit = [json.loads(store.get(k)) for k in store.list("contracts/audit/")]
    assert any(a["user"] == "abogada@empresa.com" and a["event"] == "revisar" for a in audit)


def test_outcome_enforces_team(store):
    _, _, out = call(store, "/api/review", body(store), token())
    rec = json.loads(store.get(f"contracts/reviews/{out['contract_id']}/review.json"))
    ch = next(e["change_id"] for c in rec["clauses"] for e in c["edits"] if e.get("change_id"))
    assert call(store, "/api/outcome", {"contract_id": out["contract_id"], "decisions": {ch: "aceptado"}}, token(roles=("Equipo.legal-ventas",)))[0] == 403
    status, _, res = call(store, "/api/outcome", {"contract_id": out["contract_id"], "decisions": {ch: "aceptado"}}, token())
    assert status == 200 and res["acceptance_rate"] == 1.0


@pytest.mark.parametrize("patch,code", [
    ({"docx_b64": base64.b64encode(b"%PDF-1.7 no es docx").decode()}, 400),
    ({"docx_b64": "@@@"}, 400),
    ({"amount": "mucho"}, 400),
])
def test_input_validation(store, patch, code):
    assert call(store, "/api/review", body(store, **patch), token())[0] == code


def test_size_limit(store, monkeypatch):
    monkeypatch.setenv("GATEWAY_MAX_BYTES", "1000")
    assert call(store, "/api/review", body(store), token())[0] == 413


def test_static_addin_and_traversal(store):
    status, h, data = serve.dispatch("GET", "/addin/taskpane.html", {}, b"")
    assert status == 200 and "appsforoffice.microsoft.com" in h["Content-Security-Policy"] and b"Revisar documento" in data
    assert serve.dispatch("GET", "/addin/../app.py", {}, b"")[0] == 404
    assert serve.dispatch("GET", "/addin/serve.py", {}, b"")[0] == 404
    assert serve.dispatch("GET", "/addin/icon-80.png", {}, b"")[1]["Content-Type"] == "image/png"


def test_cors_only_for_allowed_origins(store):
    assert serve.dispatch("OPTIONS", "/api/review", {"Origin": "https://evil.example"}, b"")[1] == {}


def test_lambda_handler_binary_and_json(store):
    ev = {"requestContext": {"http": {"method": "GET"}}, "rawPath": "/addin/icon-32.png", "headers": {}}
    out = serve.lambda_handler(ev, None)
    assert out["isBase64Encoded"] and base64.b64decode(out["body"]).startswith(b"\x89PNG")
    assert json.loads(serve.lambda_handler({**ev, "rawPath": "/healthz"}, None)["body"]) == {"status": "ok"}


def test_manifest_renders_valid_xml():
    from scripts.make_manifest import render

    xml = render("https://redline.example.com", CLIENT)
    root = ET.fromstring(xml.encode())
    ns = {"o": "http://schemas.microsoft.com/office/appforoffice/1.1"}
    assert root.find("o:DefaultSettings/o:SourceLocation", ns).get("DefaultValue") == "https://redline.example.com/addin/taskpane.html"
    assert f"api://redline.example.com/{CLIENT}" in xml and "{{" not in xml
    with pytest.raises(SystemExit):
        render("http://inseguro.example.com", CLIENT)
