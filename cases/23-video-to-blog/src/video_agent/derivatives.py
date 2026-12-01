"""Piezas derivadas del artículo (modelo rápido): newsletter, LinkedIn, hilo de X, carrusel de Instagram y descripción
de YouTube. Salen del artículo verificado, no de la transcripción: no pueden agregar cifras ni citas nuevas.

Controles: límites de cada canal; cifras presentes en el artículo (o el número de episodio); todo texto entre comillas es parte de una cita
verificada; enlaces solo {ARTICLE_URL} y la URL del video; etiquetas (#) dentro del máximo; guía de estilo.
"""

from __future__ import annotations

import json
import re

from agentkit import prompts, style
from agentkit.citations import numbers_in
from agentkit.guardrails import wrap_untrusted

from .article import plain
from .schemas import Derivatives
from .transcripts import _fold

_QUOTED = re.compile(r"[«“\"]([^»”\"]{12,})[»”\"]")
_URL = re.compile(r"https?://\S+")
_TAG = re.compile(r"(?<!\w)#\w+")


def _texts(d: dict) -> dict[str, str]:
    return {"newsletter": f"{d['newsletter_subject']}\n{d['newsletter_preheader']}\n{d['newsletter_body']}", "linkedin": d["linkedin"],
            "x_thread": "\n".join(d["x_thread"]), "instagram": "\n".join(f"{s['title']}\n{s['text']}" for s in d["instagram_slides"]) + "\n" + d["instagram_caption"],
            "youtube": d["youtube_description"]}


def check(d: dict, article: dict, cfg: dict, video_url: str, meta_numbers: str = "") -> dict[str, list[str]]:
    """meta_numbers: cifras de los metadatos que se pueden mencionar (número de episodio)."""
    ch = cfg["channels"]
    out: dict[str, list[str]] = {k: [] for k in ("newsletter", "linkedin", "x_thread", "instagram", "youtube")}
    base = plain(article) + "\n" + "\n".join(q["text"] for q in article["quotes"]) + f"\n{meta_numbers}"
    backed = numbers_in(base)
    quotes = [_fold(q["text"]) for q in article["quotes"]]
    if len(d["newsletter_subject"]) > ch["newsletter"]["subject_max"]:
        out["newsletter"].append(f"asunto de {len(d['newsletter_subject'])} caracteres (máximo {ch['newsletter']['subject_max']})")
    if (n := len(d["newsletter_body"].split())) > ch["newsletter"]["body_max_words"]:
        out["newsletter"].append(f"{n} palabras (máximo {ch['newsletter']['body_max_words']})")
    if len(d["linkedin"]) > ch["linkedin"]["max_chars"]:
        out["linkedin"].append(f"{len(d['linkedin'])} caracteres (máximo {ch['linkedin']['max_chars']})")
    if len(d["x_thread"]) > ch["x_thread"]["max_posts"]:
        out["x_thread"].append(f"{len(d['x_thread'])} publicaciones (máximo {ch['x_thread']['max_posts']})")
    for i, p in enumerate(d["x_thread"]):
        if len(p) > ch["x_thread"]["post_max_chars"]:
            out["x_thread"].append(f"publicación {i + 1} de {len(p)} caracteres (máximo {ch['x_thread']['post_max_chars']})")
    ig = ch["instagram"]
    if len(d["instagram_slides"]) > ig["max_slides"]:
        out["instagram"].append(f"{len(d['instagram_slides'])} diapositivas (máximo {ig['max_slides']})")
    for i, s in enumerate(d["instagram_slides"]):
        if len(s["title"]) + len(s["text"]) > ig["slide_max_chars"]:
            out["instagram"].append(f"diapositiva {i + 1} con más de {ig['slide_max_chars']} caracteres")
    if len(d["instagram_caption"]) > ig["caption_max_chars"]:
        out["instagram"].append(f"texto de {len(d['instagram_caption'])} caracteres (máximo {ig['caption_max_chars']})")
    if len(d["youtube_description"]) > ch["youtube"]["description_max_chars"]:
        out["youtube"].append("descripción demasiado larga")
    for k, text in _texts(d).items():
        if extra := numbers_in(text) - backed:
            out[k].append(f"cifras que no están en el artículo: {', '.join(sorted(extra))}")
        for m in _QUOTED.finditer(text):
            if not any(_fold(m.group(1)).strip(" .") in q for q in quotes):
                out[k].append(f"texto entre comillas que no es una cita verificada: «{m.group(1)[:60]}»")
        for u in _URL.findall(text):
            if u.rstrip(".,)") not in (video_url,):
                out[k].append(f"enlace no permitido: {u}")
        limit = ch.get(k, {}).get("max_hashtags")
        if limit is not None and len(_TAG.findall(text)) > limit:
            out[k].append(f"{len(_TAG.findall(text))} etiquetas (máximo {limit})")
        for f in style.check(text, cfg["style"]):
            if style.SEVERITY[f.severity] >= 2:
                out[k].append(f"estilo ({f.rule}): {f.excerpt}")
    return {k: v for k, v in out.items() if v}


def _fix(d: dict, guide: dict) -> dict:
    def fx(s: str) -> str:
        return style.autofix(s, guide)[0]

    d = json.loads(json.dumps(d))
    for k in ("newsletter_subject", "newsletter_preheader", "newsletter_body", "linkedin", "instagram_caption", "youtube_description"):
        d[k] = fx(d[k])
    d["x_thread"] = [fx(p) for p in d["x_thread"]]
    d["instagram_slides"] = [{"title": fx(s["title"]), "text": fx(s["text"])} for s in d["instagram_slides"]]
    return d


def generate(article: dict, meta: dict, cfg: dict, llm, model_id: str | None) -> dict:
    src = json.dumps({"titulo": article["title"], "tesis": article["thesis"], "secciones": [
        {"titulo": s["heading"], "texto": " ".join(p["text"] for p in s["paragraphs"])} for s in article["sections"]],
        "citas_verificadas": [{"hablante": q["speaker"], "texto": q["text"]} for q in article["quotes"]]}, ensure_ascii=False)
    user = (f"Video: {meta.get('published_url', '')}\nLímites por canal: {json.dumps(cfg['channels'], ensure_ascii=False)}\n\n"
            + wrap_untrusted(src, "articulo_verificado"))
    system = prompts.load(__file__, "derivatives")
    issues: dict[str, list[str]] = {}
    for attempt in (1, 2):
        prompt = user if attempt == 1 else user + "\n\nCORRIGE ESTOS PROBLEMAS DE TU VERSIÓN ANTERIOR:\n" + json.dumps(issues, ensure_ascii=False)
        d = _fix(llm.generate_json(system, prompt, Derivatives, model_id=model_id, max_tokens=3000).model_dump(), cfg["style"])
        issues = check(d, article, cfg, meta.get("published_url", ""), f"episodio {meta.get('episode', '')}")
        if not issues:
            break
    return {"derivatives": d, "issues": issues, "attempts": attempt}
