"""agentkit.auth: validación de tokens de Entra ID y OIDC genérico, HS256 y equipos por rol."""

import time

import pytest

from agentkit import auth

jwt = pytest.importorskip("jwt")
rsa = pytest.importorskip("cryptography.hazmat.primitives.asymmetric.rsa")

TENANT = "11111111-2222-3333-4444-555555555555"
CLIENT = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(autouse=True)
def jwks(monkeypatch):
    class Client:
        def get_signing_key_from_jwt(self, token):
            return type("K", (), {"key": KEY.public_key()})()

    monkeypatch.setattr(auth, "_jwks", lambda url: Client())


def tok(v=2, key=KEY, **over):
    now = int(time.time())
    claims = {"aud": CLIENT if v == 2 else f"api://gw.example.com/{CLIENT}",
              "iss": f"https://login.microsoftonline.com/{TENANT}/v2.0" if v == 2 else f"https://sts.windows.net/{TENANT}/",
              "iat": now, "exp": now + 600, "tid": TENANT, "oid": "o-1", "roles": ["Equipo.legal", "Lector"]}
    claims["preferred_username" if v == 2 else "upn"] = "ana@empresa.com"
    claims.update(over)
    return "Bearer " + jwt.encode(claims, key, algorithm="RS256")


CFG = auth.entra_config(TENANT, f"{CLIENT},api://gw.example.com/{CLIENT}")


@pytest.mark.parametrize("v", [1, 2])
def test_entra_v1_and_v2_tokens(v):
    ident = auth.verify_oidc(tok(v), CFG)
    assert ident.user == "ana@empresa.com" and auth.teams_from_roles(ident) == ["legal"]


@pytest.mark.parametrize("over", [{"aud": "otra"}, {"iss": "https://login.microsoftonline.com/x/v2.0"}, {"exp": 1}, {"tid": "otro"}])
def test_rejects_bad_claims(over):
    with pytest.raises(auth.AuthError):
        auth.verify_oidc(tok(**over), CFG)


def test_rejects_wrong_signature_and_missing_token():
    with pytest.raises(auth.AuthError):
        auth.verify_oidc(tok(key=OTHER), CFG)
    for h in (None, "", "Bearer ", "Basic abc"):
        with pytest.raises(auth.AuthError):
            auth.verify_oidc(h, CFG)


def test_entra_config_requires_values(monkeypatch):
    monkeypatch.delenv("ENTRA_TENANT_ID", raising=False)
    with pytest.raises(auth.AuthError):
        auth.entra_from_env()


def test_hs256_for_customer_sessions():
    good = "Bearer " + jwt.encode({"sub": "c-9", "exp": int(time.time()) + 60}, "s3creto-largo-de-prueba-0123456789", algorithm="HS256")
    assert auth.verify_hs256(good, "s3creto-largo-de-prueba-0123456789").subject == "c-9"
    with pytest.raises(auth.AuthError):
        auth.verify_hs256(good, "otro-secreto-distinto-0123456789abcdef")
    with pytest.raises(auth.AuthError):
        auth.verify_hs256(good, "")


def test_pick_team():
    assert auth.pick_team(["legal"], None) == "legal"
    with pytest.raises(PermissionError):
        auth.pick_team([], None)
    with pytest.raises(PermissionError):
        auth.pick_team(["legal"], "ventas")
    with pytest.raises(ValueError):
        auth.pick_team(["legal", "ventas"], None)


def test_secrets_env_and_store(monkeypatch):
    from agentkit import secrets

    monkeypatch.setenv("CRM_TOKEN", "local-dev")
    assert secrets.get_secret("CRM_TOKEN") == "local-dev"
    monkeypatch.delenv("CRM_TOKEN")
    monkeypatch.setenv("CRM_TOKEN_SECRET_ID", "arn:aws:secretsmanager:us-east-1:1:secret:crm")
    monkeypatch.setenv("AGENT_CLOUD", "aws")
    calls = []
    monkeypatch.setattr(secrets, "_fetch", lambda sid, cloud: calls.append((sid, cloud)) or '{"token": "t-1"}')
    secrets._cache.clear()
    assert secrets.get_secret("CRM_TOKEN", key="token") == "t-1"
    assert secrets.get_secret("CRM_TOKEN", key="token") == "t-1" and len(calls) == 1  # caché
    monkeypatch.delenv("CRM_TOKEN_SECRET_ID")
    with pytest.raises(secrets.SecretNotConfigured):
        secrets.get_secret("CRM_TOKEN")
    assert secrets.get_secret("CRM_TOKEN", required=False) is None


