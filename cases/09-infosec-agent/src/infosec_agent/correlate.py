"""Correlación de alertas en incidentes, coincidencias con IOC, mapeo a MITRE ATT&CK, puntaje y prioridad de vulnerabilidades.

Todo es código y configuración (security/config/*.yaml|csv): el modelo no decide severidad ni prioridad.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta

from .schemas import SEVERITIES, Alert, Incident, Vulnerability

SEV_POINTS = {"informativa": 0, "baja": 10, "media": 30, "alta": 60, "critica": 85}


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def entity_of(a: Alert) -> str:
    return a.resource or a.principal or a.src_ip or a.domain or f"sin-entidad:{a.source}"


def tactics_for(a: Alert, mitre_rules: list[dict]) -> list[str]:
    text = f"{a.type} {a.title}"
    return sorted({r["tactic"] for r in mitre_rules if re.search(r["pattern"], text, re.I)})


def ioc_matches(a: Alert, iocs: dict[str, dict]) -> list[dict]:
    out = []
    for value in (a.src_ip, a.dst_ip, a.domain, a.file_hash):
        if value and value.lower() in iocs:
            out.append({"indicator": value, **iocs[value.lower()]})
    return out


def correlate(alerts: list[Alert], assets: dict[str, dict], iocs: dict[str, dict], mitre_rules: list[dict], window_hours: int = 24) -> list[Incident]:
    """Agrupa por entidad dentro de una ventana deslizante y calcula el puntaje del incidente."""
    groups: dict[str, list[list[Alert]]] = {}
    for a in sorted(alerts, key=lambda x: _ts(x.time)):
        chains = groups.setdefault(entity_of(a), [])
        if chains and _ts(a.time) - _ts(chains[-1][-1].time) <= timedelta(hours=window_hours):
            chains[-1].append(a)
        else:
            chains.append([a])
    incidents = []
    for entity, chains in groups.items():
        for chain in chains:
            tactics = sorted({t for a in chain for t in tactics_for(a, mitre_rules)})
            iocm = [m for a in chain for m in ioc_matches(a, iocs)]
            asset = assets.get(entity)
            base = max(SEV_POINTS[a.severity] for a in chain)
            reasons = [f"severidad máxima {max((a.severity for a in chain), key=SEVERITIES.index)}"]
            score = base
            if len({a.type for a in chain}) >= 3:
                score += 10
                reasons.append(f"{len({a.type for a in chain})} tipos de alerta distintos")
            if len(tactics) >= 2:
                score += 10
                reasons.append(f"varias tácticas ATT&CK: {', '.join(tactics)}")
            if iocm:
                score += 20
                reasons.append(f"coincidencia con IOC ({iocm[0]['source']})")
            if asset and asset.get("criticality") == "alta":
                score += 15
                reasons.append(f"activo crítico ({asset.get('owner', 'sin dueño')})")
            if asset and str(asset.get("internet_facing")).lower() in ("true", "si", "sí", "1"):
                score += 5
                reasons.append("expuesto a internet")
            score = min(score, 100)
            sev = "critica" if score >= 85 else "alta" if score >= 60 else "media" if score >= 30 else "baja"
            iid = "INC-" + hashlib.sha256(f"{entity}|{chain[0].time}".encode()).hexdigest()[:10]
            incidents.append(Incident(id=iid, entity=entity, first_seen=chain[0].time, last_seen=chain[-1].time, alerts=chain,
                                      severity=sev, score=score, tactics=tactics, ioc_matches=iocm, asset=asset, reasons=reasons))
    return sorted(incidents, key=lambda i: -i.score)


# ------------------------------------------------------------------ vulnerabilidades
SLA_DAYS = {"P1": 7, "P2": 30, "P3": 90, "P4": 180}


def prioritize(v: Vulnerability, kev: set[str], epss: dict[str, float], assets: dict[str, dict]) -> Vulnerability:
    """Prioridad basada en explotación real (KEV de CISA, EPSS de FIRST), exposición y criticidad, no solo CVSS."""
    a = assets.get(v.asset, {})
    v.kev = v.kev or v.cve in kev
    v.epss = v.epss if v.epss is not None else epss.get(v.cve)
    v.internet_facing = v.internet_facing or str(a.get("internet_facing")).lower() in ("true", "si", "sí", "1")
    v.criticality = a.get("criticality", v.criticality)
    reasons = []
    if v.kev:
        reasons.append("explotada activamente (CISA KEV)")
    if v.epss is not None and v.epss >= 0.1:
        reasons.append(f"EPSS {v.epss:.2f}")
    if v.internet_facing:
        reasons.append("expuesta a internet")
    if v.criticality == "alta":
        reasons.append("activo crítico")
    if v.kev and (v.internet_facing or v.criticality == "alta"):
        p = "P1"
    elif v.kev or (v.epss or 0) >= 0.1 or (v.cvss >= 9 and v.internet_facing):
        p = "P2"
    elif v.cvss >= 7 or v.criticality == "alta":
        p = "P3"
    else:
        p = "P4"
    v.priority, v.sla_days, v.reasons = p, SLA_DAYS[p], reasons or [f"CVSS {v.cvss}"]
    return v
