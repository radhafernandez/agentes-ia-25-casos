"""Conectores de CRM: local (almacenamiento), HubSpot, Salesforce y Dynamics 365 (Dataverse).

Cada uno lee leads nuevos y escribe de vuelta los campos del agente (leads/config/crm.yaml mapea nombres).
Credenciales solo desde el almacén de secretos (agentkit.secrets), con la identidad del agente:
  HUBSPOT_TOKEN          token de aplicación privada con alcance crm.objects.contacts.read/write
  SALESFORCE_CREDENTIALS JSON {instance_url, client_id, client_secret}: app conectada con flujo client credentials
  DYNAMICS_CREDENTIALS   JSON {tenant_id, client_id, client_secret}; en Azure se usa la identidad administrada si no existe
Los identificadores y fechas que entran en consultas se validan con expresiones regulares (sin inyección en SOQL ni OData).
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime

from agentkit.secrets import get_secret

_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_ISO = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$")
TRUTHY = {"true", "1", "si", "sí", "yes"}


def _id(v: str) -> str:
    if not _ID.match(str(v or "")):
        raise ValueError("identificador de lead inválido")
    return str(v)


def _iso(v: str) -> str:
    if not _ISO.match(v or ""):
        raise ValueError("fecha inválida (use AAAA-MM-DDTHH:MM:SSZ)")
    return v


def _bool(v) -> bool:
    return v if isinstance(v, bool) else str(v or "").strip().lower() in TRUTHY


class CRM:
    def __init__(self, cfg: dict, client=None):
        self.cfg, self.client = cfg, client

    def _http(self):
        if self.client is None:
            import httpx

            self.client = httpx.Client(timeout=20)
        return self.client

    def normalize(self, lead_id: str, raw: dict) -> dict:
        r = {k: raw.get(v) for k, v in self.cfg.get("read", {}).items()}
        return {"lead_id": lead_id, "name": r.get("name") or "", "email": r.get("email") or "", "title": r.get("title") or "",
                "country": (r.get("country") or "").upper()[:2], "source": r.get("source") or "desconocido",
                "message": r.get("message") or "", "pages_viewed": int(float(r.get("pages_viewed") or 0)),
                "demo_requested": _bool(r.get("demo_requested")), "email_engagement": float(r.get("email_engagement") or 0),
                "consent": {"contact": _bool(r.get("consent_contact")), "enrichment": _bool(r.get("consent_enrichment"))},
                "opt_out": _bool(r.get("opt_out")), "created_at": r.get("created_at") or ""}

    def outgoing(self, values: dict) -> dict:
        f = self.cfg.get("fields", {})
        return {f[k]: v for k, v in values.items() if k in f}


class LocalCRM(CRM):
    def __init__(self, cfg, store):
        super().__init__(cfg)
        self.store = store

    def get_lead(self, lead_id):
        return json.loads(self.store.get(f"leads/inbox/{_id(lead_id)}.json"))

    def list_new(self, since):
        return sorted(k.rsplit("/", 1)[-1][:-5] for k in self.store.list("leads/inbox/") if k.endswith(".json"))

    def update(self, lead_id, values, owner_id=None):
        rec = {"fields": self.outgoing(values), "owner": owner_id}
        self.store.put(f"leads/crm/{_id(lead_id)}.json", json.dumps(rec, ensure_ascii=False).encode(), "application/json")


class HubSpotCRM(CRM):
    BASE = "https://api.hubapi.com/crm/v3/objects/contacts"

    def _h(self):
        return {"Authorization": f"Bearer {get_secret('HUBSPOT_TOKEN')}", "Content-Type": "application/json"}

    def get_lead(self, lead_id):
        props = ",".join(self.cfg["read"].values())
        r = self._http().get(f"{self.BASE}/{_id(lead_id)}", params={"properties": props}, headers=self._h())
        r.raise_for_status()
        return self.normalize(lead_id, r.json()["properties"])

    def list_new(self, since):
        ms = int(datetime.fromisoformat(_iso(since).replace("Z", "+00:00")).timestamp() * 1000)
        body = {"filterGroups": [{"filters": [{"propertyName": "createdate", "operator": "GTE", "value": str(ms)}]}],
                "sorts": [{"propertyName": "createdate", "direction": "ASCENDING"}], "limit": 100}
        r = self._http().post(f"{self.BASE}/search", json=body, headers=self._h())
        r.raise_for_status()
        return [x["id"] for x in r.json().get("results", [])]

    def update(self, lead_id, values, owner_id=None):
        props = self.outgoing(values)
        if owner_id:
            props["hubspot_owner_id"] = owner_id
        r = self._http().patch(f"{self.BASE}/{_id(lead_id)}", json={"properties": props}, headers=self._h())
        r.raise_for_status()


class SalesforceCRM(CRM):
    API = "v62.0"

    def _auth(self):
        c = json.loads(get_secret("SALESFORCE_CREDENTIALS"))
        r = self._http().post(f"{c['instance_url']}/services/oauth2/token",
                              data={"grant_type": "client_credentials", "client_id": c["client_id"], "client_secret": c["client_secret"]})
        r.raise_for_status()
        return c["instance_url"], {"Authorization": f"Bearer {r.json()['access_token']}"}

    def get_lead(self, lead_id):
        base, h = self._auth()
        r = self._http().get(f"{base}/services/data/{self.API}/sobjects/Lead/{_id(lead_id)}",
                             params={"fields": ",".join(self.cfg["read"].values())}, headers=h)
        r.raise_for_status()
        return self.normalize(lead_id, r.json())

    def list_new(self, since):
        base, h = self._auth()
        q = f"SELECT Id FROM Lead WHERE CreatedDate > {_iso(since)} ORDER BY CreatedDate LIMIT 200"
        r = self._http().get(f"{base}/services/data/{self.API}/query", params={"q": q}, headers=h)
        r.raise_for_status()
        return [x["Id"] for x in r.json().get("records", [])]

    def update(self, lead_id, values, owner_id=None):
        base, h = self._auth()
        body = self.outgoing(values)
        if owner_id:
            body["OwnerId"] = owner_id
        r = self._http().patch(f"{base}/services/data/{self.API}/sobjects/Lead/{_id(lead_id)}", json=body, headers=h)
        r.raise_for_status()


class DynamicsCRM(CRM):
    def _auth(self):
        url = os.environ["DYNAMICS_URL"].rstrip("/")
        creds = get_secret("DYNAMICS_CREDENTIALS", required=False)
        if creds:
            c = json.loads(creds)
            r = self._http().post(f"https://login.microsoftonline.com/{c['tenant_id']}/oauth2/v2.0/token",
                                  data={"grant_type": "client_credentials", "client_id": c["client_id"],
                                        "client_secret": c["client_secret"], "scope": f"{url}/.default"})
            r.raise_for_status()
            token = r.json()["access_token"]
        else:  # Azure: identidad administrada del agente registrada como usuario de aplicación en Dataverse
            from azure.identity import DefaultAzureCredential

            token = DefaultAzureCredential().get_token(f"{url}/.default").token
        return url, {"Authorization": f"Bearer {token}", "OData-Version": "4.0", "Accept": "application/json"}

    def get_lead(self, lead_id):
        url, h = self._auth()
        r = self._http().get(f"{url}/api/data/v9.2/leads({_id(lead_id)})", params={"$select": ",".join(self.cfg["read"].values())}, headers=h)
        r.raise_for_status()
        return self.normalize(lead_id, r.json())

    def list_new(self, since):
        url, h = self._auth()
        r = self._http().get(f"{url}/api/data/v9.2/leads", headers=h,
                             params={"$select": "leadid", "$filter": f"createdon gt {_iso(since)}", "$orderby": "createdon asc", "$top": "200"})
        r.raise_for_status()
        return [x["leadid"] for x in r.json().get("value", [])]

    def update(self, lead_id, values, owner_id=None):
        url, h = self._auth()
        body = self.outgoing(values)
        if owner_id:
            body["ownerid@odata.bind"] = f"/systemusers({_id(owner_id)})"
        r = self._http().patch(f"{url}/api/data/v9.2/leads({_id(lead_id)})", json=body, headers={**h, "Content-Type": "application/json"})
        r.raise_for_status()


def get_crm(cfg: dict, store, client=None) -> CRM:
    provider = os.getenv("CRM_PROVIDER") or cfg.get("provider", "local")
    if provider == "local":
        return LocalCRM(cfg, store)
    cls = {"hubspot": HubSpotCRM, "salesforce": SalesforceCRM, "dynamics": DynamicsCRM}.get(provider)
    if not cls:
        raise ValueError(f"proveedor de CRM desconocido: {provider}")
    return cls(cfg, client)
