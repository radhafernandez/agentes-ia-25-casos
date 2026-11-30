"""Segmentación del contrato, tipo de contrato y reglas deterministas del playbook.

Las reglas (plazos mínimos y máximos, frases prohibidas, frases obligatorias) se evalúan con código: la detección de líneas
rojas no depende del modelo, que solo redacta las propuestas. Si regla y modelo difieren, prevalece la calificación más severa.
"""

from __future__ import annotations

import io
import re
import unicodedata
from dataclasses import dataclass, field

import yaml
from docx import Document

from .redline import paragraph_text

SEVERITY = {"aceptable": 0, "negociar": 1, "linea_roja": 2}
UNITS = {"anos": r"anos?", "meses": r"mes(?:es)?", "horas": r"horas?", "dias": r"dias?"}
_HEADING = re.compile(r"^\s*(\d+(?:\.\d+)*)\.?\s+\S.{0,90}$")


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s).strip()


@dataclass
class Segment:
    id: str
    heading: str
    number: str
    paragraphs: list[int]
    texts: list[str]
    clause_id: str | None = None

    @property
    def body(self) -> str:
        return " ".join(self.texts[1:] if self.number else self.texts)


@dataclass
class RuleResult:
    clause_id: str
    rating: str
    message: str
    evidence: str = ""
    segment_id: str | None = None


@dataclass
class Playbook:
    data: dict
    clauses: dict = field(default_factory=dict)

    @property
    def version(self) -> str:
        return str(self.data["version"])


def load_playbook(text: str | bytes) -> Playbook:
    d = yaml.safe_load(text)
    ids = [c["id"] for c in d["clauses"]]
    if len(ids) != len(set(ids)):
        raise ValueError("IDs de cláusula duplicados en el playbook")
    return Playbook(d, {c["id"]: c for c in d["clauses"]})


def segment(docx_bytes: bytes) -> list[Segment]:
    doc = Document(io.BytesIO(docx_bytes))
    segs: list[Segment] = [Segment("S0", "Encabezado", "", [], [])]
    for i, p in enumerate(doc.paragraphs):
        text = paragraph_text(p._p).strip()
        if not text:
            continue
        m = _HEADING.match(text)
        is_heading = bool(m) and (len(text) < 100) and (any(r.bold for r in p.runs if r.text.strip()) or p.style.name.lower().startswith("heading"))
        if is_heading:
            segs.append(Segment(f"S{len(segs)}", text, m.group(1), [i], [text]))
        else:
            segs[-1].paragraphs.append(i)
            segs[-1].texts.append(text)
    return [s for s in segs if s.paragraphs]


def detect_type(segs: list[Segment], playbooks: dict[str, Playbook]) -> str | None:
    full = norm(" ".join(t for s in segs for t in s.texts))
    scores = {k: sum(full.count(norm(w)) for w in pb.data.get("detect", [])) for k, pb in playbooks.items()}
    best = max(scores, key=scores.get, default=None)
    return best if best and scores[best] > 0 else None


def map_clauses(segs: list[Segment], pb: Playbook) -> None:
    for s in segs:
        if not s.number:
            continue
        h = norm(s.heading)
        for cid, c in pb.clauses.items():
            if any(norm(k) in h for k in c.get("keywords", [])):
                s.clause_id = cid
                break


def _numbers_with_unit(text: str, unit: str) -> list[float]:
    u = UNITS[norm(unit)]
    return [float(x.replace(",", ".")) for x in re.findall(rf"(\d+(?:[.,]\d+)?)\)?\s*{u}\b", norm(text))]


def evaluate(segs: list[Segment], pb: Playbook) -> list[RuleResult]:
    out: list[RuleResult] = []
    full = " ".join(t for s in segs for t in s.texts)
    by_clause = {s.clause_id: s for s in segs if s.clause_id}
    for cid, c in pb.clauses.items():
        seg = by_clause.get(cid)
        for chk in c.get("checks", []):
            scope_text = full if chk.get("scope") == "contract" else (seg.body if seg else "")
            sid = seg.id if seg else None
            t = chk["type"]
            if t == "forbidden":
                m = re.search(chk["pattern"], norm(scope_text))
                if m:
                    hit = next((s for s in segs if re.search(chk["pattern"], norm(s.body))), seg)
                    out.append(RuleResult(cid, chk["rating"], chk["message"], m.group(0), hit.id if hit else sid))
            elif not seg:
                continue
            elif t == "required_pattern":
                if not re.search(chk["pattern"], norm(scope_text)):
                    out.append(RuleResult(cid, chk["rating"], chk["message"], "", sid))
            elif t in ("number_min", "number_max"):
                if chk.get("unless") and re.search(chk["unless"], norm(scope_text)):
                    continue
                vals = _numbers_with_unit(scope_text, chk["unit"])
                if not vals:
                    if chk.get("missing_rating"):
                        out.append(RuleResult(cid, chk["missing_rating"], f"{chk['message']}: sin plazo expresado en {chk['unit']}", "", sid))
                    continue
                v = min(vals) if t == "number_min" else max(vals)
                if t == "number_min":
                    rating = "aceptable" if v >= chk["preferred_min"] else "negociar" if v >= chk["fallback_min"] else "linea_roja"
                    ref = f"preferido >= {chk['preferred_min']}, mínimo aceptable {chk['fallback_min']}"
                else:
                    hard = chk.get("hard_max")
                    if v <= chk["preferred_max"]:
                        rating = "aceptable"
                    elif v <= chk["fallback_max"] or (hard and v <= hard):
                        rating = "negociar"
                    else:
                        rating = "linea_roja"
                    ref = f"preferido <= {chk['preferred_max']}, máximo aceptable {hard or chk['fallback_max']}"
                if rating != "aceptable":
                    out.append(RuleResult(cid, rating, f"{chk['message']}: {v:g} {chk['unit']} ({ref})", f"{v:g} {chk['unit']}", sid))
    return out
