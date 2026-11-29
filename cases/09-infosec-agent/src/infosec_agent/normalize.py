"""Adaptadores de hallazgos nativos de cada nube y de firewalls a un formato común de alerta."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from .schemas import Alert


def _get(d: Any, *path, default=None):
    for p in path:
        if isinstance(d, dict):
            d = d.get(p)
        elif isinstance(d, list) and isinstance(p, int) and len(d) > p:
            d = d[p]
        else:
            return default
    return d if d is not None else default


def _sev_num(v: float) -> str:
    # GuardDuty: 1-3.9 baja, 4-6.9 media, 7-8.9 alta, 9-10 crítica
    return "critica" if v >= 9 else "alta" if v >= 7 else "media" if v >= 4 else "baja" if v >= 1 else "informativa"


def from_guardduty(f: dict) -> Alert:
    """Hallazgo de Amazon GuardDuty (formato de la API o del evento de EventBridge en 'detail')."""
    f = f.get("detail", f)
    return Alert(
        id=f["Id"] if "Id" in f else f["id"], source="guardduty", time=f.get("UpdatedAt") or f.get("updatedAt") or f.get("CreatedAt") or f.get("createdAt"),
        severity=_sev_num(float(f.get("Severity", f.get("severity", 0)))), title=f.get("Title", f.get("title", "")), type=f.get("Type", f.get("type", "")),
        resource=_get(f, "Resource", "InstanceDetails", "InstanceId") or _get(f, "resource", "instanceDetails", "instanceId")
        or _get(f, "Resource", "AccessKeyDetails", "UserName") or _get(f, "resource", "accessKeyDetails", "userName"),
        principal=_get(f, "Resource", "AccessKeyDetails", "UserName") or _get(f, "resource", "accessKeyDetails", "userName"),
        src_ip=_get(f, "Service", "Action", "NetworkConnectionAction", "RemoteIpDetails", "IpAddressV4")
        or _get(f, "service", "action", "networkConnectionAction", "remoteIpDetails", "ipAddressV4")
        or _get(f, "service", "action", "awsApiCallAction", "remoteIpDetails", "ipAddressV4"),
        domain=_get(f, "service", "action", "dnsRequestAction", "domain") or _get(f, "Service", "Action", "DnsRequestAction", "Domain"),
    )


def from_scc(n: dict) -> Alert:
    """Notificación de Security Command Center (mensaje de Pub/Sub con 'finding')."""
    f = n.get("finding", n)
    sev = {"CRITICAL": "critica", "HIGH": "alta", "MEDIUM": "media", "LOW": "baja"}.get(f.get("severity", ""), "informativa")
    conn = (f.get("connections") or [{}])[0]
    return Alert(id=f["name"], source="scc", time=f.get("eventTime") or f.get("createTime"), severity=sev, title=f.get("category", ""),
                 type=f.get("category", ""), resource=f.get("resourceName"),
                 principal=_get(f, "access", "principalEmail"), src_ip=conn.get("sourceIp"), dst_ip=conn.get("destinationIp"),
                 domain=(_get(f, "indicator", "domains") or [None])[0])


def from_defender(a: dict) -> Alert:
    """Alerta de Microsoft Defender for Cloud (exportación continua o tabla SecurityAlert de Log Analytics)."""
    p = a.get("properties", a)
    sev = {"High": "alta", "Medium": "media", "Low": "baja", "Informational": "informativa"}.get(p.get("severity") or p.get("AlertSeverity", ""), "media")
    ents = p.get("entities") or (json.loads(p["Entities"]) if isinstance(p.get("Entities"), str) else p.get("Entities") or [])
    ip = next((e.get("address") or e.get("Address") for e in ents if (e.get("type") or e.get("Type")) == "ip"), None)
    acct = next((e.get("name") or e.get("Name") for e in ents if (e.get("type") or e.get("Type")) == "account"), None)
    return Alert(id=p.get("systemAlertId") or p.get("SystemAlertId") or a.get("name"), source="defender",
                 time=p.get("timeGeneratedUtc") or p.get("TimeGenerated") or p.get("startTimeUtc"), severity=sev,
                 title=p.get("alertDisplayName") or p.get("AlertName", ""), type=p.get("alertType") or p.get("AlertType", ""),
                 resource=p.get("compromisedEntity") or p.get("CompromisedEntity"), principal=acct, src_ip=ip)


def from_fortigate(r: dict) -> Alert:
    """Registro de amenaza de FortiGate (IPS/antivirus) exportado como JSON (campos estándar de FortiOS)."""
    level = {"critical": "critica", "high": "alta", "medium": "media", "low": "baja"}.get(r.get("level", r.get("crlevel", "")), "media")
    raw = json.dumps(r, sort_keys=True)
    return Alert(id=r.get("logid", "") + "-" + hashlib.sha256(raw.encode()).hexdigest()[:12], source="fortigate",
                 time=r.get("eventtime_iso") or f"{r.get('date')}T{r.get('time')}Z", severity=level, title=r.get("attack") or r.get("virus") or r.get("msg", ""),
                 type=f"{r.get('type', '')}/{r.get('subtype', '')}", resource=r.get("dstip"), src_ip=r.get("srcip"), dst_ip=r.get("dstip"),
                 domain=r.get("hostname"), file_hash=r.get("filehash"))


ADAPTERS = {"guardduty": from_guardduty, "scc": from_scc, "defender": from_defender, "fortigate": from_fortigate}


def normalize(source: str, record: dict) -> Alert:
    if source not in ADAPTERS:
        raise ValueError(f"fuente desconocida: {source}")
    return ADAPTERS[source](record)
