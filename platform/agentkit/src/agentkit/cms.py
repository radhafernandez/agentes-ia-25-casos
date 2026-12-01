"""Publicación en WordPress (API REST con contraseña de aplicación), compartida por los casos 21 y 23.

WP_CREDENTIALS en el almacén de secretos: JSON {url, user, app_password}. El usuario de WordPress debe tener rol Autor o
Editor (no Administrador). Solo estados que no publican de inmediato: draft (borrador), pending (pendiente de revisión)
o future (programada, exige fecha). La credencial la lee el editor con su identidad, no el agente.
"""

from __future__ import annotations

import json
import re

from .secrets import get_secret

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")
_FILENAME = re.compile(r"^[\w.-]{1,120}$")


def _creds() -> dict:
    c = json.loads(get_secret("WP_CREDENTIALS"))
    if not c["url"].startswith("https://"):
        raise ValueError("WordPress debe usar https")
    return c


def _client(client):
    import httpx

    return client or httpx.Client(timeout=60)


def wordpress(title: str, html: str, status: str = "draft", date: str | None = None, client=None, **fields) -> dict:
    """Crea una entrada. fields admite excerpt, slug y featured_media."""
    if status not in ("draft", "pending", "future"):
        raise ValueError("estado inválido: draft, pending o future")
    if status == "future" and not (date and _DATE.match(date)):
        raise ValueError("programar exige date AAAA-MM-DDTHH:MM:SS (hora del sitio)")
    c = _creds()
    body = {"title": title, "content": html, "status": status, **{k: v for k, v in fields.items() if k in ("excerpt", "slug", "featured_media") and v}}
    if date:
        body["date"] = date
    r = _client(client).post(f"{c['url'].rstrip('/')}/wp-json/wp/v2/posts", json=body, auth=(c["user"], c["app_password"]))
    r.raise_for_status()
    j = r.json()
    return {"id": j.get("id"), "link": j.get("link"), "status": j.get("status")}


def wordpress_media(filename: str, data: bytes, content_type: str, alt_text: str = "", client=None) -> dict:
    """Sube una imagen a la biblioteca de medios y devuelve su id y URL."""
    if not _FILENAME.match(filename):
        raise ValueError("nombre de archivo inválido")
    if content_type not in ("image/jpeg", "image/png", "image/webp"):
        raise ValueError("solo imágenes jpeg, png o webp")
    c = _creds()
    http = _client(client)
    base = c["url"].rstrip("/")
    r = http.post(f"{base}/wp-json/wp/v2/media", content=data, auth=(c["user"], c["app_password"]),
                  headers={"Content-Type": content_type, "Content-Disposition": f'attachment; filename="{filename}"'})
    r.raise_for_status()
    j = r.json()
    if alt_text:
        http.post(f"{base}/wp-json/wp/v2/media/{j['id']}", json={"alt_text": alt_text}, auth=(c["user"], c["app_password"])).raise_for_status()
    return {"id": j.get("id"), "url": j.get("source_url")}
