"""Acceso FHIR R4 acotado por paciente.

FHIR_SOURCE:
  local  bundles sintéticos en el almacenamiento del caso (protocols/fhir/bundles/*.json); escrituras en protocols/fhir/resources/
  aws    AWS HealthLake con firma SigV4 del rol del runtime
  gcp    Cloud Healthcare API (FHIR store) con credenciales de la cuenta de servicio
  azure  Azure Health Data Services (FHIR service) con token de Microsoft Entra de la identidad administrada

Regla: toda búsqueda clínica lleva el parámetro patient del paciente solicitado (nunca búsquedas abiertas entre pacientes).
La única excepción es la agenda (Appointment por fecha y profesional) para el lote nocturno.
"""

from __future__ import annotations

import json
import os
from datetime import date

import httpx

from agentkit.storage import BlobStore

PATIENT_SCOPED = {"Condition", "MedicationStatement", "AllergyIntolerance", "Observation", "DiagnosticReport", "Encounter",
                  "ServiceRequest", "DocumentReference"}


class ScopeError(PermissionError):
    pass


class FhirClient:
    """Interfaz común. search() devuelve recursos (no Bundles) y sigue la paginación hasta max_pages."""

    def read(self, rtype: str, rid: str) -> dict: ...

    def _search(self, rtype: str, params: dict) -> list[dict]: ...

    def create(self, resource: dict) -> dict: ...

    def transaction(self, bundle: dict) -> dict: ...

    def search(self, rtype: str, params: dict) -> list[dict]:
        if rtype in PATIENT_SCOPED and not params.get("patient"):
            raise ScopeError(f"búsqueda de {rtype} sin paciente no permitida")
        if rtype == "Appointment" and not (params.get("date") and params.get("actor")):
            raise ScopeError("la agenda solo se consulta por fecha y profesional")
        if rtype not in PATIENT_SCOPED | {"Appointment"}:
            raise ScopeError(f"búsqueda de {rtype} no permitida")
        return self._search(rtype, params)


# ------------------------------------------------------------------ local
def _ref_id(ref: str | None) -> str:
    return (ref or "").split("/")[-1]


def _subject(r: dict) -> str:
    return _ref_id((r.get("subject") or r.get("patient") or {}).get("reference"))


def _date_of(r: dict) -> str:
    for k in ("effectiveDateTime", "authoredOn", "date", "start", "onsetDateTime", "recordedDate"):
        if r.get(k):
            return r[k][:10]
    if r.get("period", {}).get("start"):
        return r["period"]["start"][:10]
    return ""


class LocalFhirClient(FhirClient):
    def __init__(self, store: BlobStore, prefix: str = "protocols/fhir/"):
        self.store, self.prefix = store, prefix
        self.res: dict[tuple[str, str], dict] = {}
        for k in store.list(prefix + "bundles/"):
            if k.endswith(".json"):
                for e in json.loads(store.get(k)).get("entry", []):
                    r = e["resource"]
                    self.res[(r["resourceType"], r["id"])] = r
        for k in store.list(prefix + "resources/"):
            if k.endswith(".json"):
                r = json.loads(store.get(k))
                self.res[(r["resourceType"], r["id"])] = r

    def read(self, rtype, rid):
        if (rtype, rid) not in self.res:
            raise KeyError(f"{rtype}/{rid} no existe")
        return self.res[(rtype, rid)]

    def _search(self, rtype, params):
        out = [r for (t, _), r in self.res.items() if t == rtype]
        if params.get("patient"):
            out = [r for r in out if _subject(r) == _ref_id(params["patient"])]
        if rtype == "Appointment":
            day, actor = params["date"], _ref_id(params["actor"])
            out = [r for r in out if r["start"][:10] == day and any(_ref_id(p["actor"]["reference"]) == actor for p in r["participant"])]
        for p, v in params.items():
            if p == "date" and rtype != "Appointment" and str(v).startswith("ge"):
                out = [r for r in out if _date_of(r) >= v[2:]]
        return sorted(out, key=lambda r: (_date_of(r), r["id"]))

    def create(self, resource):
        rid = resource.get("id") or f"{resource['resourceType'].lower()}-{len(self.res) + 1}"
        resource = {**resource, "id": rid}
        self.res[(resource["resourceType"], rid)] = resource
        self.store.put(f"{self.prefix}resources/{resource['resourceType']}/{rid}.json", json.dumps(resource, ensure_ascii=False).encode(),
                       "application/fhir+json")
        return resource

    def transaction(self, bundle):
        return {"resourceType": "Bundle", "type": "transaction-response",
                "entry": [{"response": {"status": "201", "location": f"{r['resourceType']}/{self.create(r)['id']}"}}
                          for r in (e["resource"] for e in bundle.get("entry", []))]}


