"""Evaluación del caso 25.

Métricas y umbrales:
  exactitud      la respuesta (texto o tabla) contiene los valores que BI validó para esa pregunta y ese usuario  90 %
  verificacion   las respuestas con cifras sin respaldo se marcan y las respaldadas no                           100 %
  acceso         cada usuario ve solo los territorios que le corresponden (vendedor, supervisor, gerencia)       100 %
  resumen        clientes con caída por supervisor                                                               100 %

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl
En modo live las preguntas van al Cortex Agent real con un token por usuario de prueba: SNOWFLAKE_ACCOUNT_URL y
SNOWFLAKE_EVAL_TOKENS='{"jose.perez@empresa.com": "<PAT>", ...}' (tokens de acceso programático de usuarios de
prueba con el mismo rol y territorio que las personas reales; véase snowflake/README.md, sección 6).
Golden set real (fase 0): 100 preguntas de gerentes y vendedores con la respuesta que validó BI.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from datetime import date
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from agentkit.evals import gate, load_jsonl, run_suite  # noqa: E402
from agentkit.storage import LocalStore  # noqa: E402

AGENT = "VENTAS_IA.APP.ASISTENTE_VENTAS"
AS_OF = date(2026, 11, 30)


def make_runner(mode: str):
    from snow_agent import answers, app, snowflake

    @cache
    def store():
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(ROOT / "sample_data/snow/config", tmp / "snow/config")
        return LocalStore(tmp)

    @cache
    def weekly():
        from tests.conftest import make_llm

        s = store()
        app.run_weekly({"as_of": AS_OF.isoformat()}, s, make_llm(), snowflake.FakeSnowflake(ROOT / "sample_data", None, AS_OF))
        return s

    def client(login: str):
        if mode == "replay":
            return snowflake.FakeSnowflake(ROOT / "sample_data", login, AS_OF)
        tokens = json.loads(os.environ["SNOWFLAKE_EVAL_TOKENS"])
        return snowflake.CortexClient(os.environ["SNOWFLAKE_ACCOUNT_URL"], tokens[login], token_type="PROGRAMMATIC_ACCESS_TOKEN")

    def run(inp: dict):
        if "supervisor" in inp:
            rep = app.weekly_for(inp["supervisor"], weekly()) or {"clientes": []}
            return {"clientes": [c["cliente"] for c in rep["clientes"]]}
        parsed = answers.parse(client(inp["login"]).agent_run(AGENT, inp["question"]))
        cells = [str(v) for t in parsed["tables"] for r in t["rows"] for v in r if v is not None]
        terr = sorted({str(r[t["columns"].index("territorio")]) for t in parsed["tables"] if "territorio" in t["columns"] for r in t["rows"]})
        return {"text": parsed["text"], "cells": cells, "territorios": terr, **answers.verify(parsed, inp["question"])}

    return run


def _contains(e, a):
    if "contains" not in e:
        return None
    hay = " ".join([a["text"]] + a["cells"]).replace(",", "")
    return float(all(str(v).replace(",", "") in hay for v in e["contains"]))


SCORERS = {"exactitud": _contains,
           "verificacion": lambda e, a: None if "verified" not in e else float(a["verified"] == e["verified"]),
           "acceso": lambda e, a: None if "territorios" not in e else float(a["territorios"] == sorted(e["territorios"])),
           "resumen": lambda e, a: None if "clientes" not in e else float(a["clientes"] == e["clientes"])}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    args = ap.parse_args()
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode), SCORERS,
                   {"exactitud": 0.9, "verificacion": 1.0, "acceso": 1.0, "resumen": 1.0}))
