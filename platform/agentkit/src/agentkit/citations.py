"""Citas y verificación contra la fuente.

Regla común a los 25 casos: toda afirmación o cifra relevante debe llevar una cita a un
documento y página. El verificador comprueba de forma determinista que:
  1. el documento citado existe en el corpus;
  2. el fragmento citado aparece en esa página (normalizando espacios y mayúsculas);
  3. si la afirmación incluye una cifra, esa cifra aparece en el fragmento o en la página.
Lo que no supera la verificación se marca como no verificable para revisión humana.
"""

from __future__ import annotations

import re
import unicodedata

from pydantic import BaseModel, Field


class Citation(BaseModel):
    doc_id: str = Field(description="Identificador del documento de origen")
    page: int = Field(ge=1, description="Página del documento (1 en adelante)")
    quote: str = Field(min_length=3, max_length=600, description="Fragmento literal que respalda la afirmación")


class Claim(BaseModel):
    text: str = Field(description="Afirmación tal como aparece en la salida")
    citations: list[Citation] = Field(default_factory=list)


class VerificationResult(BaseModel):
    claim: str
    verified: bool
    reason: str = ""


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = text.replace(" ", " ")
    return re.sub(r"\s+", " ", text).strip()


_NUM = re.compile(r"-?\d[\d.,]*")


def parse_number(raw: str) -> float | None:
    """Interpreta separadores de miles y decimales en formatos 12,450.5 / 12.450,5 / 4.5 / 4,5."""
    s = raw.strip().rstrip(".,")
    if not s or s in "-":
        return None
    neg = s.startswith("-")
    s = s.lstrip("-")
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        thou = "." if dec == "," else ","
        s = s.replace(thou, "").replace(dec, ".")
    elif "," in s or "." in s:
        sep = "," if "," in s else "."
        parts = s.split(sep)
        if len(parts) > 2 or all(len(p) == 3 for p in parts[1:]):
            s = s.replace(sep, "")  # separador de miles
        else:
            s = s.replace(sep, ".")  # separador decimal
    try:
        value = float(s)
    except ValueError:
        return None
    return -value if neg else value


def numbers_in(text: str) -> set[str]:
    """Extrae cifras normalizadas para comparar entre formatos (12,450 = 12.450 = 12450; 4.5 distinto de 45).

    Ignora números de un solo dígito para no exigir respaldo de conteos triviales.
    """
    out = set()
    for raw in _NUM.findall(text):
        if len(re.sub(r"\D", "", raw)) < 2:
            continue
        value = parse_number(raw)
        if value is not None:
            out.add(f"{value:.4f}".rstrip("0").rstrip("."))
    return out


Corpus = dict[str, dict[int, str]]  # doc_id -> {page: texto}


def verify_claim(claim: Claim, corpus: Corpus) -> VerificationResult:
    if not claim.citations:
        return VerificationResult(claim=claim.text, verified=False, reason="sin cita")
    for c in claim.citations:
        pages = corpus.get(c.doc_id)
        if pages is None:
            return VerificationResult(claim=claim.text, verified=False, reason=f"documento inexistente: {c.doc_id}")
        page_text = pages.get(c.page)
        if page_text is None:
            return VerificationResult(claim=claim.text, verified=False, reason=f"página inexistente: {c.doc_id} p.{c.page}")
        if normalize(c.quote) not in normalize(page_text):
            return VerificationResult(claim=claim.text, verified=False, reason=f"cita no encontrada en {c.doc_id} p.{c.page}")
    claim_numbers = numbers_in(claim.text)
    if claim_numbers:
        evidence = " ".join(corpus[c.doc_id][c.page] for c in claim.citations)
        missing = claim_numbers - numbers_in(evidence)
        if missing:
            return VerificationResult(claim=claim.text, verified=False, reason=f"cifras sin respaldo: {sorted(missing)}")
    return VerificationResult(claim=claim.text, verified=True)


def verify_all(claims: list[Claim], corpus: Corpus) -> list[VerificationResult]:
    return [verify_claim(c, corpus) for c in claims]
