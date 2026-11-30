"""Variables del modelo, calculadas en código a partir del lead, la firmografía y las señales verificadas.

El modelo nunca ve el país ni la región: se reservan para la auditoría de segmentos (un modelo que los usara
podría penalizar regiones sin justificación comercial).
"""

from __future__ import annotations

import math
import re
import unicodedata

CATEGORICAL = ["source", "industry", "seniority", "timeline", "decision_role"]
NUMERIC = ["log_employees", "employees_unknown", "pages_viewed", "demo_requested", "email_engagement", "budget_mentioned"]
LABELS = {
    "source": "fuente", "industry": "sector", "seniority": "nivel del cargo", "timeline": "plazo de compra",
    "decision_role": "rol en la decisión", "log_employees": "tamaño de la empresa", "employees_unknown": "tamaño desconocido",
    "pages_viewed": "páginas visitadas", "demo_requested": "pidió demo", "email_engagement": "interacción con correos",
    "budget_mentioned": "mencionó presupuesto",
}
REGIONS = {"DO": "caribe", "PR": "caribe", "JM": "caribe", "HT": "caribe", "CU": "caribe", "MX": "mexico", "CO": "andina",
           "PE": "andina", "EC": "andina", "BO": "andina", "VE": "andina", "US": "norteamerica", "CA": "norteamerica"}
_SENIORITY = [
    ("estudiante", r"\b(estudiante|student|practicante|intern)\b"),
    ("c_level", r"\b(ceo|cfo|cto|coo|cio|ciso|chief|presidente|president|vicepresidente|vice president|vp|director general|gerente general|owner|due[nñ]o|fundador|founder)\b"),
    ("director", r"\b(director|directora|head|jefe de area)\b"),
    ("gerente", r"\b(gerente|manager|jefe|jefa|coordinador|coordinadora|lead)\b"),
]


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKD", (text or "").lower()).encode("ascii", "ignore").decode()


def seniority(title: str) -> str:
    t = _norm(title)
    for level, pattern in _SENIORITY:
        if re.search(pattern, t):
            return level
    return "analista"


def size_band(employees) -> str:
    if employees in (None, ""):
        return "desconocido"
    e = float(employees)
    return "1-49" if e < 50 else "50-249" if e < 250 else "250-999" if e < 1000 else "1000+"


def from_lead(lead: dict, firmo: dict | None, signals: dict) -> dict:
    """Fila de variables crudas de un lead nuevo (mismas columnas que el histórico)."""
    firmo = firmo or {}
    return {
        "source": lead.get("source") or "desconocido",
        "industry": firmo.get("industry") or "desconocido",
        "seniority": seniority(lead.get("title", "")),
        "timeline": signals.get("timeline", "desconocido"),
        "decision_role": signals.get("decision_role", "desconocido"),
        "employees": firmo.get("employees", ""),
        "pages_viewed": int(lead.get("pages_viewed") or 0),
        "demo_requested": int(bool(lead.get("demo_requested"))),
        "email_engagement": float(lead.get("email_engagement") or 0),
        "budget_mentioned": int(bool(signals.get("budget_mentioned"))),
        "country": lead.get("country") or firmo.get("country") or "",
        "region": REGIONS.get((lead.get("country") or firmo.get("country") or "").upper(), "otra"),
    }


def numeric(row: dict, employees_median: float) -> dict[str, float]:
    known = row.get("employees") not in (None, "")
    emp = float(row["employees"]) if known else employees_median
    return {
        "log_employees": math.log1p(emp),
        "employees_unknown": 0.0 if known else 1.0,
        "pages_viewed": float(min(int(row.get("pages_viewed") or 0), 50)),
        "demo_requested": float(int(row.get("demo_requested") or 0)),
        "email_engagement": float(row.get("email_engagement") or 0),
        "budget_mentioned": float(int(row.get("budget_mentioned") or 0)),
    }
