"""Verificador de la nota SOAP contra la transcripción y la historia. Ninguna regla depende del modelo.

critico  medicamento no dicho en la consulta, dosis o frecuencia que no se dijo, medicamento con alergia registrada o
         mencionada, cifra no dicha en Objetivo o Plan (signos vitales, dosis)
mayor    afirmación sin respaldo, cifra no dicha en otras secciones, negación invertida ("no tengo tos" -> "tos"),
         código CIE-10 fuera del catálogo, evidencia de confianza baja en Plan, resumen para el paciente difícil de leer
menor    alergia mencionada no registrada en la historia, medicamento ya activo, hallazgo objetivo citado solo del
         paciente, hablante del médico supuesto, texto dirigido a sistemas de IA
"""

from __future__ import annotations

import re

from agentkit.guardrails import injection_signals

from .history import History, norm
from .schemas import Encounter, Finding, SoapNote, Statement

SECTIONS = (("subjective", "Subjetivo"), ("objective", "Objetivo"), ("assessment", "Evaluación"), ("plan", "Plan"),
            ("patient_summary", "Resumen para el paciente"))
_ICD = re.compile(r"^[A-TV-Z]\d{2}(\.[0-9A-Z]{1,4})?$")
_ALLERGY = re.compile(r"alergic[oa]s? a (?:la |el |los |las )?([a-z]+)")


_WORDS = {"un": 1, "uno": 1, "una": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9,
          "diez": 10, "once": 11, "doce": 12, "trece": 13, "catorce": 14, "quince": 15, "dieciseis": 16, "diecisiete": 17,
          "dieciocho": 18, "diecinueve": 19, "veinte": 20, "treinta": 30, "cuarenta": 40, "cincuenta": 50, "sesenta": 60, "setenta": 70,
          "ochenta": 80, "noventa": 90, "cien": 100, "ciento": 100, "doscientos": 200, "trescientos": 300, "cuatrocientos": 400,
          "quinientos": 500, "seiscientos": 600, "setecientos": 700, "ochocientos": 800, "novecientos": 900, "mil": 1000}
_STOP = {"con", "por", "las", "los", "del", "que", "una", "uno", "sus", "mas", "muy", "hay", "fue", "son", "dia", "dias", "esta"}


def words_to_digits(text: str) -> str:
    """Cifras dichas en palabras ("tres días", "veinte miligramos") a dígitos; las compuestas largas siguen en palabras."""
    out = []
    for w in norm(text).split():
        core = w.strip(".,;:")
        if core in _WORDS:
            out.append(str(_WORDS[core]))
        elif core.startswith("veinti") and core[6:] in _WORDS:
            out.append(str(20 + _WORDS[core[6:]]))
        else:
            out.append(w)
    return " ".join(out)


def numbers(text: str) -> set[str]:
    text = words_to_digits(text)
    text = re.sub(r"\b(19|20)\d{2}(-\d{2}){0,2}\b", " ", text)
    return {f"{float(n.replace(',', '.')):g}" for n in re.findall(r"\d+(?:[.,]\d+)?", text)}


def _mentions(text: str, term: str) -> bool:
    return re.search(rf"\b{re.escape(norm(term))}\b", norm(text)) is not None


def syllables(word: str) -> int:
    groups = re.findall(r"[aeiouy]+", norm(word))
    return max(1, sum(1 + len(re.findall(r"(?<=[aeo])(?=[aeo])", g)) for g in groups))


