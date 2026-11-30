"""Datos propios por combinación (tipo, operación, sector): lo único que justifica que exista una página.

Las estadísticas se calculan en código sobre el inventario activo. El texto del modelo solo puede usar estas cifras.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import statistics
import unicodedata
from collections import Counter, defaultdict


def slug(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def load_listings(store, key: str = "seo/data/listings.csv") -> list[dict]:
    rows = list(csv.DictReader(io.StringIO(store.get(key).decode("utf-8-sig"))))
    for r in rows:
        r["price_usd"], r["m2"], r["bedrooms"] = int(r["price_usd"]), int(r["m2"]), int(r["bedrooms"] or 0)
        r["amenities"] = [a for a in (r.get("amenities") or "").split(";") if a]
    return rows


def _pct(vals: list[float], q: float) -> float:
    s = sorted(vals)
    return s[min(len(s) - 1, int(q * (len(s) - 1) + 0.5))]


def combos(listings: list[dict]) -> dict[tuple[str, str, str], dict]:
    groups = defaultdict(list)
    for r in listings:
        if r["status"] == "activa":
            groups[(r["type"], r["operation"], r["sector"])].append(r)
    return {k: stats(k, v) for k, v in groups.items()}


def stats(key: tuple[str, str, str], rows: list[dict]) -> dict:
    ptype, op, sector = key
    prices = [r["price_usd"] for r in rows]
    per_m2 = [r["price_usd"] / r["m2"] for r in rows]
    amen = Counter(a for r in rows for a in r["amenities"])
    out = {
        "type": ptype, "operation": op, "sector": sector, "active_listings": len(rows),
        "price_median_usd": int(statistics.median(prices)), "price_p10_usd": int(_pct(prices, 0.1)), "price_p90_usd": int(_pct(prices, 0.9)),
        "m2_median": int(statistics.median(r["m2"] for r in rows)),
        "price_per_m2_median_usd": round(statistics.median(per_m2), 1 if op == "alquiler" else 0),
        "top_amenities": [{"name": a, "share_pct": round(100 * n / len(rows))} for a, n in amen.most_common(3)],
        "updated_at": max(r["updated_at"] for r in rows),
        "listing_ids": sorted(r["listing_id"] for r in rows),
    }
    if out["price_per_m2_median_usd"] == int(out["price_per_m2_median_usd"]):
        out["price_per_m2_median_usd"] = int(out["price_per_m2_median_usd"])
    beds = [r["bedrooms"] for r in rows if r["bedrooms"]]
    if beds:
        out["bedrooms_median"] = int(statistics.median(beds))
    return out


def data_hash(s: dict) -> str:
    return hashlib.sha256(json.dumps(s, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def facts(s: dict) -> dict:
    """Lo que ve el modelo: las estadísticas sin la lista de identificadores."""
    return {k: v for k, v in s.items() if k != "listing_ids"}
