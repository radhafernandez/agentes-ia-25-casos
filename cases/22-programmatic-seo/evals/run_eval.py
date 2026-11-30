"""Evaluación del caso 22.

Métricas y umbrales:
  demanda       consulta -> combinación (o ninguna) con los sinónimos del config          100 %
  plan          decisión por combinación: crear, control, sin página, noindex             100 %
  verificacion  bloques del modelo que pasan todos los controles en uno o dos intentos      95 %
  controles     el verificador detecta cada error sembrado (cifra, sector, afirmación,     100 %
                raya larga, casi duplicado)

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con seo/>
Golden set real: 50 consultas reales etiquetadas, 30 combinaciones con su decisión esperada y 40 combinaciones para
redactar con el modelo de producción; la revisión editorial a ciegas de una muestra completa la medición (README).
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from agentkit.config import get_settings  # noqa: E402
from agentkit.evals import gate, load_jsonl, run_suite  # noqa: E402
from agentkit.providers import get_provider  # noqa: E402
from agentkit.storage import LocalStore  # noqa: E402


def make_runner(mode: str, data_root: Path):
    from seo_agent import app, dataset, demand, generate

    @lru_cache(maxsize=1)
    def ctx():
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(data_root, tmp, dirs_exist_ok=True)
        store = LocalStore(tmp)
        cfg = app._cfg(store)
        rows = dataset.load_listings(store)
        sectors = sorted({r["sector"] for r in rows})
        app.run_plan({"user": "eval"}, store)
        return store, cfg, cfg["page_types"][app.PAGE_TYPE], sectors, dataset.combos(rows), app._pages(store)

    @lru_cache(maxsize=1)
    def llm():
        if mode == "replay":
            from tests.conftest import make_llm

            return make_llm()
        return get_provider()

    def run(inp: dict):
        store, cfg, pt, sectors, stats, pages = ctx()
        if "query" in inp:
            return {"combo": demand.parse(inp["query"], cfg, sectors)}
        if "page_id" in inp:
            p = pages.get(inp["page_id"])
            return {"decision": p["status"] if p else "sin_pagina", "indexable": p and p.get("indexable")}
        data = stats[tuple(inp["combo"])]
        if "append" in inp or "duplicate_of" in inp:
            from tests.conftest import blocks_for

            blocks = blocks_for(dataset.facts(data))
            for k, extra in inp.get("append", {}).items():
                blocks[k] += extra
            others = {}
            if "duplicate_of" in inp:
                others["otra"] = generate.trigrams(" ".join(blocks_for(dataset.facts(stats[tuple(inp["duplicate_of"])])).values()))
            return {"issues": generate.check(blocks, data, cfg, pt, sectors, others)}
        blocks, issues, calls = generate.write(data, cfg, pt, sectors, {}, llm(), get_settings().fast_model_id)
        return {"issues": issues, "calls": calls}

    return run


def _demand(e, a):
    return None if "combo" not in e else float(tuple(a["combo"] or ()) == tuple(e["combo"] or ()))


def _plan(e, a):
    if "decision" not in e:
        return None
    return float(a["decision"] == e["decision"] and ("indexable" not in e or a["indexable"] == e["indexable"]))


def _verification(e, a):
    return None if "publishable" not in e else float((not a["issues"]) == e["publishable"])


def _controls(e, a):
    return None if "issue" not in e else float(any(e["issue"] in i for i in a["issues"]))


SCORERS = {"demanda": _demand, "plan": _plan, "verificacion": _verification, "controles": _controls}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode, Path(args.data_root)), SCORERS,
                   {"demanda": 1.0, "plan": 1.0, "verificacion": 0.95, "controles": 1.0}))
