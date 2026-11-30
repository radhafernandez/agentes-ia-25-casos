"""Bloques de texto por página, redactados por el modelo a partir de los datos de esa página y verificados en código.

Controles (una página que no los pasa no se publica):
- Cifras: todas deben estar en los datos de la página (precios, cantidades, porcentajes, metros).
- Otros sectores: el texto no puede mencionar sectores distintos al de la página.
- Afirmaciones prohibidas (superlativos, promesas de rentabilidad) y rayas largas.
- Longitud máxima por bloque.
- Casi duplicados: coincidencia de trigramas (sin cifras) con otras páginas del mismo tipo por encima del umbral.
"""

from __future__ import annotations

import json
import re

from agentkit import prompts
from agentkit.citations import parse_number
from agentkit.guardrails import wrap_untrusted

from .dataset import facts, slug
from .schemas import PageBlocks

DUP_THRESHOLD = 0.6
_NUM = re.compile(r"\d+(?:[.,]\d+)*")


def nums(text: str) -> set[float]:
    out = set()
    for raw in _NUM.findall(text):
        v = parse_number(raw)
        if v is not None:
            out.add(round(float(v), 1))
    return out


def _data_numbers(d: dict) -> set[float]:
    found = nums(json.dumps(d, ensure_ascii=False))
    return found | {round(v, 0) for v in found}


def trigrams(text: str) -> set[tuple[str, ...]]:
    words = [w for w in re.findall(r"[a-záéíóúñü]+", text.lower()) if len(w) > 2]
    return {tuple(words[i : i + 3]) for i in range(len(words) - 2)}


def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def check(blocks: dict, data: dict, cfg: dict, page_type: dict, sectors: list[str], others: dict[str, set]) -> list[str]:
    issues = []
    allowed = _data_numbers(facts(data))
    text = " ".join(blocks.values())
    extra = sorted(n for n in nums(text) if n not in allowed and round(n, 0) not in allowed)
    if extra:
        issues.append(f"cifras que no están en los datos: {', '.join(f'{x:g}' for x in extra)}")
    low = " " + slug(text).replace("-", " ") + " "
    for s in sectors:
        if s != data["sector"] and f" {slug(s).replace('-', ' ')} " in low:
            issues.append(f"menciona otro sector: {s}")
    for claim in cfg.get("forbidden_claims", []):
        if claim.lower() in text.lower():
            issues.append(f"afirmación prohibida: {claim}")
    if "—" in text:
        issues.append("raya larga")
    for name, rule in page_type["blocks"].items():
        words = len(blocks.get(name, "").split())
        if not words:
            issues.append(f"bloque vacío: {name}")
        elif words > rule["max_words"]:
            issues.append(f"{name}: {words} palabras (máximo {rule['max_words']})")
    mine = trigrams(text)
    for other_slug, tri in others.items():
        sim = jaccard(mine, tri)
        if sim >= DUP_THRESHOLD:
            issues.append(f"casi duplicado de {other_slug} ({sim:.0%} de trigramas en común)")
            break
    return issues


def request(data: dict, cfg: dict, page_type: dict) -> tuple[str, str]:
    limits = {k: v["max_words"] for k, v in page_type["blocks"].items()}
    user = ("DATOS DE LA PÁGINA:\n" + wrap_untrusted(json.dumps(facts(data), ensure_ascii=False), "inventario")
            + f"\nLÍMITES DE PALABRAS: {json.dumps(limits)}\nCIUDAD: {cfg['site']['city']}")
    return prompts.load(__file__, "blocks"), user


def write(data: dict, cfg: dict, page_type: dict, sectors: list[str], others: dict[str, set], llm, model_id: str | None) -> tuple[dict, list[str], int]:
    system, user = request(data, cfg, page_type)
    calls = 1
    blocks = llm.generate_json(system, user, PageBlocks, model_id=model_id, max_tokens=900).model_dump()
    issues = check(blocks, data, cfg, page_type, sectors, others)
    if issues:
        calls += 1
        blocks = llm.generate_json(system, user + "\n\nCORRIGE ESTOS PROBLEMAS DE TU VERSIÓN ANTERIOR:\n- " + "\n- ".join(issues),
                                   PageBlocks, model_id=model_id, max_tokens=900).model_dump()
        issues = check(blocks, data, cfg, page_type, sectors, others)
    return blocks, issues, calls
