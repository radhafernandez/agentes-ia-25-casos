"""Desempeño por página desde Search Console: API (cuenta de servicio con acceso de lectura a la propiedad) o la
exportación CSV en seo/data/search_console.csv.

- Google Cloud: la cuenta de servicio del agente se agrega como usuario de la propiedad (sin llaves).
- AWS y Azure: GSC_CREDENTIALS en el almacén de secretos (JSON de una cuenta de servicio de solo lectura).
"""

from __future__ import annotations

import csv
import io
import json
import os
from datetime import UTC, datetime, timedelta
from urllib.parse import quote, urlparse

from agentkit.secrets import get_secret

SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"


def _token() -> str:
    from google.auth.transport.requests import Request

    raw = get_secret("GSC_CREDENTIALS", required=False)
    if raw:
        from google.oauth2 import service_account

        creds = service_account.Credentials.from_service_account_info(json.loads(raw), scopes=[SCOPE])
    else:
        import google.auth

        creds, _ = google.auth.default(scopes=[SCOPE])
    creds.refresh(Request())
    return creds.token


def performance(store, days: int = 28, client=None) -> dict[str, dict]:
    site = os.getenv("GSC_SITE_URL", "")
    if not site:
        rows = list(csv.DictReader(io.StringIO(store.get("seo/data/search_console.csv").decode("utf-8-sig"))))
        return {r["page"]: {"clicks": int(r["clicks"]), "impressions": int(r["impressions"]), "ctr": float(r["ctr"]),
                            "position": float(r["position"])} for r in rows}
    import httpx

    end = datetime.now(UTC).date() - timedelta(days=3)  # los datos de Search Console tienen 2 o 3 días de retraso
    body = {"startDate": (end - timedelta(days=days)).isoformat(), "endDate": end.isoformat(), "dimensions": ["page"], "rowLimit": 25000}
    http = client or httpx.Client(timeout=60)
    r = http.post(f"https://searchconsole.googleapis.com/webmasters/v3/sites/{quote(site, safe='')}/searchAnalytics/query",
                  json=body, headers={"Authorization": f"Bearer {_token()}"})
    r.raise_for_status()
    out = {}
    for row in r.json().get("rows", []):
        path = urlparse(row["keys"][0]).path or "/"
        out[path] = {"clicks": int(row["clicks"]), "impressions": int(row["impressions"]), "ctr": row["ctr"], "position": row["position"]}
    return out
