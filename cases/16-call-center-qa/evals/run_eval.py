"""Evaluación del caso 16 (concordancia con QA humano).

Umbrales: concordancia en criterios objetivos >= 90 %, subjetivos >= 80 % (metas de la ficha), fallas críticas idénticas
a las de QA 100 %, riesgos esperados detectados 100 %, puntaje dentro de +/- 5 puntos del de QA >= 90 %.
Los criterios en revisión no cuentan como desacuerdo (quedan para el analista).

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con qa/scorecard.yaml y qa/transcripts>
Golden set real: 200 interacciones ya evaluadas por QA, con el puntaje y las respuestas por criterio.
"""

from __future__ import annotations

import argparse
import json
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
    from qa_agent import app

    tmp = Path(tempfile.mkdtemp())
    shutil.copytree(data_root, tmp, dirs_exist_ok=True)
    store = LocalStore(tmp)
    app.run_ingest({}, store)
    if mode == "replay":
        from tests.conftest import make_llm

        llm = make_llm()
    else:
        llm = get_provider()

    def run(inp: dict):
        app.run_evaluate({"interaction_id": inp["interaction_id"]}, store, llm)
        key = [k for k in store.list("qa/evaluations/") if k.endswith(f"/{inp['interaction_id']}.json")][0]
        return json.loads(store.get(key))

    return run


def _agree(kind):
    def f(e, a):
        pairs = [(x["answer"], e["labels"][x["criterion_id"]]) for x in a["results"]
                 if x["type"] == kind and x["answer"] != "revision" and x["criterion_id"] in e["labels"]]
        return sum(p == q for p, q in pairs) / len(pairs) if pairs else 1.0
    return f


SCORERS = {
    "concordancia_objetivos": _agree("objetivo"),
    "concordancia_subjetivos": _agree("subjetivo"),
    "fallas_criticas": lambda e, a: float(sorted(a["critical_fail"]) == sorted(e["critical_fail"])),
    "riesgos": lambda e, a: (len(set(e["risks"]) & {r["type"] for r in a["risks"]}) / len(e["risks"])) if e["risks"] else 1.0,
    "puntaje": lambda e, a: float(a["score"] is not None and abs(a["score"] - e["score"]) <= 5),
}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode, Path(args.data_root)), SCORERS,
                   {"concordancia_objetivos": 0.9, "concordancia_subjetivos": 0.8, "fallas_criticas": 1.0, "riesgos": 1.0, "puntaje": 0.9}))
