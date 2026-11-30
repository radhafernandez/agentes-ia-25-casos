"""Redacción de datos sensibles antes del modelo y detección de datos dichos o escritos por el cliente.

Tarjetas (validadas con Luhn), cédula dominicana, CVV y PIN mencionados, correos y teléfonos se reemplazan por etiquetas.
Si el cliente dicta o escribe un número de tarjeta, se registra un riesgo crítico (dato_sensible) con la marca de tiempo,
aunque el texto que ve el modelo ya esté redactado.
"""

from __future__ import annotations

import re

from .schemas import Segment

_CARD = re.compile(r"\b\d(?:[ -]?\d){12,18}\b")
_CEDULA = re.compile(r"\b\d{3}-?\d{7}-?\d\b")
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
_PHONE = re.compile(r"\b(?:\+?1[ -]?)?(?:809|829|849)[ -]?\d{3}[ -]?\d{4}\b")
_CVV = re.compile(r"\b(cvv|cvc|c[oó]digo de seguridad|pin)\b\D{0,20}\d{3,4}\b", re.I)


def luhn(digits: str) -> bool:
    d = [int(c) for c in digits][::-1]
    total = sum(d[0::2]) + sum(sum(divmod(2 * x, 10)) for x in d[1::2])
    return total % 10 == 0


def redact_text(text: str) -> tuple[str, list[str]]:
    found: list[str] = []

    def card(m):
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and luhn(digits):
            found.append("tarjeta")
            return "[TARJETA]"
        return m.group(0)

    text = _CARD.sub(card, text)
    for rx, label in ((_CVV, "CVV"), (_CEDULA, "CEDULA"), (_EMAIL, "CORREO"), (_PHONE, "TELEFONO")):
        if rx.search(text):
            found.append(label.lower())
            text = rx.sub(f"[{label}]", text)
    return text, found


def redact_segments(segments: list[Segment]) -> tuple[list[Segment], list[dict]]:
    out, events = [], []
    for s in segments:
        text, found = redact_text(s.text)
        out.append(s.model_copy(update={"text": text}))
        if s.speaker == "cliente" and any(f in ("tarjeta", "cvv") for f in found):
            events.append({"segment_idx": s.idx, "start_s": s.start_s, "kinds": sorted(set(found))})
    return out, events
