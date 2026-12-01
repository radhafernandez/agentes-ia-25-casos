"""Definición del caso 9 para los runtimes.

Almacenamiento:
  security/alerts/raw/<fuente>/...          hallazgos crudos: guardduty (Firehose), scc (Pub/Sub -> Cloud Storage), defender, fortigate
  security/alerts/normalized/<fecha>.jsonl  alertas normalizadas (se conservan para correlación)
  security/state/processed.json             archivos crudos ya procesados (idempotencia)
  security/config/assets.csv                entity,owner,criticality(alta|media|baja),internet_facing
  security/config/iocs.csv                  indicator,type,source,confidence
  security/config/mitre.yaml                reglas patrón -> táctica ATT&CK
  security/runbooks/*.md                    procedimientos del SOC (fuente de los pasos recomendados)
  security/incidents/<id>/                  incident.json, analisis.json, reporte.docx, aprobacion.json
  security/vulns/inbox/*.csv                cve,asset,cvss  (exportación del escáner)
  security/feeds/kev.json, epss.json        fuentes de explotación (refresh_feeds)
  security/reports/<fecha>/triage.xlsx
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import urllib.request
from datetime import UTC, datetime, timedelta

import yaml

from agentkit import prompts
from agentkit.documents import TextExtractor
from agentkit.hitl import ApprovalRequest
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import correlate, pipeline
from .normalize import ADAPTERS, normalize
from .render import incident_docx, triage_xlsx
from .schemas import Alert, IncidentAnalysis, Vulnerability

AGENT_NAME = "infosec-agent"
DESCRIPTION = "Triage de alertas de seguridad multinube, correlación en incidentes, runbooks y priorización de vulnerabilidades."
APPROVAL_REQUIRED: set[str] = set()  # propose_containment solo muestra; aprueba el líder con scripts/soc_lead.py
INSTRUCTIONS = prompts.load(__file__, "chat")
_INC = re.compile(r"^INC-[0-9a-f]{10}$")
KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
EPSS_API = "https://api.first.org/data/v1/epss"


def _json(store, key, default):
    try:
        return json.loads(store.get(key))
    except Exception:
        return default


def _csv(store, key) -> list[dict]:
    try:
        return list(csv.DictReader(io.StringIO(store.get(key).decode("utf-8-sig"))))
    except Exception:
        return []


def _config(store):
    assets = {r["entity"]: r for r in _csv(store, "security/config/assets.csv")}
    iocs = {r["indicator"].lower(): {"type": r["type"], "source": r["source"], "confidence": r.get("confidence", "")} for r in _csv(store, "security/config/iocs.csv")}
    try:
        mitre = yaml.safe_load(store.get("security/config/mitre.yaml")).get("rules", [])
    except Exception:
        mitre = []
    runbooks = [TextExtractor().extract(store.get(k), k.rsplit("/", 1)[-1].rsplit(".", 1)[0]) for k in store.list("security/runbooks/") if k.endswith((".md", ".txt"))]
    return assets, iocs, mitre, runbooks


def _log_analytics_alerts(since: datetime) -> list[Alert]:
    """Azure: lee la tabla SecurityAlert (Defender for Cloud / Sentinel) si LOG_ANALYTICS_WORKSPACE_ID está definido."""
    ws = os.getenv("LOG_ANALYTICS_WORKSPACE_ID")
    if not ws:
        return []
    from azure.identity import DefaultAzureCredential
    from azure.monitor.query import LogsQueryClient

    q = "SecurityAlert | project SystemAlertId, TimeGenerated, AlertName, AlertSeverity, AlertType, CompromisedEntity, Entities"
    res = LogsQueryClient(DefaultAzureCredential()).query_workspace(ws, q, timespan=(since, datetime.now(UTC)))
    out = []
    for table in res.tables:
        cols = [c if isinstance(c, str) else c.name for c in table.columns]
        for row in table.rows:
            rec = dict(zip(cols, row, strict=False))
            rec["TimeGenerated"] = rec["TimeGenerated"].isoformat() if hasattr(rec["TimeGenerated"], "isoformat") else rec["TimeGenerated"]
            out.append(normalize("defender", rec))
    return out


def ingest(store: BlobStore) -> list[Alert]:
    processed = set(_json(store, "security/state/processed.json", []))
    new: list[Alert] = []
    for source in ADAPTERS:
        for key in store.list(f"security/alerts/raw/{source}/"):
            if key in processed:
                continue
            for rec in pipeline.parse_records(store.get(key)):
                try:
                    a = normalize(source, rec)
                    a.raw_ref = key
                    new.append(a)
                except Exception:
                    continue
            processed.add(key)
    new += _log_analytics_alerts(datetime.now(UTC) - timedelta(hours=2))
    by_day: dict[str, list[Alert]] = {}
    for a in new:
        by_day.setdefault(a.time[:10], []).append(a)
    for day, items in by_day.items():
        key = f"security/alerts/normalized/{day}.jsonl"
        existing = {json.loads(line)["id"] for line in (store.get(key).decode().splitlines() if store.list(key) else []) if line.strip()}
        lines = [a.model_dump_json() for a in items if a.id not in existing]
        if lines:
            prev = store.get(key).decode() if store.list(key) else ""
            store.put(key, (prev + "\n".join(lines) + "\n").encode(), "application/x-ndjson")
    store.put("security/state/processed.json", json.dumps(sorted(processed)).encode(), "application/json")
    return new


def recent_alerts(store: BlobStore, hours: int, now: datetime) -> list[Alert]:
    out = []
    for i in range(hours // 24 + 2):
        key = f"security/alerts/normalized/{(now - timedelta(days=i)):%Y-%m-%d}.jsonl"
        if store.list(key):
            out += [Alert.model_validate_json(line) for line in store.get(key).decode().splitlines() if line.strip()]
    since = now - timedelta(hours=hours)
    return [a for a in out if correlate._ts(a.time) >= since]


def run_triage(payload: dict, store: BlobStore | None = None, llm=None, now: datetime | None = None) -> dict:
    """Ingresa alertas nuevas, las correlaciona en incidentes, prepara el análisis y propone contención para aprobación (no la ejecuta)."""
    store = store or get_store()
    now = now or datetime.now(UTC)
    new = ingest(store)
    assets, iocs, mitre, runbooks = _config(store)
    incidents = correlate.correlate(recent_alerts(store, int(payload.get("hours", 48)), now), assets, iocs, mitre)
    llm = llm or get_provider()
    analyzed = []
    for inc in incidents:
        base = f"security/incidents/{inc.id}"
        prev = _json(store, f"{base}/incident.json", None)
        if prev:
            inc.status = prev.get("status", inc.status)
        store.put(f"{base}/incident.json", inc.model_dump_json(indent=2).encode(), "application/json")
        changed = not prev or len(prev["alerts"]) != len(inc.alerts)
        if inc.severity in pipeline.ANALYZE_FROM and changed:
            an, problems = pipeline.analyze(inc, runbooks, llm)
            store.put(f"{base}/analisis.json", an.model_dump_json(indent=2).encode(), "application/json")
            report = store.put(f"{base}/reporte.docx", incident_docx(inc, an, problems), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
            if an.proposed_actions:
                approval = ApprovalRequest(case="09-infosec-agent", artifact_uri=report, approver_role="lider_soc",
                                           summary=f"{inc.id} {inc.severity}: {len(an.proposed_actions)} acciones de contención propuestas",
                                           risk_flags=[f"{a.action} -> {a.target}" for a in an.proposed_actions])
                store.put(f"{base}/aprobacion.json", approval.model_dump_json(indent=2).encode(), "application/json")
            analyzed.append({"id": inc.id, "severity": inc.severity, "actions": len(an.proposed_actions), "problems": len(problems)})
    uri = store.put(f"security/reports/{now:%Y-%m-%d}/triage.xlsx", triage_xlsx(incidents), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    return {"new_alerts": len(new), "incidents": len(incidents), "by_severity": {s: sum(1 for i in incidents if i.severity == s) for s in ("critica", "alta", "media", "baja")},
            "analyzed": analyzed, "report": uri}


def run_refresh_feeds(payload: dict, store: BlobStore | None = None, fetch=None) -> dict:
    """Descarga el catálogo KEV de CISA y los puntajes EPSS de FIRST para los CVE del inventario."""
    store = store or get_store()

    def _http(url):
        req = urllib.request.Request(url, headers={"User-Agent": os.getenv("CRAWLER_USER_AGENT", "infosec-agent")})
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()

    fetch = fetch or _http
    kev = json.loads(fetch(KEV_URL))
    store.put("security/feeds/kev.json", json.dumps({"cves": sorted(v["cveID"] for v in kev["vulnerabilities"])}).encode(), "application/json")
    cves = sorted({r["cve"] for k in store.list("security/vulns/inbox/") for r in _csv(store, k)})
    epss = {}
    for i in range(0, len(cves), 100):
        data = json.loads(fetch(f"{EPSS_API}?cve={','.join(cves[i:i + 100])}"))
        epss.update({d["cve"]: float(d["epss"]) for d in data.get("data", [])})
    store.put("security/feeds/epss.json", json.dumps(epss).encode(), "application/json")
    return {"kev": len(kev["vulnerabilities"]), "epss": len(epss)}


def run_vulns(payload: dict, store: BlobStore | None = None, now: datetime | None = None) -> dict:
    """Prioriza vulnerabilidades con KEV y EPSS (con refresh, actualiza antes esas fuentes) y genera el tablero."""
    store = store or get_store()
    now = now or datetime.now(UTC)
    if payload.get("refresh"):
        try:
            run_refresh_feeds({}, store)
        except Exception:  # sin salida a internet: se usan las copias vigentes de KEV y EPSS
            pass
    assets, _, _, _ = _config(store)
    kev = set(_json(store, "security/feeds/kev.json", {"cves": []})["cves"])
    epss = _json(store, "security/feeds/epss.json", {})
    vulns = [correlate.prioritize(Vulnerability(cve=r["cve"], asset=r["asset"], cvss=float(r["cvss"])), kev, epss, assets)
             for k in store.list("security/vulns/inbox/") for r in _csv(store, k)]
    uri = store.put(f"security/reports/{now:%Y-%m-%d}/vulnerabilidades.xlsx", triage_xlsx([], vulns), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    return {"report": uri, "by_priority": {p: sum(1 for v in vulns if v.priority == p) for p in ("P1", "P2", "P3", "P4")},
            "p1": [f"{v.cve} en {v.asset}" for v in vulns if v.priority == "P1"]}


# ------------------------------------------------------------------ herramientas
def list_incidents(severity: str = "", status: str = "abierto") -> str:
    """Incidentes correlacionados, del más grave al menos grave.

    Args:
        severity: critica, alta, media, baja o vacío.
        status: abierto, en_investigacion, cerrado o vacío.
    """
    store = get_store()
    out = []
    for k in store.list("security/incidents/"):
        if k.endswith("incident.json"):
            i = json.loads(store.get(k))
            if (not severity or i["severity"] == severity) and (not status or i["status"] == status):
                out.append({k2: i[k2] for k2 in ("id", "severity", "score", "entity", "first_seen", "last_seen", "tactics", "reasons", "status")})
    return json.dumps(sorted(out, key=lambda x: -x["score"])[:50], ensure_ascii=False)


def get_incident(incident_id: str) -> str:
    """Detalle de un incidente: alertas, motivos del puntaje y análisis con pasos del runbook.

    Args:
        incident_id: identificador INC-xxxxxxxxxx.
    """
    if not _INC.match(incident_id):
        return "identificador inválido"
    store = get_store()
    return json.dumps({"incident": _json(store, f"security/incidents/{incident_id}/incident.json", None),
                       "analysis": _json(store, f"security/incidents/{incident_id}/analisis.json", None)}, ensure_ascii=False)


def lookup_ioc(indicator: str) -> str:
    """Busca una IP, dominio o hash en la lista de IOC y en las alertas de los últimos 7 días.

    Args:
        indicator: valor a buscar.
    """
    store = get_store()
    _, iocs, _, _ = _config(store)
    seen = [a.model_dump() for a in recent_alerts(store, 24 * 7, datetime.now(UTC)) if indicator in {a.src_ip, a.dst_ip, a.domain, a.file_hash}]
    return json.dumps({"ioc": iocs.get(indicator.lower()), "alerts_7d": seen[:20]}, ensure_ascii=False)


def search_runbooks(query: str) -> str:
    """Busca en los runbooks del SOC.

    Args:
        query: términos de búsqueda.
    """
    from agentkit.search import BM25Index

    _, _, _, rb = _config(get_store())
    return json.dumps([{"doc_id": h.doc_id, "page": h.page, "text": h.text[:1000]} for h in BM25Index(rb).search(query, 5)], ensure_ascii=False) if rb else "Sin runbooks cargados."


def propose_containment(incident_id: str) -> str:
    """Muestra las acciones de contención propuestas para aprobación del líder del SOC (no las ejecuta).

    Args:
        incident_id: identificador INC-xxxxxxxxxx.
    """
    if not _INC.match(incident_id):
        return "identificador inválido"
    an = _json(get_store(), f"security/incidents/{incident_id}/analisis.json", None)
    if not an:
        return "Sin análisis para ese incidente."
    return json.dumps({"incident": incident_id, "pending_approval": IncidentAnalysis.model_validate(an).model_dump()["proposed_actions"]}, ensure_ascii=False)


def triage_alerts(hours: int = 48) -> str:
    """Ingresa las alertas nuevas, las correlaciona en incidentes y prepara el análisis (no ejecuta contención).

    Args:
        hours: ventana de alertas en horas (1 a 168).
    """
    return json.dumps(run_triage({"hours": max(1, min(int(hours), 168))}), ensure_ascii=False, default=str)


def vulnerability_report(refresh: bool = True) -> str:
    """Prioriza vulnerabilidades con KEV y EPSS; con refresh actualiza antes esas fuentes.

    Args:
        refresh: descargar KEV y EPSS vigentes antes de priorizar.
    """
    return json.dumps(run_vulns({"refresh": bool(refresh)}), ensure_ascii=False, default=str)


TOOLS = [list_incidents, get_incident, lookup_ioc, search_runbooks, propose_containment]
# Google Cloud: Cloud Scheduler solo puede pedirle al agente que use una herramienta, por eso los lotes son herramientas aquí.
ADK_TOOLS = [*TOOLS, triage_alerts, vulnerability_report]
ACTIONS = {"triage": run_triage, "vulns": run_vulns, "refresh_feeds": run_refresh_feeds}


def prepare_session(payload: dict) -> None:
    return None