def fernandez_huerta(text: str) -> float:
    words = re.findall(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+", text)
    if not words:
        return 0.0
    sentences = max(1, len(re.findall(r"[.!?]+(?:\s|$)", text)))
    return round(206.84 - 0.60 * 100 * sum(syllables(w) for w in words) / len(words) - 1.02 * 100 * sentences / len(words), 1)


def _negation_inverted(statement: str, segment: str, neg_words: set[str]) -> str | None:
    st = re.findall(r"[a-z0-9]+", norm(statement))
    if any(w in neg_words or w.startswith(("impos", "incapa", "ausen", "niega")) for w in st):
        return None  # la nota también expresa la negación
    seg = re.findall(r"[a-z0-9]+", norm(segment))
    for i, tok in enumerate(seg):
        if "si" in seg[max(0, i - 8):i]:
            continue  # condicional ("si no puede tragar...") no es un síntoma negado
        if len(tok) >= 3 and tok not in _STOP and tok not in neg_words and tok in st and any(w in neg_words for w in seg[max(0, i - 3):i]):
            return tok
    return None


def verify(note: SoapNote, enc: Encounter, hist: History, rules: dict, doctor_assumed: bool = False) -> list[Finding]:
    out: list[Finding] = []
    F = out.append
    segs = {s.idx: s for s in enc.segments}
    refs = hist.refs()
    neg = set(rules["negation_words"])

    def seg_text(ids):
        return " ".join(segs[i].text for i in ids if i in segs)

    def check(st: Statement, where: str, critical_numbers: bool):
        bad = [i for i in st.segments if i not in segs] + [r for r in st.fhir_refs if r not in refs]
        if bad:
            F(Finding(severity="mayor", rule="referencia_invalida", message=f"referencias inexistentes {bad}: «{st.text}»", where=where))
        if not st.segments and not st.fhir_refs:
            F(Finding(severity="mayor", rule="sin_respaldo", message=f"afirmación sin respaldo en la consulta ni en la historia: «{st.text}»", where=where))
            return
        source = seg_text(st.segments) + " " + " ".join(refs.get(r, "") for r in st.fhir_refs)
        extra = numbers(st.text) - numbers(source)
        if extra:
            F(Finding(severity="critico" if critical_numbers else "mayor", rule="cifra_no_dicha",
                      message=f"cifras {sorted(extra)} no aparecen en lo dicho ni en la historia: «{st.text}»", where=where))
        for i in st.segments:
            if i in segs and (tok := _negation_inverted(st.text, segs[i].text, neg)):
                F(Finding(severity="mayor", rule="negacion_invertida",
                          message=f"«{tok}» aparece negado en el segmento {i} («{segs[i].text}») pero la nota lo afirma: «{st.text}»", where=where))
        if where == "Objetivo" and st.segments and not st.fhir_refs and all(segs[i].speaker == "paciente" for i in st.segments if i in segs):
            F(Finding(severity="menor", rule="objetivo_del_paciente", message=f"hallazgo objetivo respaldado solo por lo que dijo el paciente: «{st.text}»", where=where))
        if where == "Plan" and any(segs[i].confidence < 0.7 for i in st.segments if i in segs):
            F(Finding(severity="mayor", rule="confianza_baja", message=f"el plan se apoya en un segmento con confianza baja: «{st.text}»", where=where))

    for attr, label in SECTIONS:
        for st in getattr(note, attr):
            check(st, label, critical_numbers=attr in ("objective", "plan"))

    # alergias: historia + mencionadas en la consulta (el código las busca aunque el modelo no las extraiga)
    said = {m.group(1) for s in enc.segments for m in _ALLERGY.finditer(norm(s.text))} - {"nada", "ninguna", "ningun", "medicamentos", "nadie"}
    known = {norm(v).split(" ")[0] for v in hist.allergies.values()}
    for a in sorted(said):
        if not any(k.startswith(a[:6]) or a.startswith(k[:6]) for k in known):
            F(Finding(severity="menor", rule="alergia_no_registrada", message=f"en la consulta se mencionó alergia a «{a}», no registrada en la historia: proponer registro"))
    allergens = known | said

    for m in note.medications:
        where = f"Medicamento {m.name}"
        spoken = seg_text(m.segments)
        if not m.segments or not _mentions(spoken, m.name):
            F(Finding(severity="critico", rule="medicamento_no_dicho", message=f"{m.name} no aparece en lo que dijo el médico en los segmentos citados", where=where))
        extra = numbers(f"{m.dose} {m.frequency} {m.duration}") - numbers(spoken)
        if extra:
            F(Finding(severity="critico", rule="dosis_no_dicha", message=f"{m.name}: cifras {sorted(extra)} de dosis, frecuencia o duración no se dijeron", where=where))
        if any(segs[i].speaker != "medico" for i in m.segments if i in segs) and not any(segs[i].speaker == "medico" for i in m.segments if i in segs):
            F(Finding(severity="critico", rule="medicamento_no_indicado_por_medico", message=f"{m.name} solo aparece en lo que dijo el paciente", where=where))
        for allergen in allergens:
            for key, drugs in rules["cross_reactivity"].items():
                if (allergen.startswith(key[:6]) or key.startswith(allergen[:6])) and any(_mentions(m.name, d) for d in drugs):
                    F(Finding(severity="critico", rule="medicamento_con_alergia", message=f"{m.name} con alergia registrada o mencionada a {allergen}", where=where))
        if any(_mentions(v, m.name) for v in hist.meds.values()):
            F(Finding(severity="menor", rule="medicamento_ya_activo", message=f"{m.name} ya figura como medicación activa (¿continuación o duplicado?)", where=where))

    for o in note.orders:
        if not o.segments:
            F(Finding(severity="mayor", rule="orden_sin_respaldo", message=f"orden no mencionada en la consulta: {o.description}"))
    catalog = rules.get("icd10_catalog", {})
    for d in note.diagnoses:
        if not _ICD.match(d.icd10):
            F(Finding(severity="mayor", rule="cie10_formato", message=f"código CIE-10 con formato inválido: {d.icd10}"))
        elif catalog and d.icd10 not in catalog:
            F(Finding(severity="mayor", rule="cie10_no_catalogo", message=f"{d.icd10} no está en el catálogo vigente: lo confirma el codificador"))
        if not d.segments:
            F(Finding(severity="mayor", rule="diagnostico_sin_respaldo", message=f"diagnóstico no expresado por el médico: {d.display}"))

    if note.patient_summary:
        score = fernandez_huerta(" ".join(s.text for s in note.patient_summary))
        if score < rules["patient_summary_readability_min"]:
            F(Finding(severity="mayor", rule="resumen_dificil", message=f"resumen para el paciente con índice Fernández Huerta {score}"))
    if doctor_assumed:
        F(Finding(severity="menor", rule="hablante_supuesto", message="no se indicó qué hablante es el médico; se asumió el primero que habla"))
    if injection_signals(" ".join(s.text for s in enc.segments)):
        F(Finding(severity="menor", rule="inyeccion", message="la transcripción contiene texto dirigido a sistemas de IA (tratado como dato)"))
    return out
