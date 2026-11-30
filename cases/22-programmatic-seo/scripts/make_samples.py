"""Genera los datos sintéticos del caso 22 (portal inmobiliario ficticio en Santo Domingo; semilla fija).

- seo/data/listings.csv: inventario de propiedades (activas y vendidas o alquiladas) por tipo, operación y sector.
- seo/data/search_terms.csv: exportación de investigación de palabras clave (consulta, volumen mensual, dificultad).
  Incluye consultas que no encajan en el tipo de página piloto (el agente las agrupa como intenciones aparte).
- seo/data/search_console.csv: desempeño por página de los últimos 28 días (para el monitoreo).

  python scripts/make_samples.py
"""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "sample_data" / "seo" / "data"
# sector -> (multiplicador de precio, peso en el inventario)
SECTORS = {"Piantini": (1.8, 14), "Naco": (1.5, 12), "Serrallés": (1.4, 8), "Evaristo Morales": (1.3, 9), "Bella Vista": (1.3, 11),
           "Los Cacicazgos": (1.6, 5), "Gazcue": (0.9, 7), "Zona Colonial": (1.1, 6), "Arroyo Hondo": (1.2, 8), "Los Prados": (0.9, 6),
           "Mirador Norte": (1.0, 5), "La Esperilla": (1.2, 4), "Ensanche Ozama": (0.6, 3), "Villa Mella": (0.5, 2)}
TYPES = {"apartamento": (60, 110, 2), "casa": (15, 220, 3), "local": (10, 90, 0), "oficina": (15, 120, 0)}
BASE = {"venta": 1650, "alquiler": 9.5}  # USD por m2 (venta) y por m2 al mes (alquiler)
AMENITIES = ["parqueo", "ascensor", "seguridad 24 horas", "piscina", "gimnasio", "planta eléctrica", "terraza", "área social"]


def listings(rng: random.Random, n: int = 1800) -> list[dict]:
    rows = []
    today = date(2026, 11, 28)
    for i in range(n):
        sector = rng.choices(list(SECTORS), [w for _, w in SECTORS.values()])[0]
        ptype = rng.choices(list(TYPES), [w for w, _, _ in TYPES.values()])[0]
        op = rng.choices(["venta", "alquiler"], [55, 45])[0]
        mult = SECTORS[sector][0]
        m2 = max(35, int(rng.gauss(TYPES[ptype][1], TYPES[ptype][1] * 0.3)))
        price = BASE[op] * m2 * mult * rng.uniform(0.8, 1.25)
        price = round(price, -3) if op == "venta" else round(price, -1)
        beds = max(1, int(rng.gauss(TYPES[ptype][2], 0.8))) if TYPES[ptype][2] else 0
        rows.append({"listing_id": f"P-{i:05d}", "type": ptype, "operation": op, "sector": sector, "price_usd": int(price), "m2": m2,
                     "bedrooms": beds, "amenities": ";".join(sorted(rng.sample(AMENITIES, rng.randint(1, 5)))),
                     "status": rng.choices(["activa", "cerrada"], [82, 18])[0],
                     "updated_at": (today - timedelta(days=rng.randint(0, 60))).isoformat()})
    return rows


def search_terms(rng: random.Random) -> list[dict]:
    rows = []
    synonyms = {"apartamento": ["apartamentos", "apartamento", "aptos"], "casa": ["casas", "casa"], "local": ["locales comerciales", "local comercial"],
                "oficina": ["oficinas", "oficina"]}
    ops = {"venta": ["en venta", "venta de", "comprar"], "alquiler": ["en alquiler", "alquiler de", "rentar"]}
    for sector, (_mult, weight) in SECTORS.items():
        for ptype, words in synonyms.items():
            for _op, opw in ops.items():
                for w in rng.sample(words, min(2, len(words))):
                    o = rng.choice(opw)
                    q = f"{o} {w} {sector}" if o in ("venta de", "alquiler de", "comprar", "rentar") else f"{w} {o} {sector}"
                    vol = int(weight * rng.uniform(4, 30) * (2 if ptype == "apartamento" else 0.6))
                    rows.append({"query": q.lower(), "monthly_volume": vol, "difficulty": rng.randint(10, 70)})
    rows += [{"query": "cuanto cuesta vivir en piantini", "monthly_volume": 390, "difficulty": 30},
             {"query": "mejores colegios cerca de naco", "monthly_volume": 210, "difficulty": 25},
             {"query": "inmobiliarias en santo domingo", "monthly_volume": 1300, "difficulty": 65},
             {"query": "requisitos para alquilar un apartamento en republica dominicana", "monthly_volume": 480, "difficulty": 20},
             {"query": "precio del metro cuadrado en bella vista", "monthly_volume": 170, "difficulty": 15}]
    return rows


def search_console() -> list[dict]:
    return [
        {"page": "/alquiler/apartamento/naco/", "clicks": 84, "impressions": 2950, "ctr": 0.028, "position": 8.4},
        {"page": "/venta/apartamento/piantini/", "clicks": 41, "impressions": 4100, "ctr": 0.010, "position": 11.2},
        {"page": "/alquiler/oficina/gazcue/", "clicks": 0, "impressions": 0, "ctr": 0.0, "position": 0},
    ]


def main() -> None:
    rng = random.Random(22)
    OUT.mkdir(parents=True, exist_ok=True)
    for name, rows in (("listings.csv", listings(rng)), ("search_terms.csv", search_terms(rng)), ("search_console.csv", search_console())):
        with open(OUT / name, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        print(name, len(rows))


if __name__ == "__main__":
    main()
