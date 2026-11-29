"""Controles de cumplimiento: barreras de información, lista restringida y disclaimers.

Barrera de información: el perfil sell no puede leer prefijos de banca de inversión ni de
la mesa propia; el perfil buy no puede leer borradores de research no publicados. Se aplica
en código (aquí) y además en IAM/políticas del bucket (infraestructura). Si cualquiera de las
dos capas niega, el acceso falla.
"""

from __future__ import annotations

import csv
import io

from agentkit.storage import BlobStore

from .schemas import ComplianceResult, Profile, ResearchNote

FORBIDDEN_PREFIXES = {
    Profile.sell: ("ib/", "buyside/", "mnpi/"),
    Profile.buy: ("research/drafts/", "mnpi/"),
}

REQUIRED_DISCLAIMERS = [
    "Este documento es un borrador de investigación sujeto a revisión de cumplimiento.",
    "No constituye una oferta ni una recomendación personalizada de inversión.",
    "Los rendimientos pasados no garantizan resultados futuros.",
]


class InformationBarrierError(PermissionError):
    pass


class BarrierStore(BlobStore):
    """Envoltura del almacenamiento que impide cruzar la barrera de información."""

    def __init__(self, inner: BlobStore, profile: Profile):
        self.inner, self.profile = inner, profile

    def _check(self, key: str) -> None:
        for prefix in FORBIDDEN_PREFIXES[self.profile]:
            if key.startswith(prefix):
                raise InformationBarrierError(f"Perfil {self.profile.value} sin acceso a {prefix}")

    def get(self, key: str) -> bytes:
        self._check(key)
        return self.inner.get(key)

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        self._check(key)
        return self.inner.put(key, data, content_type)

    def list(self, prefix: str = "") -> list[str]:
        self._check(prefix)
        return [k for k in self.inner.list(prefix) if not any(k.startswith(p) for p in FORBIDDEN_PREFIXES[self.profile])]


def restricted_tickers(store: BlobStore, key: str = "compliance/restricted_list.csv") -> set[str]:
    try:
        rows = csv.DictReader(io.StringIO(store.get(key).decode("utf-8")))
    except (FileNotFoundError, KeyError):
        return set()
    except Exception as exc:  # almacenamiento de la nube: objeto inexistente
        if "NoSuchKey" in repr(exc) or "NotFound" in repr(exc) or "BlobNotFound" in repr(exc):
            return set()
        raise
    return {r["ticker"].strip().upper() for r in rows if r.get("ticker")}


def check_note(note: ResearchNote, restricted: set[str]) -> ComplianceResult:
    is_restricted = note.ticker.upper() in restricted
    present = " ".join(note.disclaimers)
    missing = [d for d in REQUIRED_DISCLAIMERS if d not in present]
    reasons = []
    if is_restricted:
        reasons.append("Emisor en lista restringida: no se puede publicar research.")
    if missing:
        reasons.append("Faltan disclaimers obligatorios.")
    return ComplianceResult(restricted=is_restricted, missing_disclaimers=missing, blocked=bool(reasons), reasons=reasons)
