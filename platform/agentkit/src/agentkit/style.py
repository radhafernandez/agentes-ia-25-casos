"""Revisor de estilo de marca como código: se verifican las reglas y, cuando es seguro, se corrigen.

Lo usan el asistente de redacción (caso 21, writing/brand/style.yaml) y el generador de artículos desde video (caso 23).

Corrección automática solo de lo mecánico (signos prohibidos, emojis, términos preferidos). Lo que cambia el sentido
(oraciones largas, términos prohibidos, tratamiento, afirmaciones reguladas) lo revisa el modelo o el editor.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

_EMOJI = re.compile("[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF⭐⭕‼⁉™ℹ️‍]")
_TU = re.compile(r"\b(tú|tu|tus|te|ti|contigo|puedes|tienes|quieres|necesitas|sabes|eres|estás|haz|descubre|imagina)\b", re.I)
_USTED = re.compile(r"\b(usted|ustedes|su negocio|le proponemos|agende|descubra|imagine|puede usted)\b", re.I)
SEVERITY = {"critico": 3, "alto": 2, "medio": 1, "bajo": 0}


@dataclass
class Finding:
    kind: str          # estilo | hecho | cumplimiento | similitud | canal
    severity: str      # critico | alto | medio | bajo
    rule: str
    excerpt: str
    message: str

    def to_dict(self) -> dict:
        return asdict(self)


def sentences(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        line = re.sub(r"^([-*]|\d+\.)\s+", "", line)
        out += [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[¿¡\"«A-ZÁÉÍÓÚÑ0-9])", line) if s.strip()]
    return out


def _words(s: str) -> int:
    return len(re.findall(r"[\wÁÉÍÓÚÑáéíóúñü%]+", re.sub(r"\[S\d+\]", "", s)))


def check(text: str, style: dict, domains: list[str] | None = None) -> list[Finding]:
    f: list[Finding] = []
    low = text.lower()
    for b in style.get("banned_chars", []):
        if b["char"] in text:
            f.append(Finding("estilo", "alto", "signo_prohibido", b["char"], f"{b['name']} prohibida por la guía ({text.count(b['char'])} veces)"))
    if style.get("ban_emojis") and _EMOJI.search(text):
        f.append(Finding("estilo", "alto", "emoji", _EMOJI.search(text).group(0), "emojis prohibidos por la guía"))
    limit = style.get("max_sentence_words", 0)
    for s in sentences(text):
        if limit and _words(s) > limit:
            f.append(Finding("estilo", "medio", "oracion_larga", s[:120], f"{_words(s)} palabras (máximo {limit})"))
    for term, why in (style.get("forbidden_terms") or {}).items():
        if re.search(rf"\b{re.escape(term)}\b", low):
            f.append(Finding("estilo", "alto", "termino_prohibido", term, why))
    for bad, good in (style.get("preferred_terms") or {}).items():
        if re.search(rf"\b{re.escape(bad)}\b", low):
            f.append(Finding("estilo", "bajo", "termino_preferido", bad, f"use «{good}»"))
    plain = re.sub(r"\[S\d+\]", "", text)
    if style.get("address") == "usted" and (m := _TU.search(plain)):
        f.append(Finding("estilo", "medio", "tratamiento", m.group(0), "la marca trata de usted"))
    if style.get("address") == "tu" and (m := _USTED.search(plain)):
        f.append(Finding("estilo", "medio", "tratamiento", m.group(0), "la marca trata de tú"))
    for domain, patterns in (style.get("regulated") or {}).items():
        for p in patterns:
            if re.search(rf"\b{re.escape(p.lower())}\b", low):
                f.append(Finding("cumplimiento", "critico", f"regulado_{domain}", p, "afirmación regulada: requiere revisión legal o reformulación"))
    for d in style.get("required_disclaimers", []):
        if re.search(rf"\b{re.escape(d['trigger'].lower())}", low) and d["text"].lower() not in low:
            f.append(Finding("cumplimiento", "alto", "aviso_obligatorio", d["trigger"], f"falta el aviso: {d['text']}"))
    return f


def autofix(text: str, style: dict) -> tuple[str, list[str]]:
    applied = []
    for b in style.get("banned_chars", []):
        if b["char"] in text:
            text = re.sub(rf"\s*{re.escape(b['char'])}\s*", b.get("fix", ", "), text)
            applied.append(f"{b['name']} reemplazada")
    if style.get("ban_emojis") and _EMOJI.search(text):
        text = _EMOJI.sub("", text)
        applied.append("emojis eliminados")
    for bad, good in (style.get("preferred_terms") or {}).items():
        pattern = re.compile(rf"\b{re.escape(bad)}\b", re.I)
        if pattern.search(text):
            text = pattern.sub(lambda m, g=good: g[0].upper() + g[1:] if m.group(0)[0].isupper() else g, text)
            applied.append(f"«{bad}» por «{good}»")
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r" ,", ",", text)
    return text, applied
