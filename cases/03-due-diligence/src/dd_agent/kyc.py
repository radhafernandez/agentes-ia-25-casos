"""Debida diligencia de contraparte (KYC/AML): listas de sanciones con coincidencia difusa,
PEP y medios adversos, con calificación de riesgo por reglas y revisión humana obligatoria
ante cualquier coincidencia.

Listas: descargue periódicamente las listas oficiales (OFAC SDN en CSV, Lista Consolidada de
la ONU, lista de la UE) y cárguelas al almacenamiento en kyc/lists/<nombre>.csv con columnas
name,program,entry_id (y aliases separados por ';' opcional). El proceso de actualización
programada se describe en el README.
"""

from __future__ import annotations

import csv
import io
import re
import unicodedata
from difflib import SequenceMatcher

from .schemas import KycResult, SanctionsHit

_LEGAL = re.compile(r"\b(s\.?r\.?l\.?|s\.?a\.?s?\.?|inc\.?|ltd\.?|llc|corp\.?|co\.?|sas|eirl|limited|company)\b", re.I)


def normalize_name(name: str) -> str:
    n = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    n = _LEGAL.sub(" ", n)
    return " ".join(sorted(re.findall(r"[a-z0-9]+", n)))


def similarity(a: str, b: str) -> float:
    na, nb = normalize_name(a), normalize_name(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    return SequenceMatcher(None, na, nb).ratio()


def load_list(name: str, data: bytes) -> list[dict]:
    rows = []
    for r in csv.DictReader(io.StringIO(data.decode("utf-8", errors="replace"))):
        names = [r.get("name", "")] + [a for a in (r.get("aliases") or "").split(";") if a.strip()]
        rows.append({"list": name, "names": [n.strip() for n in names if n.strip()], "program": r.get("program"), "entry_id": r.get("entry_id")})
    return rows


def screen(name: str, lists: list[dict], threshold: float = 0.88) -> list[SanctionsHit]:
    hits = []
    for entry in lists:
        best = max((similarity(name, n), n) for n in entry["names"]) if entry["names"] else (0.0, "")
        if best[0] >= threshold:
            hits.append(SanctionsHit(list_name=entry["list"], listed_name=best[1], score=round(best[0], 3), program=entry["program"], entry_id=entry["entry_id"]))
    return sorted(hits, key=lambda h: -h.score)


HIGH_RISK_COUNTRIES: set[str] = set()  # cárguelo desde su matriz de riesgo país vigente (ej. listas del GAFI)


def rate(name: str, country: str | None, hits: list[SanctionsHit], pep: bool | None, adverse: list[str]) -> KycResult:
    reasons = []
    rating = "bajo"
    if hits:
        rating = "alto"
        reasons.append(f"{len(hits)} posible(s) coincidencia(s) en listas de sanciones (máx. {hits[0].score:.0%}).")
    if pep:
        rating = "alto" if rating == "alto" else "medio"
        reasons.append("Persona expuesta políticamente o vinculada.")
    if country and country.upper() in HIGH_RISK_COUNTRIES:
        rating = "alto" if rating == "alto" else "medio"
        reasons.append(f"País de alto riesgo según matriz vigente: {country}.")
    if adverse:
        rating = "alto" if rating == "alto" else "medio"
        reasons.append(f"{len(adverse)} nota(s) de medios adversos para revisar.")
    if not reasons:
        reasons.append("Sin coincidencias en listas, sin PEP ni medios adversos identificados.")
    return KycResult(name=name, country=country, sanctions_hits=hits, pep=pep, adverse_media=adverse, risk_rating=rating,
                     rationale=reasons, requires_human_review=rating != "bajo" or bool(hits))
