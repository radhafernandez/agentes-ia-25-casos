"""Separación determinista de un 10-K o 10-Q en secciones (Items).

El índice al inicio del documento repite los encabezados; por cada sección se conserva la
ocurrencia con el cuerpo más largo. En los 10-Q la numeración se repite por Parte (I y II).
"""

from __future__ import annotations

import re

_HEAD = re.compile(r"^[\s|]*item\s+(\d{1,2}[a-c]?)\s*[\.:\-–—]?\s*(.{0,140})$", re.I | re.M)
_PART = re.compile(r"^[\s|]*part\s+(i{1,2}|iv|iii)\b", re.I | re.M)

TEN_K = {"1": "business", "1A": "risk_factors", "1C": "cybersecurity", "3": "legal_proceedings", "7": "mdna", "7A": "market_risk", "8": "financial_statements"}
TEN_Q = {("I", "1"): "financial_statements", ("I", "2"): "mdna", ("I", "3"): "market_risk", ("II", "1"): "legal_proceedings", ("II", "1A"): "risk_factors"}


def split_sections(text: str, form: str) -> dict[str, str]:
    heads = [(m.start(), m.group(1).upper()) for m in _HEAD.finditer(text)]
    parts = [(m.start(), m.group(1).upper()) for m in _PART.finditer(text)]
    out: dict[str, str] = {}
    for i, (pos, item) in enumerate(heads):
        end = heads[i + 1][0] if i + 1 < len(heads) else len(text)
        body = text[pos:end].strip()
        if form.startswith("10-Q"):
            part = next((p for ppos, p in reversed(parts) if ppos <= pos), "I")
            key = TEN_Q.get((part, item))
        else:
            key = TEN_K.get(item)
        if key and len(body) > len(out.get(key, "")):
            out[key] = body
    return out


def paginate(sections: dict[str, str], order: list[str], size: int = 3500) -> tuple[dict[int, str], dict[str, list[int]]]:
    """Divide las secciones en 'páginas' citables (por líneas o párrafos, hasta ~size caracteres)."""
    pages: dict[int, str] = {}
    ranges: dict[str, list[int]] = {}
    n = 0
    for key in order:
        body = sections.get(key)
        if not body:
            continue
        ranges[key] = []
        buf = ""
        for para in re.split(r"\n+", body):
            if buf and len(buf) + len(para) > size:
                n += 1
                pages[n], buf = buf.strip(), ""
                ranges[key].append(n)
            buf += para + "\n"
        if buf.strip():
            n += 1
            pages[n] = buf.strip()
            ranges[key].append(n)
    return pages, ranges
