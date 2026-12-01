"""Capítulos por cambio de tema, con las reglas de YouTube verificadas en código.

YouTube exige que el primer capítulo empiece en 00:00, al menos tres capítulos y cada uno de 10 segundos o más; aquí
el mínimo es configurable (chapters.min_seconds: 30 en el ejemplo de 7 minutos, 60 o más para episodios de una hora) y
cada capítulo corto se une al anterior.
"""

from __future__ import annotations

from agentkit import prompts
from agentkit.guardrails import wrap_untrusted

from .media import ts
from .schemas import Chapters, Transcript


def normalize(raw: list[dict], t: Transcript, rules: dict) -> tuple[list[dict], list[str]]:
    issues = []
    seen, chs = set(), []
    for c in sorted(raw, key=lambda c: c["start_segment"]):
        i = c["start_segment"]
        if not 0 <= i < len(t.segments) or i in seen:
            issues.append(f"capítulo con segmento inválido o repetido: {i}")
            continue
        seen.add(i)
        title = c["title"].strip().rstrip(".")[: rules["title_max"]]
        chs.append({"start_segment": i, "start_s": 0.0 if not chs else t.segments[i].start_s, "title": title, "kind": c.get("kind", "tema")})
    if chs:
        chs[0]["start_s"], chs[0]["start_segment"] = 0.0, 0
    merged: list[dict] = []
    for c in chs:
        if merged and c["start_s"] - merged[-1]["start_s"] < rules["min_seconds"]:
            short = merged[-1]
            if len(merged) > 1:  # el capítulo corto es el anterior: lo reemplaza el que sigue, que anuncia lo que viene
                issues.append(f"capítulo «{short['title']}» de menos de {rules['min_seconds']} s: unido al anterior")
                merged[-1] = c
            else:  # el primero siempre empieza en 00:00: se une el siguiente
                issues.append(f"capítulo «{c['title']}» de menos de {rules['min_seconds']} s: unido al anterior")
            continue
        merged.append(c)
    if merged and t.duration_s - merged[-1]["start_s"] < rules["min_seconds"] and len(merged) > 1:
        issues.append(f"último capítulo «{merged[-1]['title']}» de menos de {rules['min_seconds']} s: unido al anterior")
        merged.pop()
    if len(merged) < rules["min_count"]:
        issues.append(f"{len(merged)} capítulos: YouTube exige al menos {rules['min_count']}")
    return merged, issues


def generate(t: Transcript, names: dict[str, str], rules: dict, llm, model_id: str | None) -> tuple[list[dict], list[str]]:
    lines = "\n".join(f"[{s.idx}] {ts(s.start_s)} {names.get(s.speaker, s.speaker)}: {s.text[:220]}" for s in t.segments)
    user = f"Duración: {ts(t.duration_s)}. Capítulos de al menos {rules['min_seconds']} segundos.\n\n" + wrap_untrusted(lines, "transcripcion")
    raw = llm.generate_json(prompts.load(__file__, "chapters"), user, Chapters, model_id=model_id, max_tokens=1200).model_dump()["chapters"]
    return normalize(raw, t, rules)


def youtube(chs: list[dict]) -> str:
    return "\n".join(f"{ts(c['start_s'])} {c['title']}" for c in chs)
