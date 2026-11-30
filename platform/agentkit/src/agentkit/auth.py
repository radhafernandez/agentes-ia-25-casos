"""Identidad de usuarios en los gateways de los casos (ver docs/identidad.md).

Un solo lugar para validar tokens Bearer:
- Microsoft Entra ID (recomendado para personal interno en las tres nubes): JWKS público del inquilino, emisores v1 y v2,
  audiencia, vencimiento e inquilino (tid). Sin secretos.
- Cualquier IdP OIDC (Okta, Auth0, Cognito, Google): JWKS_URL + emisor + audiencia.
- HS256 con secreto compartido: solo para sitios propios que firman la sesión del cliente (caso 11); nunca para personal.

Grupos y roles:
- `teams_from_roles` lee los roles de aplicación con prefijo (por ejemplo "Equipo.legal-compras"). Se prefieren roles de
  aplicación a grupos: no tienen el límite de 200 grupos por token (overage) y se asignan en la aplicación empresarial.

Variables de entorno (entra_from_env): ENTRA_TENANT_ID, ENTRA_AUDIENCE (separadas por coma).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache

ENTRA_LOGIN = "https://login.microsoftonline.com"


class AuthError(Exception):
    """Token ausente, mal formado o inválido (HTTP 401)."""


@dataclass(frozen=True)
class OidcConfig:
    jwks_url: str
    issuers: tuple[str, ...]
    audiences: tuple[str, ...]
    tenant_id: str | None = None
    algorithms: tuple[str, ...] = ("RS256",)
    leeway: int = 60


@dataclass
class Identity:
    user: str
    subject: str
    claims: dict = field(repr=False)
    roles: list[str] = field(default_factory=list)
    groups: list[str] = field(default_factory=list)


def entra_config(tenant_id: str, audiences: list[str] | str) -> OidcConfig:
    if isinstance(audiences, str):
        audiences = [a.strip() for a in audiences.split(",") if a.strip()]
    if not tenant_id or not audiences:
        raise AuthError("configuración de Entra ID incompleta (ENTRA_TENANT_ID, ENTRA_AUDIENCE)")
    return OidcConfig(jwks_url=f"{ENTRA_LOGIN}/{tenant_id}/discovery/v2.0/keys",
                      issuers=(f"{ENTRA_LOGIN}/{tenant_id}/v2.0", f"https://sts.windows.net/{tenant_id}/"),
                      audiences=tuple(audiences), tenant_id=tenant_id)


def oidc_config(jwks_url: str, issuer: str = "", audience: str = "") -> OidcConfig:
    """IdP OIDC genérico. Sin emisor o sin audiencia no se validan: configúrelos siempre en producción."""
    return OidcConfig(jwks_url=jwks_url, issuers=tuple(i for i in issuer.split(",") if i),
                      audiences=tuple(a for a in audience.split(",") if a), algorithms=("RS256", "ES256"))


def entra_from_env() -> OidcConfig:
    return entra_config(os.environ.get("ENTRA_TENANT_ID", ""), os.environ.get("ENTRA_AUDIENCE", ""))


@lru_cache(maxsize=8)
def _jwks(url: str):
    import jwt

    return jwt.PyJWKClient(url, cache_keys=True, lifespan=3600)


def bearer(header: str | None) -> str:
    if not header or not header.lower().startswith("bearer ") or not header[7:].strip():
        raise AuthError("falta el token")
    return header[7:].strip()


def verify_oidc(header: str | None, cfg: OidcConfig) -> Identity:
    """Valida firma (JWKS), emisor, audiencia, vencimiento e inquilino. Lanza AuthError."""
    import jwt

    token = bearer(header)
    try:
        key = _jwks(cfg.jwks_url).get_signing_key_from_jwt(token).key
        require = ["exp"] + (["aud"] if cfg.audiences else []) + (["iss"] if cfg.issuers else [])
        claims = jwt.decode(token, key, algorithms=list(cfg.algorithms), audience=list(cfg.audiences) or None,
                            issuer=list(cfg.issuers) or None, leeway=cfg.leeway,
                            options={"require": require, "verify_aud": bool(cfg.audiences)})
    except Exception as e:
        raise AuthError(f"token inválido: {type(e).__name__}") from e
    if cfg.tenant_id and claims.get("tid") and claims["tid"] != cfg.tenant_id:
        raise AuthError("token de otro inquilino")
    return _identity(claims)


def verify_hs256(header: str | None, secret: str, audience: str | None = None) -> Identity:
    """Sesiones firmadas por un sitio propio (clientes externos). No usar para personal interno."""
    import jwt

    if not secret:
        raise AuthError("secreto HS256 no configurado")
    try:
        claims = jwt.decode(bearer(header), secret, algorithms=["HS256"], audience=audience,
                            options={"verify_aud": bool(audience), "require": ["exp", "sub"]})
    except AuthError:
        raise
    except Exception as e:
        raise AuthError(f"token inválido: {type(e).__name__}") from e
    return _identity(claims)


def _identity(claims: dict) -> Identity:
    user = claims.get("preferred_username") or claims.get("upn") or claims.get("unique_name") or claims.get("email") \
        or claims.get("oid") or claims.get("sub")
    return Identity(user=str(user), subject=str(claims.get("oid") or claims.get("sub")), claims=claims,
                    roles=list(claims.get("roles", [])), groups=list(claims.get("groups", [])))


def teams_from_roles(ident: Identity, prefix: str = "Equipo.") -> list[str]:
    return sorted(r[len(prefix):] for r in ident.roles if r.startswith(prefix) and len(r) > len(prefix))


def pick_team(teams: list[str], requested: str | None) -> str:
    """Equipo efectivo: el solicitado debe estar entre los del token; si hay varios, hay que elegir."""
    if not teams:
        raise PermissionError("el usuario no tiene un rol de equipo en la aplicación")
    if requested:
        if requested not in teams:
            raise PermissionError("el usuario no pertenece a ese equipo")
        return requested
    if len(teams) > 1:
        raise ValueError(f"indique el equipo: {', '.join(teams)}")
    return teams[0]
