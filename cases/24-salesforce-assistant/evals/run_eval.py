"""Evaluación del caso 24.

Métricas y umbrales:
  campos     exactitud de los campos propuestos tras una llamada: los esperados con su valor y ninguno de los que
             no corresponde (evidencia parafraseada, campo no editable, criterios incumplidos, nota con inyección)  100 %
  consultas  el compilador acepta lo permitido y rechaza objetos, campos y operadores no permitidos           100 %
  permisos   cada usuario ve lo suyo y lo de su equipo (jerarquía de roles de la org de prueba)                100 %
  higiene    hallazgos por oportunidad                                                                        100 %

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con sf/>
Golden set real (fase 1): 30 cuentas y 30 notas de llamadas de un sandbox, con los campos que un vendedor senior
actualizaría; en modo live las notas se leen de <data-root>/sf/notes y la org es el sandbox (SF_LOGIN_URL).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from agentkit.evals import gate, load_jsonl, run_suite  # noqa: E402
from agentkit.providers import get_provider  # noqa: E402
from agentkit.storage import LocalStore  # noqa: E402


def make_runner(mode: str, data_root: Path):
    from sf_agent import app, salesforce

    @cache
    def store():
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(data_root, tmp, dirs_exist_ok=True)
        return LocalStore(tmp)

    @cache
    def llm():
        if mode == "replay":
            from tests.conftest import make_llm

            return make_llm()
        return get_provider()

    @cache
    def hygiene():
        s = store()
        app.run_hygiene({}, s)
        rows = {}
        for k in s.list("sf/hygiene/"):
            if not k.endswith("resumen.json"):
                for o in json.loads(s.get(k))["opportunities"]:
                    rows[o["id"]] = [f.split(":")[0] for f in o["findings"]]
        return rows

    def run(inp: dict):
        s = store()
        data = json.loads(s.get("sf/org.json"))
        if "note" in inp:
            sf = salesforce.FakeOrg(data, inp["user"])
            notes = (data_root / "sf/notes" / inp["note"]).read_text(encoding="utf-8")
            p = app.post_call(inp["opportunity_id"], notes, sf, {"oid": "eval", "sf_user_id": inp["user"]}, s, llm())["proposal"]
            return {"fields": {c["field"]: c["new"] for c in p["changes"]}}
        if "spec" in inp:
            try:
                salesforce.compile_soql(inp["spec"], app._cfg(s)["queries"], 200, "005000000000002AAA")
                return {"allowed": True}
            except salesforce.SpecError:
                return {"allowed": False}
        if "read" in inp:
            try:
                salesforce.FakeOrg(data, inp["user"]).get("Opportunity", inp["read"], ["Id"])
                return {"visible": True}
            except salesforce.AccessDenied:
                return {"visible": False}
        return {"findings": hygiene().get(inp["hygiene"], [])}

    return run


def _fields(e, a):
    if "fields" not in a:
        return None
    ok = all(a["fields"].get(k) == v for k, v in e["fields"].items()) and not set(e["not_fields"]) & set(a["fields"])
    return float(ok)


SCORERS = {"campos": _fields,
           "consultas": lambda e, a: None if "allowed" not in e else float(a["allowed"] == e["allowed"]),
           "permisos": lambda e, a: None if "visible" not in e else float(a["visible"] == e["visible"]),
           "higiene": lambda e, a: None if "findings" not in e else float(set(a["findings"]) == set(e["findings"]))}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode, Path(args.data_root)), SCORERS,
                   {"campos": 1.0, "consultas": 1.0, "permisos": 1.0, "higiene": 1.0}))
