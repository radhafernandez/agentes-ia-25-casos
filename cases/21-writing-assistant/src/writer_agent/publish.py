"""Publicación en el CMS: WordPress (API REST con contraseña de aplicación) o exportación local.

WordPress: WP_CREDENTIALS en el almacén de secretos, JSON {url, user, app_password}. El usuario de WordPress debe
tener rol Autor o Editor (no Administrador). Por defecto la entrada se crea como borrador: la publica el editor en
WordPress. Con status=future y date se programa (solo si la pieza está aprobada).
"""

from __future__ import annotations

import json
import os
import re

from agentkit.secrets import get_secret

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")


def wordpress(title: str, html: str, status: str = "draft", date: str | None = None, client=None) -> dict:
    import httpx

    if status not in ("draft", "pending", "future"):
        raise ValueError("estado inválido: draft, pending o future")
    if status == "future" and not (date and _DATE.match(date)):
        raise ValueError("programar exige date AAAA-MM-DDTHH:MM:SS (hora del sitio)")
    c = json.loads(get_secret("WP_CREDENTIALS"))
    if not c["url"].startswith("https://"):
        raise ValueError("WordPress debe usar https")
    body = {"title": title, "content": html, "status": status}
    if date:
        body["date"] = date
    http = client or httpx.Client(timeout=30)
    r = http.post(f"{c['url'].rstrip('/')}/wp-json/wp/v2/posts", json=body, auth=(c["user"], c["app_password"]))
    r.raise_for_status()
    j = r.json()
    return {"id": j.get("id"), "link": j.get("link"), "status": j.get("status")}


def target() -> str:
    return os.getenv("PUBLISH_TARGET", "local")
