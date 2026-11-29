"""Evaluación del caso 7.

Umbrales: violaciones de reglas 0 (100 %), brechas esperadas exactas, cobertura y costo dentro de lo esperado,
interpretación de solicitudes 100 % (tipo, persona, fechas, turno), solicitudes inválidas rechazadas 100 %.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl
Golden set real: 4 a 8 semanas históricas con el horario aprobado por el supervisor y 30 a 50 solicitudes reales
(mensajes de WhatsApp o correo anonimizados) con su interpretación correcta.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from agentkit.evals import gate, load_jsonl, run_suite  # noqa: E402
from agentkit.providers import get_provider  # noqa: E402
from agentkit.storage import LocalStore  # noqa: E402


def make_runner(mode: str, data_root: Path):
    from staffing_agent import app, data

    def run(inp: dict):
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(data_root, tmp, dirs_exist_ok=True)
        store = LocalStore(tmp)
        base = app.run_plan_week({"week_start": inp["week_start"]}, store)
        out = {"plan": base, "schedule": data.current_schedule(store, inp["week_start"]), "demand": data.demand(store, inp["week_start"])}
        if "text" in inp:
            if mode == "replay":
                from tests.conftest import make_llm

                llm = make_llm()
            else:
                llm = get_provider()
            out["request"] = app.run_request({"text": inp["text"], "week_start": inp["week_start"]}, store, llm)
        return out

    return run


def _coverage(a):
    need = sum(s.headcount for s in a["demand"])
    return len(a["schedule"].assignments) / need if need else 1.0


def _plan_ok(e, a):
    if "gaps" not in e:
        return 1.0
    # Puede haber varias soluciones óptimas equivalentes: se exigen las brechas forzadas (sin elegibles)
    # y el número de brechas por sede y habilidad, no qué día exacto queda sin cubrir.
    gaps = a["plan"]["gaps"]
    ids = {g["shift_id"] for g in gaps}
    groups: dict[str, int] = {}
    for g in gaps:
        groups[f"{g['location']}|{g['skill']}"] = groups.get(f"{g['location']}|{g['skill']}", 0) + g["missing"]
    return float(set(e["gaps"]) <= ids and groups == e["gaps_by_group"] and _coverage(a) >= e["min_coverage"] and a["plan"]["total_cost"] <= e["max_cost"])


def _request_ok(e, a):
    if "request" not in a:
        return 1.0
    r = a["request"]
    if e.get("rejected"):
        return float(r.get("status") == "rechazada")
    p = r["parsed"]
    if p["kind"] != e["kind"]:
        return 0.0
    if e["kind"] == "ausencia":
        return float(p["absence"]["employee_id"] == e["employee_id"] and sorted(p["absence"]["dates"]) == e["dates"]
                     and r["changes_vs_previous"] <= e["max_changes"])
    s = p["shifts"][0]
    return float(all(s[k] == v for k, v in e["shift"].items()))


SCORERS = {
    "sin_violaciones": lambda e, a: float(not a["plan"]["violations"] and not a.get("request", {}).get("violations")),
    "plan_esperado": _plan_ok,
    "solicitud_interpretada": _request_ok,
}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode, Path(args.data_root)), SCORERS,
                   {"sin_violaciones": 1.0, "plan_esperado": 1.0, "solicitud_interpretada": 1.0}))
