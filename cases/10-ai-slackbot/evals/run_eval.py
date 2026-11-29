"""Evaluación del caso 10.

Umbrales: intención correcta >= 95 %, respuestas con fuente verificada o "no encontré" correcto 100 %,
resúmenes sin puntos inventados 100 %, solicitudes enrutadas al equipo correcto >= 95 %.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con slackbot/kb y config>
Golden set real: 50 a 100 mensajes reales anonimizados de los canales de ayuda (preguntas, pedidos y saludos),
10 hilos con su resumen escrito por una persona y 20 preguntas cuya respuesta no está en la documentación.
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
    from slackbot_agent import app

    def run(inp: dict):
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(data_root, tmp, dirs_exist_ok=True)
        store = LocalStore(tmp)
        app._cache.clear()
        from tests.conftest import THREAD, make_llm

        llm = make_llm() if mode == "replay" else get_provider()
        event = {k: v for k, v in inp.items() if k != "thread"}
        if inp.get("thread"):
            event["thread_messages"] = THREAD
        return app.handle(event, store, llm).model_dump()

    return run


def _content(e, a):
    ok = a["kind"] == e["kind"]
    if "contains" in e:
        ok = ok and e["contains"] in a["text"]
    if "absent" in e:
        ok = ok and e["absent"] not in a["text"]
    if "source" in e:
        ok = ok and (any(e["source"] in s for s in a["sources"]) if e["source"] else not a["sources"])
    if "ticket_prefix" in e:
        ok = ok and bool(a["ticket_id"]) and a["ticket_id"].startswith(e["ticket_prefix"])
    return float(ok)


SCORERS = {"intencion": lambda e, a: float(a["kind"] == e["kind"]), "contenido": _content}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode, Path(args.data_root)), SCORERS, {"intencion": 0.95, "contenido": 1.0}))
