"""Evaluación del caso 8.

Umbrales: cobertura de objetivos 100 % (cada objetivo con al menos una pregunta válida), tasa de preguntas aceptadas
por el control de calidad >= 70 % (live), tutor con cita válida o escalamiento correcto 100 %, hechos clave presentes.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con training/sources>
Golden set real: 30 dudas frecuentes del personal (de supervisores o del canal interno) con la respuesta correcta
y 10 preguntas fuera de alcance que deben escalarse.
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

from agentkit.evals import gate, load_jsonl, run_suite  # noqa: E402
from agentkit.providers import get_provider  # noqa: E402
from agentkit.storage import LocalStore  # noqa: E402


def make_runner(mode: str, data_root: Path):
    from training_agent import app

    def run(inp: dict):
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(data_root, tmp, dirs_exist_ok=True)
        store = LocalStore(tmp)
        if mode == "replay":
            from tests.conftest import make_llm

            llm = make_llm()
        else:
            llm = get_provider()
        if "build" in inp:
            out = app.run_build_course({"course_id": inp["build"]}, store, llm)
            raw = json.loads(store.get(f"training/courses/{inp['build']}/course.json"))["course"]
            return {"build": out, "course": raw}
        return {"tutor": app.get_answer(inp["tutor"], inp["course"], store, llm).model_dump()}

    return run


def _coverage(e, a):
    if "course" not in a:
        return 1.0
    objs = [o for m in a["course"]["modules"] for o in m["plan"]["objectives"]]
    covered = {q["objective"] for m in a["course"]["modules"] for q in m["content"]["questions"]}
    return sum(o in covered for o in objs) / len(objs) if objs else 0.0


def _accept_rate(e, a):
    if "build" not in a:
        return 1.0
    b = a["build"]
    rejected_q = sum(1 for r in a["course"]["rejected"] if "question" in r)
    ok = b["modules"] >= e["min_modules"] and b["questions"] >= e["min_questions"]
    return (b["questions"] / (b["questions"] + rejected_q)) if ok else 0.0


def _tutor(e, a):
    if "tutor" not in a:
        return 1.0
    t = a["tutor"]
    if t["escalate"] != e["escalate"]:
        return 0.0
    if e["escalate"]:
        return 1.0
    return float(bool(t["citations"]) and e.get("must_contain", "") in t["answer"])


SCORERS = {"cobertura_objetivos": _coverage, "preguntas_aceptadas": _accept_rate, "tutor_fundamentado": _tutor}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode, Path(args.data_root)), SCORERS,
                   {"cobertura_objetivos": 1.0, "preguntas_aceptadas": 0.7, "tutor_fundamentado": 1.0}))
