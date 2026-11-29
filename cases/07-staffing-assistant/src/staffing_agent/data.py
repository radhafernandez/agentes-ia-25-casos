"""Lectura de los datos de planificación desde el almacenamiento (CSV y YAML exportados de RR. HH. o del WFM)."""

from __future__ import annotations

import csv
import io
import json

import yaml

from agentkit.storage import BlobStore

from .schemas import Employee, Rules, Schedule, Shift


def _rows(store: BlobStore, key: str) -> list[dict]:
    return list(csv.DictReader(io.StringIO(store.get(key).decode("utf-8-sig"))))


def _list(v: str) -> list[str]:
    return [x.strip() for x in (v or "").split(";") if x.strip()]


def employees(store: BlobStore) -> list[Employee]:
    return [Employee(id=r["id"], name=r["name"], skills=_list(r["skills"]), certifications=_list(r.get("certifications", "")),
                     locations=_list(r["locations"]), max_hours_week=float(r["max_hours_week"]), hourly_cost=float(r["hourly_cost"]),
                     contract=r.get("contract", "fijo")) for r in _rows(store, "staffing/employees.csv")]


def availability(store: BlobStore) -> dict[str, dict[str, tuple[str, str] | None]]:
    """staffing/availability.csv: employee_id,date,available(si/no),from,to"""
    out: dict[str, dict] = {}
    try:
        rows = _rows(store, "staffing/availability.csv")
    except Exception:
        return out
    for r in rows:
        ok = r["available"].strip().lower() in ("si", "sí", "yes", "1", "true")
        out.setdefault(r["employee_id"], {})[r["date"]] = (r.get("from") or "00:00", r.get("to") or "23:59") if ok else None
    return out


def demand(store: BlobStore, week_start: str) -> list[Shift]:
    return [Shift(id=r["id"], date=r["date"], start=r["start"], end=r["end"], location=r["location"], skill=r["skill"],
                  headcount=int(r["headcount"]), certification=r.get("certification") or None)
            for r in _rows(store, f"staffing/demand/{week_start}.csv")]


def save_demand(store: BlobStore, week_start: str, shifts: list[Shift]) -> None:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["id", "date", "start", "end", "location", "skill", "headcount", "certification"])
    w.writeheader()
    for s in shifts:
        w.writerow({**s.model_dump(), "certification": s.certification or ""})
    store.put(f"staffing/demand/{week_start}.csv", buf.getvalue().encode(), "text/csv")


def rules(store: BlobStore) -> Rules:
    try:
        raw = store.get("staffing/rules.yaml")
    except Exception:  # sin archivo: valores por defecto (Código de Trabajo dominicano)
        return Rules()
    return Rules(**(yaml.safe_load(raw) or {}))


def add_unavailability(store: BlobStore, employee_id: str, dates: list[str]) -> None:
    try:
        rows = _rows(store, "staffing/availability.csv")
    except Exception:
        rows = []
    rows = [r for r in rows if not (r["employee_id"] == employee_id and r["date"] in dates)]
    rows += [{"employee_id": employee_id, "date": d, "available": "no", "from": "", "to": ""} for d in dates]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=["employee_id", "date", "available", "from", "to"])
    w.writeheader()
    w.writerows(rows)
    store.put("staffing/availability.csv", buf.getvalue().encode(), "text/csv")


def current_schedule(store: BlobStore, week_start: str) -> Schedule | None:
    try:
        return Schedule.model_validate(json.loads(store.get(f"staffing/schedules/{week_start}/schedule.json")))
    except Exception:
        return None
