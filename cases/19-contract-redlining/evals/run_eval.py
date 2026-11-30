"""Evaluación del caso 19.

Umbrales: líneas rojas detectadas (recall) 100 %, precisión de líneas rojas >= 90 %, calificación por cláusula >= 90 %,
cláusulas obligatorias faltantes detectadas 100 %, integridad del redline (rechazar todo devuelve el original) 100 %.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con contracts/playbooks e inbox>
Golden set real: 30 contratos ya negociados con la calificación por cláusula del abogado; además, los abogados califican
la calidad del texto propuesto y la legibilidad del redline (escala 1 a 5).
"""

from __future__ import annotations

import argparse
import io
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
    from docx import Document

    from redline_agent import app, redline

    def run(inp: dict):
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(data_root, tmp, dirs_exist_ok=True)
        store = LocalStore(tmp)
        if mode == "replay":
            from tests.conftest import make_llm

            llm = make_llm()
        else:
            llm = get_provider()
        out = app.run_review({"contract_id": inp["contract_id"]}, store, llm)
        red = store.get(out["redline"])
        orig = [p.text for p in Document(io.BytesIO(store.get(f"contracts/inbox/{inp['contract_id']}.docx"))).paragraphs]
        return {"out": out, "intact": redline.resolved_text(red, accept=False) == orig}

    return run


def _ratings(a):
    return {c["clause_id"]: c["rating"] for c in a["out"]["clauses"]}


def _red_recall(e, a):
    want = {k for k, v in e["ratings"].items() if v == "linea_roja"}
    got = {k for k, v in _ratings(a).items() if v == "linea_roja"}
    return len(want & got) / len(want) if want else 1.0


def _red_precision(e, a):
    want = {k for k, v in e["ratings"].items() if v == "linea_roja"}
    got = {k for k, v in _ratings(a).items() if v == "linea_roja"}
    return len(want & got) / len(got) if got else 1.0


def _accuracy(e, a):
    got = _ratings(a)
    return sum(got.get(k, "aceptable") == v for k, v in e["ratings"].items()) / len(e["ratings"])


SCORERS = {
    "lineas_rojas_recall": _red_recall,
    "lineas_rojas_precision": _red_precision,
    "calificacion": _accuracy,
    "faltantes": lambda e, a: float(sorted(a["out"]["missing"]) == sorted(e["missing"])),
    "integridad_redline": lambda e, a: float(a["intact"]),
}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode, Path(args.data_root)), SCORERS,
                   {"lineas_rojas_recall": 1.0, "lineas_rojas_precision": 0.9, "calificacion": 0.9, "faltantes": 1.0, "integridad_redline": 1.0}))
