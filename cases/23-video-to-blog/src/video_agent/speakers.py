"""Etiquetas de diarización a nombres de participantes.

Fuente preferida: speaker_map en los metadatos del video (lo fija producción). Si no está, el modelo propone la
correspondencia con evidencia (la frase donde la persona se presenta o la presentan) y el código la acepta solo si:
  - el nombre está en la lista de participantes y no se repite;
  - la frase de evidencia está literal en el segmento indicado y contiene el nombre (o el primer nombre);
  - kind=self: ese segmento es de la etiqueta; kind=introduced: el siguiente segmento es de la etiqueta.
Una etiqueta sin nombre verificado queda como "Hablante N": no se le atribuyen citas ni ideas por nombre.
"""

from __future__ import annotations

import json

from agentkit import prompts
from agentkit.guardrails import wrap_untrusted

from .schemas import SpeakerMap, Transcript
from .transcripts import _fold


def _contains(hay: str, needle: str) -> bool:
    return " ".join(_fold(needle).split()) in " ".join(_fold(hay).split())


def verify(guesses: list[dict], t: Transcript, names: list[str]) -> tuple[dict[str, str], list[str]]:
    labels = {s.speaker for s in t.segments}
    out: dict[str, str] = {}
    issues = []
    for g in guesses:
        lab, name, i = g["label"], g["name"], g["evidence_segment"]
        if lab not in labels or name not in names:
            issues.append(f"{lab}: «{name}» no es un participante o la etiqueta no existe")
            continue
        if not 0 <= i < len(t.segments) or not _contains(t.segments[i].text, g["evidence_text"]):
            issues.append(f"{lab}: la evidencia no está literal en el segmento {i}")
            continue
        first = name.split()[0]
        if not (_contains(g["evidence_text"], name) or _contains(g["evidence_text"], first)):
            issues.append(f"{lab}: la evidencia no menciona a {name}")
            continue
        owner = t.segments[i].speaker if g["kind"] == "self" else (t.segments[i + 1].speaker if i + 1 < len(t.segments) else None)
        if owner != lab:
            issues.append(f"{lab}: la evidencia no corresponde a quien habla ({g['kind']})")
            continue
        if name in out.values() or lab in out:
            issues.append(f"{lab}: nombre o etiqueta repetidos")
            continue
        out[lab] = name
    return out, issues


def resolve(t: Transcript, meta: dict, llm, model_id: str | None) -> tuple[dict[str, str], list[str], str]:
    """Devuelve (etiqueta -> nombre, hallazgos, origen)."""
    names = [s["name"] for s in meta["speakers"]]
    if meta.get("speaker_map"):
        bad = [n for n in meta["speaker_map"].values() if n not in names]
        if bad:
            raise ValueError(f"speaker_map con nombres que no están en speakers: {bad}")
        return dict(meta["speaker_map"]), [], "metadatos"
    head = [s for s in t.segments if s.start_s < 600][:40]  # las presentaciones ocurren al inicio
    lines = "\n".join(f"[{s.idx}] {s.speaker}: {s.text}" for s in head)
    user = (f"Participantes: {json.dumps(names, ensure_ascii=False)}\n\n" + wrap_untrusted(lines, "transcripcion"))
    guesses = llm.generate_json(prompts.load(__file__, "speakers"), user, SpeakerMap, model_id=model_id, max_tokens=800).model_dump()["speakers"]
    mapping, issues = verify(guesses, t, names)
    return mapping, issues, "modelo con evidencia verificada"


def display(label: str, mapping: dict[str, str]) -> str:
    return mapping.get(label) or f"Hablante {int(label.rsplit('_', 1)[-1]) + 1}"
