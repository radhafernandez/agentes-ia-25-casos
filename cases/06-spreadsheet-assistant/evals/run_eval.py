"""Evaluación del caso 6.

Umbrales: resultado correcto 100 % (comparado con valores calculados de forma independiente), respuesta sin
cifras inventadas 100 %, gráfico cuando se pide 100 %.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con workbooks/inbox>
Golden set real: 20 a 30 preguntas frecuentes del equipo sobre sus libros reales, con la respuesta correcta
calculada por un analista (tabla dinámica o fórmula) y anotada como key_col/value_col/values.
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

from agentkit.evals import gate, load_jsonl, numeric_close, run_suite  # noqa: E402
from agentkit.providers import get_provider  # noqa: E402
from agentkit.storage import LocalStore  # noqa: E402


def make_runner(mode: str, data_root: Path):
    from sheets_agent import app

    def run(inp: dict):
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(data_root, tmp, dirs_exist_ok=True)
        store = LocalStore(tmp)
        if mode == "replay":
            from tests.conftest import make_llm

            llm = make_llm()
        else:
            llm = get_provider()
        out = app.run_analyze(inp, store, llm)
        from openpyxl import load_workbook

        wb = load_workbook(io.BytesIO(store.get(out["workbook"])))
        out["has_chart"] = any(ws._charts for ws in wb.worksheets)
        return out

    return run


def _correct(e, a):
    got = {}
    for r in a["preview"]:
        key = next((v for k, v in r.items() if k == e["key_col"]), None)
        val = next((v for k, v in r.items() if k == e["value_col"]), None)
        if key is None or val is None:  # el modelo pudo nombrar distinto la columna: toma la primera numérica
            key = list(r.values())[0]
            val = next((v for v in list(r.values())[1:] if isinstance(v, int | float)), None)
        got[key] = val
    exp = e["values"]
    return sum(numeric_close(v, got.get(k), rel_tol=1e-6) for k, v in exp.items()) / len(exp)


SCORERS = {
    "resultado_correcto": _correct,
    "respuesta_verificada": lambda e, a: float(a["verified"]),
    "grafico_si_se_pide": lambda e, a: float(a["has_chart"]) if e["chart"] else 1.0,
}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode, Path(args.data_root)), SCORERS,
                   {"resultado_correcto": 1.0, "respuesta_verificada": 1.0, "grafico_si_se_pide": 1.0}))
