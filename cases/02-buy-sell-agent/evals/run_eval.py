"""Evaluación del caso 2.

Umbrales: KPIs extraídos 100 % exactos, guía 100 %, veredicto o bloqueo de cumplimiento 100 %,
verificación de afirmaciones >= 90 % (live).

  python evals/run_eval.py --mode replay            # CI sin credenciales
  python evals/run_eval.py --mode live --data-root <carpeta con releases/consensus/theses>
Reemplace el golden set por 2 trimestres de notas reales de su cobertura.
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from agentkit.evals import gate, load_jsonl, numeric_close, run_suite  # noqa: E402
from agentkit.providers import FakeProvider, get_provider  # noqa: E402
from agentkit.storage import LocalStore  # noqa: E402


def make_runner(mode: str, data_root: Path):
    from buysell_agent import app

    def run(inp: dict):
        os.environ["AGENT_PROFILE"] = inp["profile"]
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(data_root, tmp, dirs_exist_ok=True)
        store = LocalStore(tmp)
        if mode == "replay":
            from tests.conftest import EXTRACTION, NOTE, THESIS_CHECK

            llm = FakeProvider().add_json("EarningsExtraction", EXTRACTION).add_json("ThesisCheck", THESIS_CHECK).add_json("ResearchNote", NOTE)
        else:
            llm = get_provider()
        out = app.run_analysis({"ticker": inp["ticker"], "period": inp["period"]}, store=store, llm=llm)
        import json

        key = [k for k in store.list("outputs") if k.endswith("resultado.json")][0]
        return {"summary": out, "result": json.loads(store.get(key))}

    return run


def kpi(name):
    return lambda e, a: numeric_close(e[name], a["result"]["extraction"][name]["value"])


SCORERS = {
    "revenue": kpi("revenue"),
    "eps_diluted": kpi("eps_diluted"),
    "operating_income": kpi("operating_income"),
    "guia_ingresos": lambda e, a: numeric_close(e["guidance_revenue_low"], next((g["low"] for g in a["result"]["extraction"]["guidance"] if g["metric"] == "revenue"), None)),
    "veredicto_o_cumplimiento": lambda e, a: float(
        a["summary"]["verdict"] == e["verdict"] if "verdict" in e else a["summary"]["compliance_blocked"] == e["compliance_blocked"]
    ),
    "tasa_verificacion": lambda e, a: a["result"]["verification_rate"],
}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    thresholds = {k: 1.0 for k in SCORERS}
    thresholds["tasa_verificacion"] = 0.9
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode, Path(args.data_root)), SCORERS, thresholds))
