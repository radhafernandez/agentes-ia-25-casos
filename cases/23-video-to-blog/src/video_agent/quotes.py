"""Verificación literal de citas contra la transcripción.

Una cita se publica solo si su secuencia de palabras (sin distinguir mayúsculas ni puntuación) aparece completa y
contigua en un tramo continuo del mismo hablante. Lo que se publica es el texto de la transcripción, con su marca de
tiempo, no el que escribió el modelo. No se admiten cortes ni puntos suspensivos.

Rechazos: no literal; literal pero de otra persona (atribución falsa); hablante sin nombre verificado; hablante sin
autorización para ser citado; fuera de los límites de longitud.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .schemas import Transcript
from .transcripts import _fold

_W = re.compile(r"[\wáéíóúñü%]+", re.I)


def _tokens(text: str) -> list[tuple[str, int, int]]:
    return [(_fold(m.group(0)), m.start(), m.end()) for m in _W.finditer(text)]


@dataclass
class Located:
    text: str          # texto exacto de la transcripción
    start_s: float
    segment: int
    speaker: str       # etiqueta


def _runs(t: Transcript) -> list[list[int]]:
    """Tramos continuos del mismo hablante (índices de segmento)."""
    runs: list[list[int]] = []
    for s in t.segments:
        if runs and t.segments[runs[-1][-1]].speaker == s.speaker:
            runs[-1].append(s.idx)
        else:
            runs.append([s.idx])
    return runs


def locate(quote: str, t: Transcript) -> Located | None:
    q = [w for w, _, _ in _tokens(quote)]
    if not q:
        return None
    for run in _runs(t):
        text, offsets = "", []
        for i in run:  # texto del tramo y en qué segmento empieza cada carácter
            if text:
                text += " "
            offsets.append((len(text), i))
            text += t.segments[i].text
        toks = _tokens(text)
        words = [w for w, _, _ in toks]
        for k in range(len(words) - len(q) + 1):
            if words[k:k + len(q)] == q:
                a, b = toks[k][1], toks[k + len(q) - 1][2]
                seg = max(i for off, i in offsets if off <= a)
                exact = text[a:b]
                if b < len(text) and text[b] in ".!?":
                    exact += text[b]
                return Located(text=exact, start_s=t.segments[seg].start_s, segment=seg, speaker=t.segments[seg].speaker)
    return None


def check(quotes: list[dict], t: Transcript, mapping: dict[str, str], people: dict[str, dict], rules: dict) -> tuple[list[dict], list[str]]:
    """Devuelve (citas verificadas con el texto de la transcripción, hallazgos)."""
    ok, issues = [], []
    by_name = {v: k for k, v in mapping.items()}
    for n, q in enumerate(quotes):
        words = len(_W.findall(q["text"]))
        tag = f"cita {n + 1} ({q['speaker']})"
        if "..." in q["text"] or "…" in q["text"]:
            issues.append(f"{tag}: tiene cortes o puntos suspensivos")
            continue
        if not rules["quote_min_words"] <= words <= rules["quote_max_words"]:
            issues.append(f"{tag}: {words} palabras (entre {rules['quote_min_words']} y {rules['quote_max_words']})")
            continue
        label = by_name.get(q["speaker"])
        if not label:
            issues.append(f"{tag}: hablante sin nombre verificado en la transcripción")
            continue
        if not people.get(q["speaker"], {}).get("quote_consent"):
            issues.append(f"{tag}: sin autorización para citar a {q['speaker']}")
            continue
        loc = locate(q["text"], t)
        if not loc:
            issues.append(f"{tag}: no está literal en la transcripción")
            continue
        if loc.speaker != label:
            issues.append(f"{tag}: la frase es de {mapping.get(loc.speaker, loc.speaker)}, no de {q['speaker']} (atribución falsa)")
            continue
        ok.append({"id": f"q{len(ok) + 1}", "speaker": q["speaker"], "text": loc.text, "start_s": loc.start_s, "segment": loc.segment,
                   "after_section": q.get("after_section", 0), "review": "pendiente" if people[q["speaker"]].get("quote_review") else "no_requerida"})
    return ok, issues
