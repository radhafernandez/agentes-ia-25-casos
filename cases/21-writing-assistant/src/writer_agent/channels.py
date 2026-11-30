"""Versiones por canal desde el artículo aprobado, con límites de cada plataforma verificados en código.

Las cifras de cada versión deben estar en el artículo aprobado (no se agregan datos nuevos al adaptar).
"""

from __future__ import annotations

import re

from .factcheck import nums
from .style import Finding, check

_HASHTAG = re.compile(r"#\w+")


def limits(cs: dict, style: dict, article: str) -> list[Finding]:
    ch = style.get("channels", {})
    f: list[Finding] = []

    def over(name, text, max_chars):
        if text and len(text) > max_chars:
            f.append(Finding("canal", "alto", f"{name}_longitud", text[:80], f"{len(text)} caracteres (máximo {max_chars})"))

    if "linkedin" in ch:
        over("linkedin", cs.get("linkedin", ""), ch["linkedin"]["max_chars"])
        if len(_HASHTAG.findall(cs.get("linkedin", ""))) > ch["linkedin"].get("max_hashtags", 99):
            f.append(Finding("canal", "medio", "linkedin_hashtags", "", f"más de {ch['linkedin']['max_hashtags']} etiquetas"))
    if "x" in ch:
        posts = cs.get("x_thread", [])
        if len(posts) > ch["x"].get("max_posts", 99):
            f.append(Finding("canal", "medio", "x_hilo", "", f"{len(posts)} publicaciones (máximo {ch['x']['max_posts']})"))
        for i, p in enumerate(posts, 1):
            over(f"x_{i}", p, ch["x"]["max_chars"])
    if "instagram" in ch:
        over("instagram", cs.get("instagram", ""), ch["instagram"]["max_chars"])
    if "email" in ch:
        e = ch["email"]
        over("email_asunto", cs.get("email_subject", ""), e["subject_max_chars"])
        over("email_preencabezado", cs.get("email_preheader", ""), e["preheader_max_chars"])
        words = len(cs.get("email_body", "").split())
        if words > e.get("max_words", 10_000):
            f.append(Finding("canal", "alto", "email_longitud", "", f"{words} palabras (máximo {e['max_words']})"))
    allowed = nums(article)
    for name, text in texts(cs).items():
        extra = nums(text) - allowed
        if extra:
            f.append(Finding("hecho", "critico", f"{name}_cifra_nueva", text[:80], f"cifras que no están en el artículo aprobado: {', '.join(sorted(extra))}"))
        for x in check(text, {k: v for k, v in style.items() if k not in ("max_sentence_words", "required_disclaimers")}):
            x.rule = f"{name}_{x.rule}"
            f.append(x)
    return f


def texts(cs: dict) -> dict[str, str]:
    out = {"linkedin": cs.get("linkedin", ""), "instagram": cs.get("instagram", ""), "email_asunto": cs.get("email_subject", ""),
           "email_preencabezado": cs.get("email_preheader", ""), "email": cs.get("email_body", "")}
    out.update({f"x_{i}": p for i, p in enumerate(cs.get("x_thread", []), 1)})
    return {k: v for k, v in out.items() if v}
