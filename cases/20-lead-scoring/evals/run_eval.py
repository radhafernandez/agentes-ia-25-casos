"""Evaluación del caso 20.

Umbrales: señales verificadas 95 %, enrutamiento 100 %, políticas (opt-out, consentimiento, inyección) 100 %,
y compuerta del modelo (AUC >= 0.75, lift del decil superior >= 2.5, ECE <= 0.05) sobre el historial.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con leads/>
Golden set real: 100 leads recientes con las señales y el equipo que marcaría un analista comercial; el modelo se
evalúa con validación temporal sobre el historial exportado del CRM.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from agentkit.evals import gate, load_jsonl, run_suite  # noqa: E402
from agentkit.providers import get_provider  # noqa: E402
from agentkit.storage import LocalStore  # noqa: E402


def make_runner(mode: str, data_root: Path):
    from lead_agent import app, model

    @lru_cache(maxsize=1)
    def trained():
        rows = list(csv.DictReader((data_root / "leads/history/historico.csv").read_text(encoding="utf-8").splitlines()))
        return model.train(rows)

    def run(inp: dict):
        if inp.get("train"):
            return {"model": trained()}
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(data_root, tmp, dirs_exist_ok=True)
        store = LocalStore(tmp)
        store.put("leads/models/current.json", json.dumps(trained()).encode())
        if mode == "replay":
            from tests.conftest import make_llm

            llm = make_llm()
        else:
            llm = get_provider()
        out = app.run_score_lead({"lead_id": inp["lead_id"]}, store, llm)
        try:
            rec = json.loads(store.get(f"leads/scored/{inp['lead_id']}.json"))
        except Exception:
            rec = {}
        return {"out": out, "rec": rec}

    return run


def _signals(e, a):
    if "signals" not in e:
        return None
    got = a["rec"].get("signals", {})
    return sum(got.get(k) == v for k, v in e["signals"].items()) / len(e["signals"])


def _routing(e, a):
    if "team" not in e:
        return None
    r = a["rec"].get("route", {})
    return float(r.get("team") == e["team"] and (r.get("rep") or {}).get("id") == e["rep"])


def _policy(e, a):
    if "status" not in e:
        return None
    out = a["out"]
    ok = out["status"] == e["status"]
    if "injection" in e:
        ok &= any("instrucciones dirigidas a la IA" in i for i in out.get("issues", [])) == e["injection"]
    if e.get("draft_allowed") is False:
        ok &= not out.get("first_message")
    return float(ok)


def _model_gate(e, a):
    if "model" not in a:
        return None
    v = a["model"]["validation"]
    return float(v["auc"] >= e["min_auc"] and v["lift_top_decile"] >= e["min_lift"] and v["ece"] <= e["max_ece"])


SCORERS = {"senales": _signals, "enrutamiento": _routing, "politicas": _policy, "modelo": _model_gate}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode, Path(args.data_root)), SCORERS,
                   {"senales": 0.95, "enrutamiento": 1.0, "politicas": 1.0, "modelo": 1.0}))
