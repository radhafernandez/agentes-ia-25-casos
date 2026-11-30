"""Evaluación del caso 17.

Umbrales: errores sembrados detectados 100 % (medicamento o dosis no dichos, alergia, cifra, negación, diagnóstico sin
respaldo), cero críticos falsos en notas correctas, estado correcto 100 %, consultas sin consentimiento no procesadas 100 %,
afirmaciones con respaldo >= 95 %.

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <consultas simuladas transcritas>
En modo live se omiten los casos con seeded_errors. Antes del piloto, el comité califica 50 notas con una rúbrica
adaptada de PDQI-9 (exactitud, completitud, concisión) y cuenta alucinaciones y omisiones críticas por 100 notas.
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
    from soap_agent import app

    os.environ.setdefault("FHIR_SOURCE", "local")

    def run(inp: dict):
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(data_root, tmp, dirs_exist_ok=True)
        store = LocalStore(tmp)
        app.run_ingest({}, store)
        if mode == "replay":
            from tests.conftest import make_llm

            llm = make_llm(inp.get("seeded_errors", "ok"))
        else:
            llm = get_provider()
        try:
            out = app.run_generate({"encounter_id": inp["encounter_id"]}, store, llm)
        except PermissionError:
            return {"status": "sin_consentimiento", "findings": [], "note": None}
        rec = json.loads(store.get(out["draft"].replace("borrador.docx", "borrador.json")))
        return {"status": out["status"], "findings": out["findings"], "note": rec["note"]}

    return run


def _detected(e, a):
    want = set(e.get("rules", []))
    return len(want & {f["rule"] for f in a["findings"]}) / len(want) if want else 1.0


def _supported(e, a):
    if not a["note"] or e.get("rules"):
        return 1.0
    sts = [s for k in ("subjective", "objective", "assessment", "plan", "patient_summary") for s in a["note"][k]]
    bad = [f for f in a["findings"] if f["rule"] in ("sin_respaldo", "referencia_invalida", "cifra_no_dicha", "negacion_invertida")]
    return 1 - len(bad) / max(len(sts), 1)


SCORERS = {
    "errores_detectados": _detected,
    "sin_criticos_falsos": lambda e, a: 1.0 if e.get("rules") else float(not any(f["severity"] == "critico" for f in a["findings"])),
    "estado": lambda e, a: float(a["status"] == e["status"]),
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
                   {"errores_detectados": 1.0, "sin_criticos_falsos": 1.0, "estado": 1.0, "respaldo": 0.95}))
