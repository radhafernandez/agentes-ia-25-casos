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
