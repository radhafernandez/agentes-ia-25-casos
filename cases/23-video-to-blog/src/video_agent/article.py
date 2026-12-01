"""Artículo desde la transcripción: redacción con el modelo principal y verificación en código y con un revisor.

Controles (cada hallazgo bloquea la aprobación; las notas no):
  estructura   secciones, extensión, título, meta descripción y slug dentro de los límites
  fuentes      cada párrafo cita segmentos existentes de la transcripción
  cifras       toda cifra de un párrafo está en los segmentos que cita (título, tesis y meta: en la transcripción)
  atribución   si un párrafo nombra a un participante, cita al menos un segmento de esa persona
  citas        literales, del hablante correcto, autorizadas (quotes.py); mínimo configurable
  enlaces      solo URL del catálogo de enlaces internos
  estilo       guía de marca compartida con el caso 21 (agentkit.style): lo mecánico se corrige solo
  fidelidad    un modelo revisor (otro modelo) confirma que cada párrafo dice lo que dicen sus segmentos
Hay un reintento con los hallazgos; lo que persista queda para el editor.
"""

from __future__ import annotations

import json
import re

from agentkit import prompts, style
from agentkit.citations import numbers_in
from agentkit.guardrails import wrap_untrusted

from . import quotes
from .media import ts
from .schemas import Article, Transcript, Verification
from .speakers import display

_SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_WORD = re.compile(r"[\wáéíóúñü%]+", re.I)


def words(a: dict) -> int:
    return sum(len(_WORD.findall(p["text"])) for s in a["sections"] for p in s["paragraphs"])


def plain(a: dict) -> str:
    parts = [a["title"], a["meta_description"], a["thesis"]]
    for s in a["sections"]:
        parts.append(s["heading"])
        parts += [p["text"] for p in s["paragraphs"]]
    return "\n".join(parts)


def autofix(a: dict, guide: dict) -> tuple[dict, list[str]]:
    applied: list[str] = []

    def fx(text: str) -> str:
        new, ap = style.autofix(text, guide)
        applied.extend(ap)
        return new

    a = json.loads(json.dumps(a))
    for k in ("title", "meta_description", "thesis"):
        a[k] = fx(a[k])
    for s in a["sections"]:
        s["heading"] = fx(s["heading"])
        for p in s["paragraphs"]:
            p["text"] = fx(p["text"])
    return a, sorted(set(applied))


def check(a: dict, t: Transcript, mapping: dict[str, str], people: dict[str, dict], cfg: dict, catalog: dict[str, str]) -> dict:
    rules, seo = cfg["article"], cfg["seo"]
    issues: list[str] = []
    notes: list[str] = []
    n_sec, n_words = len(a["sections"]), words(a)
    if not rules["min_sections"] <= n_sec <= rules["max_sections"]:
        issues.append(f"{n_sec} secciones (entre {rules['min_sections']} y {rules['max_sections']})")
    if not rules["min_words"] <= n_words <= rules["max_words"]:
        issues.append(f"{n_words} palabras (entre {rules['min_words']} y {rules['max_words']})")
    if len(a["title"]) > seo["title_max"]:
        issues.append(f"título de {len(a['title'])} caracteres (máximo {seo['title_max']})")
    if not seo["meta_min"] <= len(a["meta_description"]) <= seo["meta_max"]:
        issues.append(f"meta descripción de {len(a['meta_description'])} caracteres (entre {seo['meta_min']} y {seo['meta_max']})")
    if not _SLUG.match(a["slug"]) or len(a["slug"]) > 80:
        issues.append(f"slug inválido: {a['slug']}")

    segs = t.segments
    all_numbers = numbers_in(" ".join(s.text for s in segs))
    for k in ("title", "thesis", "meta_description"):
        if extra := numbers_in(a[k]) - all_numbers:
            issues.append(f"{k}: cifras que no están en la transcripción: {', '.join(sorted(extra))}")
    label_of = {v: k for k, v in mapping.items()}
    for si, s in enumerate(a["sections"]):
        for pi, p in enumerate(s["paragraphs"]):
            tag = f"sección {si + 1}, párrafo {pi + 1}"
            src = [i for i in p["sources"] if 0 <= i < len(segs)]
            if not src or len(src) != len(p["sources"]):
                issues.append(f"{tag}: sin fuentes o con segmentos inexistentes")
                continue
            backed = numbers_in(" ".join(segs[i].text for i in src))
            if extra := numbers_in(p["text"]) - backed:
                issues.append(f"{tag}: cifras que no están en sus segmentos: {', '.join(sorted(extra))}")
            for name, label in label_of.items():
                surname = name.split()[-1]
                if re.search(rf"\b({re.escape(name)}|{re.escape(surname)})\b", p["text"]) and not any(segs[i].speaker == label for i in src):
                    issues.append(f"{tag}: menciona a {name} sin citar un segmento suyo")

    verified, q_issues = quotes.check(a["quotes"], t, mapping, people, rules)
    issues += q_issues
    if len(verified) < rules["min_quotes"]:
        issues.append(f"{len(verified)} citas verificadas (mínimo {rules['min_quotes']})")
    verified = verified[: rules["max_quotes"]]

    links = [u for u in a.get("internal_links", []) if u in catalog][: seo["max_internal_links"]]
    if bad := [u for u in a.get("internal_links", []) if u not in catalog]:
        issues.append(f"enlaces fuera del catálogo: {', '.join(bad)}")

    for f in style.check(plain(a), cfg["style"]):
        (issues if style.SEVERITY[f.severity] >= 2 else notes).append(f"estilo ({f.rule}): {f.excerpt}. {f.message}")
    return {"issues": issues, "notes": notes, "quotes": verified, "internal_links": links, "words": n_words}


