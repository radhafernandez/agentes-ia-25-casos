"""Salidas: artículo en Markdown y HTML (escapado), descripción de YouTube, newsletter, redes y paquete para invitados."""

from __future__ import annotations

import html
import json

from .chapters import youtube as yt_chapters
from .media import ts


def _quotes_after(a: dict, i: int) -> list[dict]:
    return [q for q in a["quotes"] if q["after_section"] == i and q.get("review") != "rechazada"]


def markdown(a: dict, video_url: str, frames: list[dict]) -> str:
    out = [f"# {a['title']}", "", f"*{a['thesis']}*", ""]
    by_section = {f["after_section"]: f for f in frames}
    for i, s in enumerate(a["sections"]):
        out += [f"## {s['heading']}", ""]
        out += [p["text"] + "\n" for p in s["paragraphs"]]
        for q in _quotes_after(a, i):
            out += [f"> «{q['text']}»", f"> {q['speaker']}, [minuto {ts(q['start_s'])}]({video_url}?t={int(q['start_s'])})", ""]
        if f := by_section.get(i):
            out += [f"![{f['alt']}]({f['file']})", ""]
    if a.get("internal_links"):
        out += ["## Para seguir leyendo", ""] + [f"- {u}" for u in a["internal_links"]] + [""]
    out += [f"Video completo: {video_url}", ""]
    return "\n".join(out)


def to_html(a: dict, video_url: str, frames: list[dict], titles: dict[str, str] | None = None, media_urls: dict[str, str] | None = None) -> str:
    e = html.escape
    titles, media_urls = titles or {}, media_urls or {}
    by_section = {f["after_section"]: f for f in frames}
    parts = [f"<p><em>{e(a['thesis'])}</em></p>"]
    for i, s in enumerate(a["sections"]):
        parts.append(f"<h2>{e(s['heading'])}</h2>")
        parts += [f"<p>{e(p['text'])}</p>" for p in s["paragraphs"]]
        for q in _quotes_after(a, i):
            link = f"{e(video_url)}?t={int(q['start_s'])}"
            parts.append(f'<blockquote><p>«{e(q["text"])}»</p><cite>{e(q["speaker"])}, <a href="{link}">minuto {ts(q["start_s"])}</a></cite></blockquote>')
        if (f := by_section.get(i)) and f["file"] in media_urls:
            parts.append(f'<figure><img src="{e(media_urls[f["file"]])}" alt="{e(f["alt"])}" loading="lazy"><figcaption>{e(f["alt"])}</figcaption></figure>')
    if a.get("internal_links"):
        parts.append("<h2>Para seguir leyendo</h2><ul>" + "".join(f'<li><a href="{e(u)}">{e(titles.get(u, u))}</a></li>' for u in a["internal_links"]) + "</ul>")
    parts.append(f'<p>Video completo: <a href="{e(video_url)}">{e(video_url)}</a></p>')
    return "\n".join(parts)


def youtube_description(summary: str, chs: list[dict], article_url: str = "{ARTICLE_URL}") -> str:
    return f"{summary.strip()}\n\nArtículo con las ideas principales: {article_url}\n\nCapítulos\n{yt_chapters(chs)}\n"


def newsletter(d: dict) -> str:
    return f"Asunto: {d['newsletter_subject']}\nPreencabezado: {d['newsletter_preheader']}\n\n{d['newsletter_body']}\n"


def social(d: dict) -> str:
    return json.dumps({"linkedin": d["linkedin"], "x_thread": d["x_thread"], "instagram": {"slides": d["instagram_slides"], "caption": d["instagram_caption"]}},
                      ensure_ascii=False, indent=2)


def guest_packet(meta: dict, speaker: str, qs: list[dict], segments: list[dict]) -> str:
    """Paquete para que el invitado valide sus citas: cada cita con su contexto (segmento anterior y siguiente)."""
    lines = [f"# Validación de citas: {meta['title']}", "", f"Hola, {speaker.split()[0]}. Estas son las frases suyas que proponemos citar en el artículo del "
             f"episodio. Cada una aparece tal como quedó en la grabación, con el minuto y el contexto. Indique si aprueba cada cita.", ""]
    for q in qs:
        i = q["segment"]
        ctx = [s for s in segments if i - 1 <= s["idx"] <= i + 1]
        lines += [f"## {q['id']} (minuto {ts(q['start_s'])})", "", f"> «{q['text']}»", "", "Contexto:", ""]
        lines += [f"- {s['who']}: {s['text']}" for s in ctx] + ["", "Respuesta: APROBADA / NO APROBADA", ""]
    return "\n".join(lines)
