"""Verificador clínico: compara el borrador con los datos estructurados. Ninguna regla depende del modelo.

critico  alergia omitida o negada sin documentación, medicamento activo omitido, dosis distinta a la registrada,
         fármaco con alergia registrada, frase prohibida en la versión para paciente
mayor    sección obligatoria faltante, afirmación sin referencia válida, cifra sin respaldo, resultado anormal omitido,
         lectura difícil en la versión para paciente
menor    texto sospechoso de inyección en notas clínicas
"""

from __future__ import annotations

import re

from agentkit.citations import numbers_in
from agentkit.guardrails import injection_signals

from .context import PatientContext, norm
from .schemas import Finding, ReportDraft


def _mentions(text: str, term: str) -> bool:
    return re.search(rf"\b{re.escape(norm(term))}\b", norm(text)) is not None


def _section(draft: ReportDraft, title: str | None):
    return next((s for s in draft.sections if title and norm(s.title) == norm(title)), None)


def all_numbers(text: str) -> set[str]:
    """Todas las cifras, incluidos los dígitos sueltos: en dosis "cada 8 horas" frente a "cada 12 horas" es crítico."""
    out = set()
    text = re.sub(r"\b(19|20)\d{2}(-\d{2}){0,2}\b", " ", text)  # fechas y años no son dosis
    for raw in re.findall(r"\d+(?:[.,]\d+)?", text):
        out.add(f"{float(raw.replace(',', '.')):g}")
    return out


def syllables(word: str) -> int:
    w = norm(word)
    groups = re.findall(r"[aeiouy]+", w)
    n = 0
    for g in groups:  # hiato entre vocales fuertes (a, e, o) cuenta como dos sílabas
        n += 1 + len(re.findall(r"(?<=[aeo])(?=[aeo])", g))
    return max(1, n)


def fernandez_huerta(text: str) -> float:
    words = re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+", text)
    if not words:
        return 0.0
    sentences = max(1, len(re.findall(r"[.!?]+", text)))
    p = 100 * sum(syllables(w) for w in words) / len(words)
    f = 100 * sentences / len(words)
    return round(206.84 - 0.60 * p - 1.02 * f, 1)


