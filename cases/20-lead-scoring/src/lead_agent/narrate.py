"""Explicación de la puntuación y primer mensaje sugerido, redactados por el modelo y verificados en código.

- La explicación solo puede usar cifras de los hechos entregados (probabilidad, decil, valores de los factores).
- El mensaje es un borrador para el vendedor: nunca se envía. No lleva cifras ajenas a los hechos, ni promesas
  de precio, descuento o garantía. Si no pasa los controles, no hay borrador.
- Sin consentimiento de contacto, opt-out o grupo de control: no hay borrador.
"""

from __future__ import annotations

import json
import re

from agentkit import prompts
from agentkit.citations import numbers_in

from .schemas import Narrative

FORBIDDEN = re.compile(r"\b(descuento|gratis|gratuito|garantiz\w*|sin costo|precio especial|oferta|discount|free|guarantee\w*)\b", re.I)
MAX_WORDS = 120


def template_explanation(score: dict, factors: list[dict]) -> str:
    parts = [f"{f['label']} ({f['value']}) {f['direction']}" for f in factors]
    return f"Probabilidad estimada {score['score']} % (decil {score['decile']} de 10). Factores principales: " + "; ".join(parts) + "."


def write(lead: dict, firmo: dict | None, signals: dict, score: dict, factors: list[dict], rep: dict | None,
          allow_message: bool, llm, model_id: str | None = None) -> tuple[str, str, list[str]]:
    facts = {"probabilidad_pct": score["score"], "decil": score["decile"], "factores": factors,
             "empresa": (firmo or {}).get("company", ""), "cargo": lead.get("title", ""), "nombre": lead.get("name", ""),
             "necesidad": signals.get("use_case", ""), "vendedor": (rep or {}).get("name", ""), "redactar_mensaje": allow_message}
    issues: list[str] = []
    try:
        out = llm.generate_json(prompts.load(__file__, "narrate"), json.dumps(facts, ensure_ascii=False), Narrative,
                                model_id=model_id, max_tokens=900)
    except Exception as e:  # el modelo no responde: la puntuación sigue siendo válida
        return template_explanation(score, factors), "", [f"redacción no disponible ({type(e).__name__}); explicación de plantilla"]
    allowed = numbers_in(json.dumps(facts, ensure_ascii=False))
    expl = out.explanation.strip()
    if not expl or len(expl.splitlines()) > 3 or numbers_in(expl) - allowed:
        issues.append("la explicación del modelo trae cifras ajenas a los hechos o excede 3 líneas; se usa la plantilla")
        expl = template_explanation(score, factors)
    msg = out.first_message.strip() if allow_message else ""
    if msg:
        if numbers_in(msg) - allowed:
            issues.append("el borrador trae cifras ajenas a los hechos; se descarta")
            msg = ""
        elif FORBIDDEN.search(msg):
            issues.append("el borrador promete precio, descuento o garantía; se descarta")
            msg = ""
        elif len(msg.split()) > MAX_WORDS:
            issues.append(f"el borrador supera {MAX_WORDS} palabras; se descarta")
            msg = ""
    return expl, msg, issues
