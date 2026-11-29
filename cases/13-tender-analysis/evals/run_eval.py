"""Evaluación del caso 13.

Umbrales: ranking idéntico al del comité 100 %, descalificaciones correctas 100 %, alertas esperadas detectadas (recall) >= 95 %,
puntaje total por oferente dentro de +/- 0.5 puntos >= 95 %, cero puntos técnicos asignados sin cita verificada.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con tenders/<id>/bases, bids y config.yaml>
Golden set real: 5 a 10 procesos ya adjudicados con el informe de evaluación firmado por el comité (ranking, descalificaciones y puntajes).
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

from agentkit.evals import gate, load_jsonl, run_suite, set_recall  # noqa: E402
from agentkit.providers import get_provider  # noqa: E402
from agentkit.storage import LocalStore  # noqa: E402


def make_runner(mode: str, data_root: Path):
    from tender_agent import app

    def run(inp: dict):
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(data_root, tmp, dirs_exist_ok=True)
        store = LocalStore(tmp)
        if mode == "replay":
            from tests.conftest import make_llm

            llm = make_llm()
        else:
            llm = get_provider()
        out = app.run_evaluate(inp, store, llm)
        key = [k for k in store.list(f"tenders/{inp['tender_id']}/outputs/") if k.endswith("resultado.json")][0]
        return {"out": out, "res": json.loads(store.get(key))}

    return run


def _results(a):
    return {r["bidder"]: r for r in a["res"]["results"]}


def _flags(e, a):
    got = {(b, kw) for b, r in _results(a).items() for kw in e["flags"].get(b, []) if any(kw in f for f in r["flags"])}
    want = {(b, kw) for b, kws in e["flags"].items() for kw in kws}
    return set_recall(want, got)


def _totals(e, a):
    res = _results(a)
    return sum(abs(res[b]["total"] - v) <= 0.5 for b, v in e["totals"].items()) / len(e["totals"])


def _no_uncited(e, a):
    res, issues = _results(a), a["res"]["issues"]
    uncited = [(b, x.split(":")[0]) for b, xs in issues.items() for x in xs if "cita no encontrada" in x]
    return float(all(res[b]["technical"].get(cid, 0) == 0 for b, cid in uncited if b in res))


SCORERS = {
    "ranking": lambda e, a: float([r["bidder"] for r in a["out"]["ranking"]] == e["ranking"]),
    "descalificadas": lambda e, a: float(sorted(b for b, r in _results(a).items() if r["disqualified"]) == sorted(e["disqualified"])),
    "alertas": _flags,
    "puntajes": _totals,
    "sin_cita": _no_uncited,
}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode, Path(args.data_root)), SCORERS,
                   {"ranking": 1.0, "descalificadas": 1.0, "alertas": 0.95, "puntajes": 0.95, "sin_cita": 1.0}))