# ------------------------------------------------------------------ HTTP (HealthLake, Cloud Healthcare API, Azure)
class _SigV4(httpx.Auth):
    requires_request_body = True

    def __init__(self, region: str):
        import boto3

        self.creds, self.region = boto3.Session().get_credentials(), region

    def auth_flow(self, request):
        from botocore.auth import SigV4Auth
        from botocore.awsrequest import AWSRequest

        aws = AWSRequest(method=request.method, url=str(request.url), data=request.content,
                         headers={k: v for k, v in request.headers.items() if k.lower() in ("content-type", "accept")})
        SigV4Auth(self.creds.get_frozen_credentials(), "healthlake", self.region).add_auth(aws)
        request.headers.update(dict(aws.headers))
        yield request


class _Bearer(httpx.Auth):
    def __init__(self, token_fn):
        self.token_fn = token_fn

    def auth_flow(self, request):
        request.headers["Authorization"] = f"Bearer {self.token_fn()}"
        yield request


def _google_token():
    import google.auth
    import google.auth.transport.requests

    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])

    def token():
        if not creds.valid:
            creds.refresh(google.auth.transport.requests.Request())
        return creds.token

    return token


def _azure_token(base: str):
    from azure.identity import DefaultAzureCredential

    cred = DefaultAzureCredential()
    return lambda: cred.get_token(f"{base.rstrip('/')}/.default").token


class HttpFhirClient(FhirClient):
    def __init__(self, base_url: str, auth: httpx.Auth, max_pages: int = 10):
        self.base = base_url.rstrip("/")
        self.http = httpx.Client(auth=auth, timeout=30, headers={"Accept": "application/fhir+json"})
        self.max_pages = max_pages

    def _check(self, r: httpx.Response) -> dict:
        if r.status_code >= 400:
            raise RuntimeError(f"FHIR {r.status_code}: {r.text[:300]}")
        return r.json()

    def read(self, rtype, rid):
        return self._check(self.http.get(f"{self.base}/{rtype}/{rid}"))

    def _search(self, rtype, params):
        out, url, query = [], f"{self.base}/{rtype}", {**params, "_count": 100}
        for _ in range(self.max_pages):
            b = self._check(self.http.get(url, params=query))
            out += [e["resource"] for e in b.get("entry", []) if e.get("resource", {}).get("resourceType") == rtype]
            nxt = next((link["url"] for link in b.get("link", []) if link.get("relation") == "next"), None)
            if not nxt:
                break
            url, query = nxt, None
        return out

    def create(self, resource):
        return self._check(self.http.post(f"{self.base}/{resource['resourceType']}", json=resource,
                                          headers={"Content-Type": "application/fhir+json"}))

    def transaction(self, bundle):
        return self._check(self.http.post(self.base, json=bundle, headers={"Content-Type": "application/fhir+json"}))


def get_client(store: BlobStore) -> FhirClient:
    src = os.environ.get("FHIR_SOURCE", "local").lower()
    if src == "disabled":
        raise PermissionError("precalificación no configurada: indique el almacén FHIR de la HCE (FHIR_SOURCE y FHIR_BASE_URL)")
    if src == "local":
        if os.environ.get("AGENT_CLOUD", "local") != "local":
            raise RuntimeError("FHIR_SOURCE es obligatorio en la nube (aws, gcp, azure o disabled): los datos de ejemplo solo se usan en local")
        return LocalFhirClient(store)
    base = os.environ["FHIR_BASE_URL"]
    if src == "aws":
        return HttpFhirClient(base, _SigV4(os.environ.get("AWS_REGION", "us-east-1")))
    if src == "gcp":
        return HttpFhirClient(base, _Bearer(_google_token()))
    if src == "azure":
        return HttpFhirClient(base, _Bearer(_azure_token(base)))
    raise ValueError(f"FHIR_SOURCE no reconocido: {src}")


def today() -> date:
    return date.fromisoformat(os.environ["AGENT_TODAY"]) if os.environ.get("AGENT_TODAY") else date.today()
