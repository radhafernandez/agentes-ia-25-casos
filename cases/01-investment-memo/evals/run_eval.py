"""Evaluación del caso 1 contra el golden set.

Modos:
  --mode replay  (por defecto, CI sin credenciales): usa respuestas grabadas para probar la
                 mecánica completa del pipeline, la verificación y las métricas.
  --mode live    usa el proveedor de la nube configurado en AGENT_CLOUD y mide la calidad real
                 del modelo. Se ejecuta en el pipeline de despliegue antes de promover a prod.

Umbrales (bloquean el despliegue si no se cumplen):
  exactitud de ingresos y EBITDA del último periodo = 100 %
  deuda neta calculada = 100 %
  recall de riesgos clave >= 90 %
  tasa de verificación de afirmaciones >= 85 % (live)

Uso:  python evals/run_eval.py --golden evals/golden_set.sample.jsonl --mode live
Reemplace el archivo de ejemplo por 10 a 20 memos históricos reales con su data room.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from memo_agent import pipeline  # noqa: E402

from agentkit.documents import extract_local  # noqa: E402
from agentkit.evals import gate, load_jsonl, numeric_close, run_suite  # noqa: E402
from agentkit.providers import get_provider  # noqa: E402


def make_runner(mode: str):
    def run(inp: dict):
        folder = ROOT / inp["data_root"] / "deals" / inp["deal_id"] / "dataroom"
        docs = [extract_local(p) for p in sorted(folder.iterdir()) if p.is_file()]
        if mode == "replay":
            from tests.conftest import FINANCIALS, MARKET, MEMO, RISKS

            from agentkit.providers import FakeProvider

            llm = FakeProvider().add_json("ExtractedFinancials", FINANCIALS).add_json("RiskReport", RISKS).add_json("MarketReport", MARKET).add_json("InvestmentMemo", MEMO)
        else:
            llm = get_provider()
        return pipeline.run(pipeline.DealInput(inp["deal_id"], inp["company"], inp["thesis"], docs), llm)

    return run


def risk_recall(expected: dict, result) -> float:
    text = " ".join((r.title + " " + r.description).lower() for r in result.risks.risks)
    kws = expected["risk_keywords"]
    return sum(1 for k in kws if k.lower() in text) / len(kws)


SCORERS = {
    "ingresos_ultimo_periodo": lambda e, r: numeric_close(e["revenue_last"], r.financials.periods[-1].revenue),
    "ebitda_ultimo_periodo": lambda e, r: numeric_close(e["ebitda_last"], r.financials.periods[-1].ebitda),
    "deuda_neta": lambda e, r: numeric_close(e["net_debt_last"], r.metrics[-1].net_debt),
    "unidad_y_moneda": lambda e, r: float(e["unit"] == r.financials.unit and e["currency"] == r.financials.currency),
    "recall_riesgos": risk_recall,
    "tasa_verificacion": lambda e, r: r.verification_rate,
}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    args = ap.parse_args()
    thresholds = {
        "ingresos_ultimo_periodo": 1.0,
        "ebitda_ultimo_periodo": 1.0,
        "deuda_neta": 1.0,
        "unidad_y_moneda": 1.0,
        "recall_riesgos": 0.9,
        # En replay el memo grabado incluye una cifra falsa a propósito; el umbral real aplica en live.
        "tasa_verificacion": 0.85 if args.mode == "live" else 0.5,
    }
    report = run_suite(load_jsonl(args.golden), make_runner(args.mode), SCORERS, thresholds)
    gate(report)
