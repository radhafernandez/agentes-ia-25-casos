"""Motor de reglas del playbook: convierte extracciones en hallazgos de forma determinista."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import yaml

from .schemas import Extraction, Finding

SEVERITY_ORDER = {"roja": 0, "amarilla": 1, "verde": 2}


def load_playbook(path: str | Path | None = None) -> dict:
    p = Path(path) if path else Path(__file__).resolve().parents[2] / "playbook.yaml"
    if not p.exists():  # empaquetado: playbook junto al paquete
        p = Path(__file__).resolve().parent / "playbook.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def _months_until(value, today: date) -> float | None:
    try:
        d = date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None
    return (d.year - today.year) * 12 + (d.month - today.month) + (d.day - today.day) / 30


def _values(ext: Extraction, materiality: dict[str, float], threshold: float, today: date) -> tuple[dict, dict]:
    terms = ext.contract or ext.litigation
    vals, cites = {}, {}
    if terms is not None:
        for name, f in terms:
            if hasattr(f, "value"):
                vals[name] = f.value
                cites[name] = f.citation
    cp = (ext.classification.counterparty or "").strip().lower()
    share = next((v for k, v in materiality.items() if k.lower() == cp), None)
    vals["_material"] = share is not None and share > threshold
    vals["_months_to_expiry"] = _months_until(vals.get("expiry_date"), today)
    return vals, cites


def _ok(cond: dict, vals: dict) -> bool:
    v = vals.get(cond["field"])
    op = cond["op"]
    if op == "is_true":
        return v is True or (isinstance(v, str) and v.strip().lower() in ("true", "sí", "si", "yes"))
    if op == "is_false":
        return v is False or (isinstance(v, str) and v.strip().lower() in ("false", "no"))
    if op == "exists":
        return v not in (None, "")
    if op == "missing":
        return v in (None, "")
    if op == "eq":
        return v == cond["value"]
    if op in ("lt", "gt"):
        if v is None:
            return False
        return float(v) < float(cond["value"]) if op == "lt" else float(v) > float(cond["value"])
    if op == "contains":
        return v is not None and str(cond["value"]).lower() in str(v).lower()
    raise ValueError(f"Operador desconocido en playbook: {op}")


def evaluate(extractions: list[Extraction], playbook: dict, materiality: dict[str, float] | None = None, today: date | None = None) -> list[Finding]:
    today = today or date.today()
    materiality = materiality or {}
    threshold = float(playbook.get("materiality_threshold", 0.1))
    findings = []
    for ext in extractions:
        vals, cites = _values(ext, materiality, threshold, today)
        for rule in playbook["rules"]:
            if ext.classification.doc_type.value not in rule["applies_to"]:
                continue
            if all(_ok(c, vals) for c in rule["when"]):
                evidence = next((cites[c["field"]] for c in rule["when"] if cites.get(c["field"])), None)
                findings.append(
                    Finding(
                        rule_id=rule["id"], severity=rule["severity"], title=rule["title"], doc_id=ext.doc_id,
                        counterparty=ext.classification.counterparty, evidence=evidence, recommendation=rule["recommendation"],
                    )
                )
    return sorted(findings, key=lambda f: (SEVERITY_ORDER.get(f.severity, 9), f.rule_id, f.doc_id))