def test_run_suite_skips_not_applicable_metrics():
    from agentkit.evals import run_suite

    cases = [{"id": "a", "input": 1, "expected": {"m": True}}, {"id": "b", "input": 2, "expected": {}}]
    rep = run_suite(cases, lambda x: x, {"m": lambda e, a: (1.0 if a == 1 else 0.0) if "m" in e else None}, {"m": 1.0})
    assert rep.metrics["m"] == 1.0


def test_model_location_prefers_agent_variable(monkeypatch):
    from agentkit.config import Settings

    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    monkeypatch.setenv("AGENT_MODEL_LOCATION", "global")
    assert Settings().gcp_location == "global"
    monkeypatch.delenv("AGENT_MODEL_LOCATION")
    assert Settings().gcp_location == "us-central1"


def test_whoami_requires_explicit_approver_locally(monkeypatch):
    from agentkit import whoami

    monkeypatch.setenv("AGENT_CLOUD", "local")
    assert whoami.approver("editora") == "editora"
    with pytest.raises(RuntimeError):
        whoami.approver(None)
    monkeypatch.setenv("AGENT_CLOUD", "aws")
    monkeypatch.setattr(whoami, "cloud_principal", lambda cloud=None: "arn:aws:sts::1:assumed-role/AWSReservedSSO_Editor/ana")
    assert whoami.approver("suplantado").endswith("/ana")  # en la nube se ignora el nombre declarado


# ------------------------------------------------------------------ almacenamiento por partes, estilo y CMS (casos 21 y 23)
def test_local_store_download_and_size(tmp_path):
    from agentkit.storage import LocalStore

    s = LocalStore(tmp_path / "data")
    s.put("video/inbox/a.mp4", b"x" * 1000)
    assert s.size("video/inbox/a.mp4") == 1000
    out = s.download_to("video/inbox/a.mp4", tmp_path / "tmp" / "a.mp4")
    assert out.read_bytes() == b"x" * 1000


def test_style_is_shared_and_autofixes_mechanical_rules():
    from agentkit import style

    guide = {"banned_chars": [{"char": "—", "name": "raya larga", "fix": ", "}], "ban_emojis": True, "address": "usted",
             "forbidden_terms": {"sin duda": "vacío"}, "preferred_terms": {"cloud": "nube"}}
    rules = {f.rule for f in style.check("Sin duda la cloud — tienes que verlo", guide)}
    assert {"signo_prohibido", "termino_prohibido", "termino_preferido", "tratamiento"} <= rules
    fixed, applied = style.autofix("La cloud — segura", guide)
    assert fixed == "La nube, segura" and len(applied) == 2


def test_wordpress_only_non_public_states_and_https(monkeypatch):
    import json as _json

    import httpx

    from agentkit import cms, secrets

    secrets._cache.clear()
    monkeypatch.setenv("WP_CREDENTIALS", _json.dumps({"url": "http://blog.example", "user": "u", "app_password": "p"}))
    with pytest.raises(ValueError):
        cms.wordpress("T", "<p>x</p>", status="publish")
    with pytest.raises(ValueError):
        cms.wordpress("T", "<p>x</p>")  # http
    monkeypatch.setenv("WP_CREDENTIALS", _json.dumps({"url": "https://blog.example", "user": "u", "app_password": "p"}))
    secrets._cache.clear()
    with pytest.raises(ValueError):
        cms.wordpress_media("../x.jpg", b"", "image/jpeg")
    calls = []

    def handler(req):
        calls.append(req.url.path)
        return httpx.Response(201, json={"id": 1, "source_url": "https://blog.example/f.jpg", "link": "l", "status": "draft"})

    c = httpx.Client(transport=httpx.MockTransport(handler))
    assert cms.wordpress_media("f.jpg", b"\xff\xd8", "image/jpeg", client=c)["id"] == 1
    assert cms.wordpress("T", "<p>x</p>", client=c, excerpt="e", slug="t", featured_media=1)["status"] == "draft"
    assert calls == ["/wp-json/wp/v2/media", "/wp-json/wp/v2/posts"]