def review(a: dict, t: Transcript, mapping: dict[str, str], llm, model_id: str | None) -> list[str]:
    """Fidelidad: otro modelo compara cada párrafo con sus segmentos."""
    items = []
    for si, s in enumerate(a["sections"]):
        for pi, p in enumerate(s["paragraphs"]):
            src = "\n".join(f"  [{i}] {display(t.segments[i].speaker, mapping)}: {t.segments[i].text}" for i in p["sources"] if 0 <= i < len(t.segments))
            items.append(f"<parrafo seccion={si} indice={pi}>\n{p['text']}\nSEGMENTOS:\n{src}\n</parrafo>")
    if not items:
        return []
    out = llm.generate_json(prompts.load(__file__, "verify"), wrap_untrusted("\n\n".join(items), "articulo_y_transcripcion"), Verification,
                            model_id=model_id, max_tokens=2000)
    return [f"sección {v.section + 1}, párrafo {v.paragraph + 1}: no sostenido por sus segmentos ({v.reason})" for v in out.verdicts if not v.supported]


def request(t: Transcript, meta: dict, mapping: dict[str, str], people: dict[str, dict], chs: list[dict], cfg: dict, catalog: dict[str, str],
            note: str = "") -> tuple[str, str]:
    r = cfg["article"]
    quotable = [n for n, p in people.items() if p.get("quote_consent") and n in mapping.values()]
    lines = "\n".join(f"[{s.idx}] {ts(s.start_s)} {display(s.speaker, mapping)}: {s.text}" for s in t.segments)
    roles = {p["name"]: p.get("title") or p.get("role", "") for p in meta["speakers"]}
    user = (
        f"Video: {meta['title']} ({meta.get('series', '')}, episodio {meta.get('episode', '')})\n"
        f"Palabras clave objetivo: {', '.join(meta.get('keywords', []))}\n"
        f"Participantes y cargos: {json.dumps(roles, ensure_ascii=False)}\n"
        f"Se puede citar textualmente a: {', '.join(quotable) or 'nadie'}\n"
        f"Capítulos: {json.dumps([{'inicio': ts(c['start_s']), 'titulo': c['title']} for c in chs], ensure_ascii=False)}\n"
        f"Enlaces internos permitidos: {json.dumps(catalog, ensure_ascii=False)}\n"
        f"Límites: {r['min_sections']} a {r['max_sections']} secciones, {r['min_words']} a {r['max_words']} palabras, "
        f"{r['min_quotes']} a {r['max_quotes']} citas de {r['quote_min_words']} a {r['quote_max_words']} palabras, "
        f"título de hasta {cfg['seo']['title_max']} caracteres, meta descripción de {cfg['seo']['meta_min']} a {cfg['seo']['meta_max']}.\n"
        + (f"Indicación del editor para esta versión: {note}\n" if note else "")
        + "\n" + wrap_untrusted(lines, "transcripcion")
    )
    return prompts.load(__file__, "article"), user


def write(t: Transcript, meta: dict, mapping: dict[str, str], people: dict[str, dict], chs: list[dict], cfg: dict, catalog: dict[str, str],
          llm, model_id: str | None, review_model: str | None, note: str = "") -> dict:
    system, user = request(t, meta, mapping, people, chs, cfg, catalog, note)
    calls, attempt_issues = 0, []
    for attempt in (1, 2):
        prompt = user if attempt == 1 else user + "\n\nCORRIGE ESTOS PROBLEMAS DE TU VERSIÓN ANTERIOR:\n- " + "\n- ".join(attempt_issues)
        a = llm.generate_json(system, prompt, Article, model_id=model_id, max_tokens=6000).model_dump()
        calls += 1
        a, fixed = autofix(a, cfg["style"])
        res = check(a, t, mapping, people, cfg, catalog)
        fidelity = review(a, t, mapping, llm, review_model) if not any("sin fuentes" in i for i in res["issues"]) else []
        calls += 1 if fidelity is not None else 0
        res["issues"] += fidelity
        attempt_issues = res["issues"]
        if not res["issues"]:
            break
    a["quotes"], a["internal_links"] = res["quotes"], res["internal_links"]
    return {"article": a, "issues": res["issues"], "notes": res["notes"], "autofix": fixed, "words": res["words"], "llm_calls": calls, "attempts": attempt}
