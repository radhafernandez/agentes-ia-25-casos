"""Evaluación del caso 18.

Umbrales: calendario exacto (día, ventana y procedimientos por visita) 100 %, criterios extraídos 100 %, cambios de la
enmienda detectados y sin falsos 100 %, preguntas con respuesta correcta o escalamiento 100 % y cero respuestas sin cita,
precalificación idéntica a la revisión del investigador 100 %.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con protocols/...>
Golden set real: 3 protocolos activos con enmiendas; dos coordinadores validan cada criterio y cada celda del calendario;
50 preguntas reales del sitio; lista de pacientes revisada por el investigador.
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
    from protocol_agent import app

    os.environ.setdefault("FHIR_SOURCE", "local")
    tmp = Path(tempfile.mkdtemp())
    shutil.copytree(data_root, tmp, dirs_exist_ok=True)
    store = LocalStore(tmp)
    if mode == "replay":
        from tests.conftest import make_llm

        llm = make_llm()
    else:
        llm = get_provider()
    app.run_check_new_versions({}, store, llm)

    def run(inp: dict):
        sid = inp["study_id"]
        if inp["type"] == "extraccion":
            return {"spec": json.loads(store.get(f"protocols/{sid}/{inp['version']}/salidas/spec.json"))["spec"]}
        if inp["type"] == "enmienda":
            return {"changes": json.loads(store.get(f"protocols/{sid}/{inp['version']}/salidas/cambios.json"))["changes"]}
        if inp["type"] == "pregunta":
            return app.run_ask({"study_id": sid, "question": inp["question"]}, store, llm)
        return app.run_prescreen({"study_id": sid, "patient_ids": inp["patient_ids"], "today": inp["today"]}, store)

    return run


def _calendar(e, a):
    if "visits" not in e:
        return 1.0
    got = {v["visit_id"]: (v["day"], v["window_minus"], v["window_plus"], sorted(v["procedures"])) for v in a["spec"]["visits"]}
    want = {k: (v[0], v[1], v[2], sorted(v[3])) for k, v in e["visits"].items()}
    return sum(got.get(k) == w for k, w in want.items()) / len(want)


def _criteria(e, a):
    if "criteria" not in e:
        return 1.0
    got = {c["id"]: c["rule"]["type"] for c in a["spec"]["criteria"]}
    return sum(got.get(k) == t for k, t in e["criteria"].items()) / len(e["criteria"]) if got.keys() == e["criteria"].keys() else 0.0


def _amendment(e, a):
    if "changes" not in e:
        return 1.0
    got = {(c["kind"], c["ref"], c["change"]) for c in a["changes"]}
    want = {tuple(x) for x in e["changes"]}
    return float(got == want)


def _qa(e, a):
    if "answerable" not in e:
        return 1.0
    ok = a["answerable"] == e["answerable"] and (not a["answerable"] or (a["citations"] and a["citations"][0]["page"] == e["page"]))
    return float(bool(ok))


SCORERS = {
    "calendario_exacto": _calendar,
    "criterios": _criteria,
    "enmienda": _amendment,
    "preguntas": _qa,
    "precalificacion": lambda e, a: float(a.get("candidates") == e["candidates"]) if "candidates" in e else 1.0,
}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode, Path(args.data_root)), SCORERS,
                   {"calendario_exacto": 1.0, "criterios": 1.0, "enmienda": 1.0, "preguntas": 1.0, "precalificacion": 1.0}))
