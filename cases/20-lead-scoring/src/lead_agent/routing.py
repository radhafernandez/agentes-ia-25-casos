"""Asignación determinista (leads/config/routing.yaml): vertical, territorio, carga y decil. El modelo no asigna."""

from __future__ import annotations

import hashlib
import json

import yaml


def load_rules(store) -> dict:
    return yaml.safe_load(store.get("leads/config/routing.yaml"))


def in_control_group(lead_id: str, pct: int) -> bool:
    """Asignación estable por hash: el mismo lead siempre cae en el mismo grupo."""
    return int(hashlib.sha256(lead_id.encode()).hexdigest(), 16) % 100 < pct


def team_for(rules: dict, features: dict) -> tuple[str, str]:
    emp = features.get("employees")
    for v in rules.get("verticals", []):
        if features.get("industry") in v["industries"] and emp not in (None, "") and float(emp) >= v.get("min_employees", 0):
            return v["team"], f"vertical {v['name']}"
    country = (features.get("country") or "").upper()
    for t in rules.get("territories", []):
        if country in t["countries"]:
            return t["team"], f"territorio {t['name']}"
    return rules["default_team"], "equipo por defecto"


def assign(rules: dict, features: dict, decile: int | None, store, commit: bool) -> dict:
    team, why = team_for(rules, features)
    try:
        load = json.loads(store.get("leads/state/load.json"))
    except Exception:
        load = {}
    reps = [r for r in rules["teams"][team] if load.get(r["id"], 0) < r["capacity"]]
    if not reps:
        return {"team": team, "rule": why, "rep": None, "reason": "equipo sin capacidad: queda en cola y se alerta"}
    if decile is not None and decile >= rules.get("senior_decile", 10) and any(r.get("senior") for r in reps):
        reps = [r for r in reps if r.get("senior")]
        why += ", decil superior a senior"
    rep = min(reps, key=lambda r: (load.get(r["id"], 0) / r["capacity"], r["id"]))
    if commit:
        load[rep["id"]] = load.get(rep["id"], 0) + 1
        store.put("leads/state/load.json", json.dumps(load).encode(), "application/json")
    return {"team": team, "rule": why, "rep": {k: rep[k] for k in ("id", "name", "email") if k in rep},
            "crm_user_id": rep.get("crm_user_id"), "reason": "menor carga relativa"}


def release(store, rep_id: str) -> None:
    """Un lead cerrado libera capacidad del vendedor."""
    try:
        load = json.loads(store.get("leads/state/load.json"))
    except Exception:
        return
    if load.get(rep_id, 0) > 0:
        load[rep_id] -= 1
        store.put("leads/state/load.json", json.dumps(load).encode(), "application/json")
