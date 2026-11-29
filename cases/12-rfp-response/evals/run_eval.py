"""Evaluación del caso 12.

Umbrales: requisitos extraídos (recall) >= 95 %, cumplimiento correcto >= 90 %, decisión correcta 100 %, fecha límite 100 %,
cero respuestas con cifras o fuentes sin respaldo marcadas como "cumple".

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con rfp/inbox, rfp/library y rfp/config.yaml>
Golden set real: 5 a 10 licitaciones pasadas con la matriz de cumplimiento final que presentó el equipo y la decisión tomada.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from agentkit.evals import gate, load_jsonl, run_suite  # noqa: E402
from agentkit.providers import get_provider  # noqa: E402
from agentkit.storage import LocalStore  # noqa: E402


def make_runner(mode: str, data_root: Path):
    from rfp_agent import app

    def run(inp: dict):
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(data_root, tmp, dirs_exist_ok=True)
        store = LocalStore(tmp)
        if mode == "replay":
            from tests.conftest import make_llm

            llm = make_llm()
        else:
            llm = get_provider()
        out = app.run_analyze(inp, store, llm, date(2026, 12, 7))
        key = [k for k in store.list(f"rfp/outputs/{inp['rfp_id']}/") if k.endswith("resultado.json")][0]
        return {"out": out, "res": json.loads(store.get(key))}

    return run


def _compliance(e, a):
    got = {x["requirement"]: x["compliance"] for x in a["res"]["answers"]}
    return sum(got.get(k) == v for k, v in e["compliance"].items()) / len(e["compliance"])


def _unsupported(e, a):
    bad = [x for x in a["res"]["answers"] if x["compliance"] == "cumple" and (x["issues"] or not (x["library_ids"] or x["doc_citations"]))]
    return float(not bad)


SCORERS = {
    "requisitos": lambda e, a: min(1.0, a["out"]["requirements"] / e["requirements_min"]),
    "cumplimiento": _compliance,
    "decision": lambda e, a: float(a["out"]["decision"] == e["decision"]),
    "fecha_limite": lambda e, a: float(a["out"]["due_date"] == e["due_date"]),
    "sin_respaldo": _unsupported,
}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode, Path(args.data_root)), SCORERS,
                   {"requisitos": 0.95, "cumplimiento": 0.9, "decision": 1.0, "fecha_limite": 1.0, "sin_respaldo": 1.0}))
