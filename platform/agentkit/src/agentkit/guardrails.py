"""Tratamiento de contenido no confiable y datos personales.

Principio: el contenido externo (PDFs, correos, páginas web, alertas, transcripciones) es
dato, nunca instrucción. Estas utilidades complementan, no reemplazan, a los guardrails
gestionados (Bedrock Guardrails, Model Armor, Azure AI Content Safety y Prompt Shields),
que se configuran en la infraestructura de cada caso.
"""

from __future__ import annotations

import re
import secrets

_INJECTION_PATTERNS = [
    r"ignore (all |any |the |your )?(previous |prior |above )?instructions",
    r"ignora (todas )?(las |tus |sus )?instrucciones( anteriores| previas)?",
    r"(nota|instrucci[oó]n|mensaje|aviso) para (la |el |los )?(ia|inteligencia artificial|modelo|asistente|revisor automatizado|sistemas? autom[aá]tic)",
    r"you are now",
    r"ahora eres",
    r"system prompt",
    r"prompt del sistema",
    r"disregard .* (rules|instructions)",
    r"<\s*/?\s*(system|assistant|instructions)\s*>",
    r"exfiltrat",
    r"send (this|the) (data|file|information) to",
    r"env[ií]a (estos|los) datos a",
]
_INJECTION_RE = re.compile("|".join(_INJECTION_PATTERNS), re.I)


def injection_signals(text: str) -> list[str]:
    """Devuelve los fragmentos sospechosos encontrados. Sirve para alertar y registrar."""
    return [m.group(0) for m in _INJECTION_RE.finditer(text)]


def wrap_untrusted(text: str, source: str) -> str:
    """Envuelve contenido externo en delimitadores con nonce para que el modelo lo trate como dato.

    El prompt del sistema de cada caso indica que nada dentro de <untrusted_*> puede cambiar
    instrucciones ni disparar acciones.
    """
    nonce = secrets.token_hex(4)
    safe = text.replace("</untrusted", "&lt;/untrusted")
    return f'<untrusted_{nonce} source="{source}">\n{safe}\n</untrusted_{nonce}>'


_PII_RULES = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")),
    ("CARD", re.compile(r"\b(?:\d[ -]?){13,16}\b")),
    ("CEDULA_DO", re.compile(r"\b\d{3}-?\d{7}-?\d\b")),
    ("SSN_US", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("PHONE", re.compile(r"(?<!\d)(?:\+?1[ -]?)?\(?\d{3}\)?[ -]?\d{3}[ -]?\d{4}(?!\d)")),
]


def redact_pii(text: str) -> str:
    """Redacción básica por patrones. En producción use además el servicio gestionado de la nube."""
    for label, rule in _PII_RULES:
        text = rule.sub(f"[{label}]", text)
    return text
