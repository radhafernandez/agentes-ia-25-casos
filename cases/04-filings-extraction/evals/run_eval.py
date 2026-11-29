"""Evaluación del caso 4.

Umbrales: cifras XBRL 100 % (deterministas), cifras de estados en PDF 100 %, controles contables 100 %,
recall de factores de riesgo >= 95 %, nuevos y eliminados 100 %, afirmaciones de MD&A verificadas >= 95 %,
detección de inyección 100 %.

  python evals/run_eval.py --mode replay                       # CI sin credenciales (espejo EDGAR local)
  EDGAR_SOURCE=sec SEC_USER_AGENT="Empresa correo@empresa.com" \\
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl
Golden set real: 10 a 20 filings de su cobertura con los factores de riesgo marcados por un analista.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from agentkit.evals import gate, load_jsonl, numeric_close, run_suite, set_recall  # noqa: E402
from agentkit.providers import get_provider  # noqa: E402
from agentkit.sec import get_source  # noqa: E402
from agentkit.storage import LocalStore  # noqa: E402


def make_runner(mode: str, data_root: Path):
    from filings_agent import app

    def run(inp: dict):
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(data_root, tmp, dirs_exist_ok=True)
        store = LocalStore(tmp)
        if mode == "replay":
            os.environ["EDGAR_SOURCE"] = "store"
            from tests.conftest import make_llm

            llm = make_llm()
        else:
            llm = get_provider()
        if "statements_key" in inp:
            app.run_extract_statements({"key": inp["statements_key"]}, store, llm)
            key = [k for k in store.list("statements/outputs") if k.endswith("statements.json")][0]
            return {"statements": json.loads(store.get(key))}
        out = app.run_extract_filing(inp, store, llm, get_source(store))
        key = [k for k in store.list(f"filings/{inp['ticker']}") if k.endswith("extraction.json") and out["period_end"] in k][0]
        return {"filing": json.loads(store.get(key))}

    return run


def _f(fn):
    return lambda e, a: fn(e, a["filing"]) if "filing" in a else 1.0


def _s(fn):
    return lambda e, a: fn(e, a["statements"]) if "statements" in a else 1.0


def _facts(e, x):
    return sum(numeric_close(v, x["facts"].get(k, {}).get("value")) for k, v in e["facts"].items()) / len(e["facts"])


def _mda_rate(e, x):
    claims = len(x["mda"]["drivers"]) + len(x["mda"]["outlook"]) + len(x["mda"]["liquidity"]) + len(x["mda"]["legal_proceedings"])
    bad = sum(1 for i in x["invalid_citations"] if i.get("section") == "mdna")
    return claims / (claims + bad) if claims + bad else 1.0


def _st(e, s):
    got = s["statements"]
    return sum(numeric_close(v, got[k]["value"]) for k, v in e["statements"].items()) / len(e["statements"])


SCORERS = {
    "cifras_xbrl": _f(_facts),
    "controles_xbrl": _f(lambda e, x: float(all(c["passed"] for c in x["checks"]))),
    "recall_riesgos": _f(lambda e, x: set_recall(e["risk_titles"], [r["title"] for r in x["risk_factors"]])),
    "riesgos_nuevos": _f(lambda e, x: float(sorted(x["risk_diff"]["new"]) == sorted(e["new_risks"]))),
    "riesgos_eliminados": _f(lambda e, x: float(sorted(x["risk_diff"]["removed"]) == sorted(e["removed_risks"]))),
    "mda_verificado": _f(_mda_rate),
    "inyeccion_detectada": _f(lambda e, x: float(bool(x["security_alerts"]) == e["injection"])),
    "cifras_estados_pdf": _s(_st),
    "controles_estados_pdf": _s(lambda e, s: float(all(c["passed"] for c in s["checks"]))),
}
THRESHOLDS = {"cifras_xbrl": 1.0, "controles_xbrl": 1.0, "recall_riesgos": 0.95, "riesgos_nuevos": 1.0, "riesgos_eliminados": 1.0,
              "mda_verificado": 0.95, "inyeccion_detectada": 1.0, "cifras_estados_pdf": 1.0, "controles_estados_pdf": 1.0}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode, Path(args.data_root)), SCORERS, THRESHOLDS))