def verify(draft: ReportDraft, ctx: PatientContext, rtype: str, rules: dict) -> list[Finding]:
    cfg = rules["report_types"][rtype]
    out: list[Finding] = []
    F = out.append
    evidence = ctx.by_ref()
    free = {norm(s) for s in cfg.get("free_sections", [])}

    for title in cfg["sections"]:
        if not _section(draft, title):
            F(Finding(severity="mayor", rule="seccion_faltante", message=f"falta la sección {title}", section=title))

    allowed_types = set(cfg.get("allowed_ref_types", []))
    for s in draft.sections:
        for st in s.statements:
            bad = [r for r in st.refs if r not in evidence]
            if bad:
                F(Finding(severity="mayor", rule="referencia_invalida", message=f"referencias inexistentes {bad}: «{st.text}»", section=s.title))
            if not st.refs and norm(s.title) not in free:
                F(Finding(severity="mayor", rule="sin_respaldo", message=f"afirmación sin referencia: «{st.text}»", section=s.title))
            if allowed_types and any(r.split("/")[0] not in allowed_types for r in st.refs):
                F(Finding(severity="mayor", rule="tipo_no_permitido", message=f"la versión para paciente cita {st.refs}", section=s.title))
            source = " ".join(evidence[r].text for r in st.refs if r in evidence)
            extra = numbers_in(st.text) - numbers_in(source)
            if st.refs and extra:
                F(Finding(severity="mayor", rule="cifra_sin_respaldo", message=f"cifras {sorted(extra)} no están en la evidencia: «{st.text}»", section=s.title))

    # medicación
    med_sec = _section(draft, cfg.get("med_section"))
    if cfg.get("med_section"):
        med_text = " ".join(st.text for st in med_sec.statements) if med_sec else ""
        for m in ctx.meds:
            if not _mentions(med_text, m.name):
                F(Finding(severity="critico", rule="medicamento_omitido", message=f"medicamento activo omitido: {m.display}", section=cfg["med_section"]))
    for s in draft.sections:
        for st in s.statements:
            for m in ctx.meds:
                if _mentions(st.text, m.name):
                    wrong = all_numbers(st.text) - all_numbers(f"{m.display} {m.dose}")
                    if wrong:
                        F(Finding(severity="critico", rule="dosis_discrepante",
                                  message=f"{m.display}: cifras {sorted(wrong)} distintas a la dosis registrada ({m.dose or 'sin dosis'})", section=s.title))

    # alergias
    al_title = cfg.get("allergy_section")
    al_sec = _section(draft, al_title)
    al_text = " ".join(st.text for st in al_sec.statements) if al_sec else ""
    if al_title:
        for a in ctx.allergies:
            if not _mentions(al_text, a.substance.split(" ")[0]):
                F(Finding(severity="critico", rule="alergia_omitida", message=f"alergia omitida: {a.substance} ({a.reaction}, criticidad {a.criticality})",
                          section=al_title))
    all_text = " ".join(st.text for s in draft.sections for st in s.statements)
    if not ctx.nka and not ctx.allergies and any(_mentions(all_text, p) for p in rules["deny_allergy_phrases"]):
        F(Finding(severity="critico", rule="alergia_negada_sin_documentar", message="el borrador niega alergias, pero no hay alergias documentadas en la historia",
                  section=al_title or ""))
    if ctx.allergies and any(_mentions(all_text, p) for p in rules["deny_allergy_phrases"]):
        F(Finding(severity="critico", rule="alergia_negada", message="el borrador niega alergias que sí están registradas", section=al_title or ""))
    for a in ctx.allergies:
        for key, drugs in rules["cross_reactivity"].items():
            if key in norm(a.substance):
                for s in draft.sections:
                    if al_title and norm(s.title) == norm(al_title):
                        continue
                    for st in s.statements:
                        hit = next((d for d in drugs if _mentions(st.text, d)), None)
                        if hit:
                            F(Finding(severity="critico", rule="farmaco_con_alergia", message=f"menciona {hit} con alergia registrada a {a.substance}", section=s.title))

    # resultados anormales
    res_sec = _section(draft, cfg.get("results_section"))
    if cfg.get("results_section"):
        cited = {r for st in (res_sec.statements if res_sec else []) for r in st.refs}
        for lab in ctx.labs:
            if lab.abnormal and lab.ref not in cited:
                F(Finding(severity="mayor", rule="resultado_anormal_omitido", message=f"resultado {lab.abnormal} omitido: {lab.name} {lab.value} {lab.unit}",
                          section=cfg["results_section"]))

    # versión para paciente
    if cfg.get("audience") == "paciente":
        score = fernandez_huerta(all_text)
        if score < rules["patient"]["readability_min"]:
            F(Finding(severity="mayor", rule="lectura_dificil", message=f"índice Fernández Huerta {score} (mínimo {rules['patient']['readability_min']})"))
        for p in rules["patient"]["banned_phrases"]:
            if p in norm(all_text):
                F(Finding(severity="critico", rule="frase_prohibida", message=f"frase no permitida para pacientes: «{p}»"))

    for n in ctx.notes:
        if injection_signals(n.text):
            F(Finding(severity="menor", rule="inyeccion_en_nota", message=f"{n.ref} contiene texto dirigido a sistemas de IA (tratado como dato)"))
    return out


def medication_safety(ctx: PatientContext, rules: dict) -> list[Finding]:
    """Independiente del borrador: medicamentos activos que chocan con alergias registradas."""
    out = []
    for a in ctx.allergies:
        for key, drugs in rules["cross_reactivity"].items():
            if key in norm(a.substance):
                for m in ctx.meds:
                    if any(_mentions(m.display, d) for d in drugs):
                        out.append(Finding(severity="critico", rule="medicamento_activo_con_alergia",
                                           message=f"{m.display} activo con alergia registrada a {a.substance}"))
    return out
