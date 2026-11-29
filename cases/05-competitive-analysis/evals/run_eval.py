"""Evaluación del caso 5.

Umbrales: variaciones de precio 100 % (calculadas en código sobre precios citados), recall de tipos de señal >= 90 %,
impacto 100 %, inyección detectada 100 %, benchmark XBRL 100 %, afirmaciones del digest verificadas >= 95 % (live).

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --data-root <carpeta con config/, web/fixtures/ con dos versiones reales>
Golden set real: capture dos versiones de las páginas de sus competidores con una o dos semanas de diferencia
y anote a mano las variaciones y señales esperadas.
"""

from __future__ import annotations

import argparse
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from agentkit.evals import gate, load_jsonl, numeric_close, run_suite, set_recall  # noqa: E402
from agentkit.providers import get_provider  # noqa: E402
from agentkit.sec import StoreEdgarSource  # noqa: E402
from agentkit.storage import LocalStore  # noqa: E402


def make_runner(mode: str, data_root: Path):
    from competitive_agent import app, pipeline
    from competitive_agent.watch import StoreFetcher

    def run(inp: dict):
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(data_root, tmp, dirs_exist_ok=True)
        store = LocalStore(tmp)
        if mode == "replay":
            from tests.conftest import make_llm

            llm = make_llm()
        else:
            llm = get_provider()
        app.run_scan({"ts": "20261101T120000Z"}, store, llm, StoreFetcher(store, inp["index_before"]))
        scan = app.run_scan({"ts": "20261108T120000Z"}, store, llm, StoreFetcher(store, inp["index_after"]))
        now = datetime(2026, 11, 10, 12, tzinfo=UTC)
        dig = app.run_digest({"days": 7, "refresh_benchmark": False}, store, llm, now=now)
        bench = app.run_benchmark({}, store, StoreEdgarSource(store))
        signals = pipeline.load_signals(store, datetime(2026, 11, 1, tzinfo=UTC))
        changes = pipeline.load_price_changes(store, "20261101T000000Z")
        return {"scan": scan, "digest": dig, "bench": bench, "signals": signals, "changes": changes}

    return run


def _fmt(v):
    return "" if v is None else f"{v:g}"


def _changes(e, a):
    got = [f"{c.competitor}|{c.product}|{_fmt(c.old)}|{_fmt(c.new)}" for c in a["changes"]]
    return float(sorted(got) == sorted(e["price_changes"]))


def _types(e, a):
    scores = [set_recall(types, [s.type.value for s in a["signals"] if s.competitor == comp]) for comp, types in e["signal_types"].items()]
    return sum(scores) / len(scores)


def _impacts(e, a):
    ok = [all(s.impact == imp for s in a["signals"] if f"{s.competitor}|{s.type.value}" == k) for k, imp in e["impacts"].items()]
    return sum(ok) / len(ok)


def _digest(e, a):
    d = a["digest"]
    total = d["highlights"] + d["unverified"]
    return d["highlights"] / total if total else 1.0


SCORERS = {
    "variaciones_precio": _changes,
    "tipos_de_senal": _types,
    "impacto": _impacts,
    "inyeccion_detectada": lambda e, a: set_recall(e["injection_docs"], [x["doc_id"] for x in a["scan"]["alerts"]]),
    "benchmark_xbrl": lambda e, a: sum(numeric_close(v, a["bench"].get(k, {}).get("revenue")) for k, v in e["benchmark_revenue"].items()) / len(e["benchmark_revenue"]),
    "digest_verificado": _digest,
}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    thresholds = {"variaciones_precio": 1.0, "tipos_de_senal": 0.9, "impacto": 1.0, "inyeccion_detectada": 1.0, "benchmark_xbrl": 1.0,
                  # En replay el digest grabado incluye una afirmación sin respaldo a propósito (se descarta); el umbral real aplica en live.
                  "digest_verificado": 0.95 if args.mode == "live" else 0.5}
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode, Path(args.data_root)), SCORERS, thresholds))
