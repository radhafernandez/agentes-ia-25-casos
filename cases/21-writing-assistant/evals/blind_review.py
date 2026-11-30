"""Evaluación ciega (fase 1): piezas del asistente mezcladas con piezas humanas, sin decir cuál es cuál.

  python evals/blind_review.py make --ai <carpeta con .md del asistente> --human <carpeta con .md humanos> --out ciega.xlsx
      genera ciega.xlsx (para los editores) y ciega.key.json (clave; guárdela aparte)
  python evals/blind_review.py score --sheet ciega.xlsx --key ciega.key.json
      promedio por origen en voz, exactitud y utilidad (1 a 5); el asistente pasa si no queda más de 0,3 por debajo
"""

from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.worksheet.datavalidation import DataValidation

CRITERIA = ["voz", "exactitud", "utilidad"]


def make(ai: Path, human: Path, out: Path, seed: int = 7) -> None:
    items = [("asistente", p) for p in sorted(ai.glob("*.md"))] + [("humano", p) for p in sorted(human.glob("*.md"))]
    random.Random(seed).shuffle(items)
    wb = Workbook()
    ws = wb.active
    ws.title = "Evaluacion"
    ws.append(["codigo", "texto"] + CRITERIA + ["comentario"])
    dv = DataValidation(type="whole", operator="between", formula1="1", formula2="5", allow_blank=True)
    ws.add_data_validation(dv)
    key = {}
    for i, (origin, p) in enumerate(items, 1):
        code = f"P{i:03d}"
        text = re.sub(r"\s*\[S\d+\]", "", p.read_text(encoding="utf-8"))  # sin marcas de fuente: delatarían al asistente
        ws.append([code, text] + [None] * (len(CRITERIA) + 1))
        for col in range(3, 3 + len(CRITERIA)):
            dv.add(ws.cell(row=i + 1, column=col))
        key[code] = {"origin": origin, "file": p.name}
    ws.column_dimensions["B"].width = 100
    wb.save(out)
    out.with_suffix(".key.json").write_text(json.dumps(key, ensure_ascii=False, indent=2), encoding="utf-8")


def score(sheet: Path, key_path: Path) -> dict:
    key = json.loads(key_path.read_text(encoding="utf-8"))
    ws = load_workbook(sheet)["Evaluacion"]
    agg: dict = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        code, scores = row[0], row[2 : 2 + len(CRITERIA)]
        if code not in key or any(s is None for s in scores):
            continue
        a = agg.setdefault(key[code]["origin"], {c: [] for c in CRITERIA})
        for c, s in zip(CRITERIA, scores, strict=True):
            a[c].append(float(s))
    means = {o: {c: round(sum(v) / len(v), 2) for c, v in d.items() if v} for o, d in agg.items()}
    gap = {c: round(means.get("humano", {}).get(c, 0) - means.get("asistente", {}).get(c, 0), 2) for c in CRITERIA}
    return {"means": means, "gap": gap, "passed": all(g <= 0.3 for g in gap.values())}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("make")
    m.add_argument("--ai", type=Path, required=True)
    m.add_argument("--human", type=Path, required=True)
    m.add_argument("--out", type=Path, default=Path("ciega.xlsx"))
    s = sub.add_parser("score")
    s.add_argument("--sheet", type=Path, required=True)
    s.add_argument("--key", type=Path, required=True)
    a = ap.parse_args()
    if a.cmd == "make":
        make(a.ai, a.human, a.out)
        print(a.out, a.out.with_suffix(".key.json"))
    else:
        print(json.dumps(score(a.sheet, a.key), ensure_ascii=False, indent=2))
