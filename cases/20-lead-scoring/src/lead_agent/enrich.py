"""Enriquecimiento firmográfico por dominio del correo, desde una fuente licenciada.

- Sin consentimiento de enriquecimiento, opt-out o correo gratuito: no se consulta nada.
- Solo datos de la empresa (nombre, tamaño, sector, país, tecnologías), nunca de la persona.
- ENRICHMENT_PROVIDER=local lee leads/firmographics.json; =http llama a ENRICHMENT_URL?domain=<dominio> con la llave
  ENRICHMENT_API_KEY desde el almacén de secretos de la nube (agentkit.secrets). Respuestas en caché 90 días.
"""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime, timedelta

from agentkit.secrets import get_secret

_DOMAIN = re.compile(r"^[a-z0-9.-]+\.[a-z]{2,}$")
FIELDS = ("company", "employees", "industry", "country", "technologies")
TTL_DAYS = 90


def domain_of(email: str) -> str:
    d = (email or "").rsplit("@", 1)[-1].strip().lower()
    return d if _DOMAIN.match(d) else ""


def enrich(lead: dict, store, free_domains: set[str], client=None) -> tuple[dict | None, str]:
    consent = lead.get("consent") or {}
    if lead.get("opt_out") or not consent.get("enrichment", False):
        return None, "sin consentimiento de enriquecimiento"
    domain = domain_of(lead.get("email", ""))
    if not domain:
        return None, "correo sin dominio válido"
    if domain in free_domains:
        return None, "correo gratuito: sin datos de empresa"
    key = f"leads/enrichment/{domain}.json"
    try:
        cached = json.loads(store.get(key))
        if datetime.fromisoformat(cached["fetched_at"]) > datetime.now(UTC) - timedelta(days=TTL_DAYS):
            return cached["data"], "caché"
    except Exception:
        pass
    provider = os.getenv("ENRICHMENT_PROVIDER", "local")
    if provider == "local":
        data = json.loads(store.get("leads/firmographics.json")).get(domain)
    else:
        import httpx

        http = client or httpx.Client(timeout=15)
        r = http.get(os.environ["ENRICHMENT_URL"], params={"domain": domain},
                     headers={"Authorization": f"Bearer {get_secret('ENRICHMENT_API_KEY')}"})
        if r.status_code == 404:
            data = None
        else:
            r.raise_for_status()
            data = r.json()
    if not data:
        return None, "dominio sin datos en la fuente"
    data = {k: data[k] for k in FIELDS if k in data}
    store.put(key, json.dumps({"fetched_at": datetime.now(UTC).isoformat(), "data": data}, ensure_ascii=False).encode(), "application/json")
    return data, provider
