"""Esquemas del caso 9: alertas normalizadas, incidentes correlacionados, acciones propuestas y vulnerabilidades."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from agentkit.citations import Claim

SEVERITIES = ["informativa", "baja", "media", "alta", "critica"]


class Alert(BaseModel):
    id: str
    source: str
    time: str = Field(description="ISO 8601 UTC")
    severity: str
    title: str
    type: str
    resource: str | None = None
    principal: str | None = None
    src_ip: str | None = None
    dst_ip: str | None = None
    domain: str | None = None
    file_hash: str | None = None
    raw_ref: str | None = None


class Incident(BaseModel):
    id: str
    entity: str
    first_seen: str
    last_seen: str
    alerts: list[Alert]
    severity: str
    score: int
    tactics: list[str]
    ioc_matches: list[dict] = Field(default_factory=list)
    asset: dict | None = None
    reasons: list[str] = Field(default_factory=list)
    status: str = "abierto"


ActionType = Literal["isolate_host", "disable_user", "revoke_sessions", "block_ip", "rotate_keys", "snapshot_disk", "open_ticket"]


class ProposedAction(BaseModel):
    action: ActionType
    target: str = Field(description="Debe ser una entidad del incidente (recurso, usuario o IP)")
    rationale: str


class IncidentAnalysis(BaseModel):
    summary: str = Field(description="Qué pasó, en 3 a 5 oraciones, para el analista de turno")
    hypotheses: list[str] = Field(description="Explicaciones posibles, de más a menos probable")
    next_steps: list[Claim] = Field(description="Pasos de investigación o respuesta con cita al runbook")
    proposed_actions: list[ProposedAction] = Field(default_factory=list)
    false_positive_indicators: list[str] = Field(default_factory=list)


class Vulnerability(BaseModel):
    cve: str
    asset: str
    cvss: float
    epss: float | None = None
    kev: bool = False
    internet_facing: bool = False
    criticality: str = "media"
    priority: str = ""
    sla_days: int = 0
    reasons: list[str] = Field(default_factory=list)
