"""Convierte las respuestas marcadas como incorrectas en candidatas a consulta verificada, para que BI las revise.

  python scripts/feedback_to_verified.py --data-root .data            # local
  python scripts/feedback_to_verified.py --bucket <bucket>            # copia antes snow/feedback/ con la CLI de su nube
Escribe snowflake/semantica/candidatas.yaml con la pregunta, la SQL que usó el agente y el comentario. BI corrige la SQL
(con los nombres lógicos __ventas, __clientes, ...), la prueba con su rol y la mueve a verified_queries en
semantica/ventas.yaml; luego: python scripts/deploy_snowflake.py --solo semantica,agente y make eval-live.
Nunca se agregan solas: una consulta verificada mal escrita empeora la exactitud.
"""

from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]


def candidates(feedback_dir: Path) -> list[dict]:
    out = []
    for path in sorted(feedback_dir.rglob("*.json")):
        fb = json.loads(path.read_text(encoding="utf-8"))
        if fb.get("correct"):
            continue
        ascii_q = unicodedata.normalize("NFKD", fb["question"].lower()).encode("ascii", "ignore").decode()
        name = re.sub(r"[^a-z0-9]+", "_", ascii_q)[:50].strip("_") or fb["request_id"]
        out.append({"name": name, "question": fb["question"], "sql": "\n".join(fb.get("sql") or []) or "-- el agente no generó SQL",
                    "comentario": fb.get("comment", ""), "esperado": fb.get("expected", ""), "request_id": fb["request_id"],
                    "verified_by": "PENDIENTE (BI)"})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-root", default=".data")
    ap.add_argument("--out", default=str(ROOT / "snowflake/semantica/candidatas.yaml"))
    args = ap.parse_args(argv)
    items = candidates(Path(args.data_root) / "snow" / "feedback")
    Path(args.out).write_text("# Candidatas a consulta verificada: revisar, corregir y mover a ventas.yaml\n"
                              + yaml.safe_dump({"candidatas": items}, allow_unicode=True, sort_keys=False), encoding="utf-8")
    print(f"{len(items)} candidatas -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
