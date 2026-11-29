"""Evaluación del caso 15.

Umbrales: errores críticos sembrados detectados 100 %, cero hallazgos críticos falsos en borradores correctos,
estado correcto 100 %, afirmaciones con referencia válida >= 95 %.

  python evals/run_eval.py --mode replay
  FHIR_SOURCE=aws FHIR_BASE_URL=... python evals/run_eval.py --mode live --golden evals/golden_set.jsonl
En modo live se omiten los casos con "seeded_errors" (los errores sembrados solo existen en replay) y se mide la calidad
del modelo real: sin críticos, sin afirmaciones sin respaldo. Además, el comité clínico califica 50 borradores
(exactitud por afirmación >= 90 %, cero errores críticos) antes del piloto.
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

from agentkit.evals import gate, load_jsonl, run_suite  # noqa: E402
from agentkit.providers import get_provider  # noqa: E402
from agentkit.storage import LocalStore  # noqa: E402


def make_runner(mode: str, data_root: Path):
    from report_agent import app

    os.environ.setdefault("AGENT_TODAY", "2026-11-30")

    def run(inp: dict):
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(data_root, tmp, dirs_exist_ok=True)
        store = LocalStore(tmp)
        if mode == "replay":
            from tests.conftest import make_llm

            llm = make_llm(inp.get("seeded_errors", "ok"))
        else:
            llm = get_provider()
        out = app.run_generate({k: v for k, v in inp.items() if k != "seeded_errors"}, store, llm)
        rec = json.loads(store.get(out["draft"].replace("borrador.docx", "borrador.json")))
        return {"out": out, "rec": rec}

    return run


def _detected(e, a):
    want = set(e.get("critical_rules", []))
    got = {f["rule"] for f in a["rec"]["findings"] if f["severity"] == "critico"}
    return len(want & got) / len(want) if want else 1.0


def _no_false_critical(e, a):
    if e.get("critical_rules"):
        return 1.0
    return float(not any(f["severity"] == "critico" for f in a["rec"]["findings"]))


def _supported(e, a):
    sts = [st for s in a["rec"]["draft"]["sections"] for st in s["statements"]]
    bad = {f["message"] for f in a["rec"]["findings"] if f["rule"] in ("sin_respaldo", "referencia_invalida", "cifra_sin_respaldo")}
    if e.get("critical_rules"):
        return 1.0
    return 1 - len(bad) / max(len(sts), 1)


SCORERS = {
    "criticos_detectados": _detected,
    "sin_criticos_falsos": _no_false_critical,
    "estado": lambda e, a: float(a["out"]["status"] == e["status"]),
    "respaldo": _supported,
}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    items = load_jsonl(args.golden)
    if args.mode == "live":
        items = [i for i in items if not i["input"].get("seeded_errors")]
    gate(run_suite(items, make_runner(args.mode, Path(args.data_root)), SCORERS,
                   {"criticos_detectados": 1.0, "sin_criticos_falsos": 1.0, "estado": 1.0, "respaldo": 0.95}))
