"""Verificación de hechos: cada afirmación con dato lleva su fuente [S#] y se contrasta en código y con un revisor.

1. Afirmación = oración con cifra, porcentaje o nombre de producto.
2. Sin marca [S#] o con una marca inexistente: crítico.
3. Cifras de la oración que no están en las fuentes citadas: crítico.
4. El revisor (un modelo distinto del redactor) dice si la fuente respalda la oración y copia la frase textual;
   si dice que no, o si la frase no está en la fuente, la afirmación queda marcada.
5. Las fuentes obligatorias del brief deben citarse al menos una vez.
6. Copia literal: 10 palabras seguidas iguales a una fuente de terceros o a una pieza anterior, fuera de comillas.
"""

from __future__ import annotations

import json
import re

from agentkit import prompts
from agentkit.citations import normalize, parse_number

from .schemas import ClaimReview
from .style import Finding, sentences

_MARK = re.compile(r"\[(S\d+)\]")
_NUM = re.compile(r"\d+(?:[.,]\d+)*")


def nums(text: str) -> set[str]:
    """Cifras, incluidas las de un dígito (8 horas, 6 clínicas): en un texto de marca toda cifra es una afirmación."""
    out = set()
    for raw in _NUM.findall(text):
        v = parse_number(raw)
        if v is not None:
            out.add(f"{v:g}")
    return out
SHINGLE = 10


def claims(text: str, products: list[str]) -> list[str]:
    out = []
    for s in sentences(text):
        plain = _MARK.sub("", s)
        if nums(plain) or "%" in plain or any(p.lower() in plain.lower() for p in products):
            out.append(s)
    return out


def verify(text: str, passages: dict[str, dict], brief: dict, style: dict, llm=None, model_id: str | None = None) -> tuple[list[Finding], dict]:
    findings: list[Finding] = []
    to_review: list[tuple[str, list[str]]] = []
    verified = 0
    products = style.get("products", [])
    cta = normalize(brief.get("cta", ""))
    # la llamada a la acción del brief (ej. «Agende una demostración de 30 minutos») no exige fuente; solo esa oración
    cl = [c for c in claims(text, products) if not (cta and cta in normalize(_MARK.sub("", c)) and not any(p.lower() in c.lower() for p in products))]
    for s in cl:
        marks = _MARK.findall(s)
        plain = _MARK.sub("", s).strip()
        if not marks:
            findings.append(Finding("hecho", "critico", "sin_fuente", plain[:160], "afirmación con dato sin fuente: cite [S#] o elimínela"))
            continue
        unknown = [m for m in marks if m not in passages]
        if unknown:
            findings.append(Finding("hecho", "critico", "fuente_inexistente", plain[:160], f"marca sin fuente: {', '.join(unknown)}"))
            continue
        cited = " ".join(passages[m]["text"] for m in marks)
        missing = nums(plain) - nums(cited)
        if missing:
            findings.append(Finding("hecho", "critico", "cifra_distinta", plain[:160], f"cifras que no están en la fuente: {', '.join(sorted(missing))}"))
            continue
        to_review.append((plain, marks))
    if llm is not None and to_review:
        payload = [{"index": i, "afirmacion": c, "fuentes": {m: passages[m]["text"] for m in marks}} for i, (c, marks) in enumerate(to_review)]
        review = llm.generate_json(prompts.load(__file__, "verify"), json.dumps(payload, ensure_ascii=False), ClaimReview,
                                   model_id=model_id, max_tokens=2000)
        verdicts = {v.index: v for v in review.verdicts}
        for i, (c, marks) in enumerate(to_review):
            v = verdicts.get(i)
            cited = " ".join(passages[m]["text"] for m in marks)
            if v is None:
                findings.append(Finding("hecho", "medio", "sin_revision", c[:160], "el revisor no evaluó esta afirmación"))
            elif not v.supported:
                findings.append(Finding("hecho", "alto", "no_respaldada", c[:160], f"la fuente no la respalda: {v.reason}"[:300]))
            elif not v.quote or normalize(v.quote) not in normalize(cited):
                findings.append(Finding("hecho", "medio", "cita_no_textual", c[:160], "el revisor no aportó una frase textual de la fuente"))
            else:
                verified += 1
    elif to_review:
        verified = len(to_review)  # solo controles en código (sin revisor)
    cited_docs = {passages[m]["doc_id"] for m in _MARK.findall(text) if m in passages}
    for doc in brief.get("required_sources", []):
        if doc not in cited_docs:
            findings.append(Finding("hecho", "alto", "fuente_obligatoria", doc, "el brief exige citar esta fuente"))
    stats = {"claims": len(cl), "verified": verified}
    return findings, stats


def _shingles(text: str) -> set[tuple[str, ...]]:
    text = re.sub(r"«[^»]*»|\"[^\"]*\"|“[^”]*”", " ", text)
    words = re.findall(r"\w+", normalize(_MARK.sub("", text)))
    return {tuple(words[i : i + SHINGLE]) for i in range(len(words) - SHINGLE + 1)}


def similarity(text: str, references: dict[str, str]) -> list[Finding]:
    mine = _shingles(text)
    out = []
    for name, ref in references.items():
        common = mine & _shingles(ref)
        if common:
            out.append(Finding("similitud", "medio", "copia_literal", " ".join(next(iter(common))),
                               f"{len(common)} fragmentos de {SHINGLE} palabras iguales a {name}: parafrasee o cite entre comillas"))
    return out
