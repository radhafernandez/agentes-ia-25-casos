"""Evaluación del caso 21.

Métricas y umbrales:
- deteccion (100 %): el verificador encuentra cada error sembrado en un borrador (sin fuente, cifra distinta, signos,
  oración larga, tratamiento, término preferido, afirmación regulada). Solo código: no depende del modelo.
- pipeline (100 %): tras redactar y corregir, sin hallazgos críticos y con al menos 80 % de afirmaciones verificadas.
- canales (100 %): versiones dentro de los límites de cada plataforma y sin cifras nuevas.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con writing/>
Golden set real: 10 briefs reales con sus fuentes y, para la evaluación ciega, piezas humanas aprobadas (evals/blind_review.py).
"""

from __future__ import annotations

import argparse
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
    from writer_agent import app, research

    def fresh():
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(data_root, tmp, dirs_exist_ok=True)
        return LocalStore(tmp)

    def llm():
        if mode == "replay":
            from tests.conftest import make_llm

            return make_llm()
        return get_provider()

    def run(inp: dict):
        store = fresh()
        if inp.get("seeded"):
            from tests.conftest import DRAFT_1

            brief = app._brief(store, inp["brief_id"])
            passages = research.passages(store, brief)
            sid = next((k for k, p in passages.items() if "62 %" in p["text"]), "S1")
            findings, _ = app._all_checks(DRAFT_1.replace("{S62}", sid), brief, app._style(store), passages, store, None, None)
            return {"rules": {f["rule"] for f in findings}}
        model = llm()
        app.run_plan({"brief_id": inp["brief_id"]}, store, model)
        app.run_approve_outline({"piece_id": inp["brief_id"], "approver": "eval"}, store)
        d = app.run_draft({"piece_id": inp["brief_id"]}, store, model)
        out = {"draft": d}
        if inp.get("channels"):
            # el editor corrige lo que el verificador marcó; en replay se usa la edición grabada
            if mode == "replay":
                from tests.test_writer import edited

                app.run_record_edit({"piece_id": inp["brief_id"], "markdown": edited(store), "editor": "eval"}, store, model)
            try:
                app.run_approve({"piece_id": inp["brief_id"], "approver": "eval"}, store)
                out["channels"] = app.run_adapt({"piece_id": inp["brief_id"]}, store, model)
            except PermissionError as e:
                out["channels"] = {"findings": [{"rule": "aprobacion_bloqueada", "message": str(e)}]}
        return out

    return run


def _deteccion(e, a):
    if "rules" not in e:
        return None
    return len(set(e["rules"]) & a["rules"]) / len(e["rules"])


def _pipeline(e, a):
    if "max_critical" not in e:
        return None
    s = a["draft"]["stats"]
    ratio = s["verified"] / s["claims"] if s["claims"] else 1.0
    return float(s["by_severity"]["critico"] <= e["max_critical"] and ratio >= e["min_verified_ratio"])


def _canales(e, a):
    if not e.get("channels_clean"):
        return None
    return float(not a["channels"]["findings"])


SCORERS = {"deteccion": _deteccion, "pipeline": _pipeline, "canales": _canales}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode, Path(args.data_root)), SCORERS,
                   {"deteccion": 1.0, "pipeline": 1.0, "canales": 1.0}))
