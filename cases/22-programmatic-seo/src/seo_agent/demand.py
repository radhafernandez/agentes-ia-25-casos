"""Demanda de búsqueda por combinación, a partir de la exportación de palabras clave (Search Console, Keyword
Planner, Semrush o Ahrefs). La asignación a combinaciones es determinista (sinónimos del config); las consultas que
no encajan en el tipo piloto se agrupan como otras intenciones para que el dueño decida si merecen un tipo de página.
"""

from __future__ import annotations

import csv
import io
from collections import defaultdict

from .dataset import slug


def _norm(s: str) -> str:
    return " " + slug(s).replace("-", " ") + " "


def parse(query: str, cfg: dict, sectors: list[str]) -> tuple[str, str, str] | None:
    q = _norm(query)
    sector = next((s for s in sorted(sectors, key=len, reverse=True) if _norm(s) in q), None)

    def pick(kind):
        best = None
        for key, words in cfg["synonyms"][kind].items():
            for w in sorted(words, key=len, reverse=True):
                if _norm(w) in q and (best is None or len(w) > best[1]):
                    best = (key, len(w))
        return best[0] if best else None

    ptype, op = pick("type"), pick("operation")
    return (ptype, op, sector) if ptype and op and sector else None


def load(store, cfg: dict, sectors: list[str], key: str = "seo/data/search_terms.csv") -> tuple[dict, list[dict]]:
    rows = list(csv.DictReader(io.StringIO(store.get(key).decode("utf-8-sig"))))
    demand: dict = defaultdict(lambda: {"volume": 0, "queries": []})
    other = []
    for r in rows:
        vol = int(r.get("monthly_volume") or 0)
        c = parse(r["query"], cfg, sectors)
        if c:
            demand[c]["volume"] += vol
            demand[c]["queries"].append(r["query"])
        else:
            other.append({"query": r["query"], "volume": vol, "difficulty": int(r.get("difficulty") or 0)})
    return dict(demand), sorted(other, key=lambda x: -x["volume"])
