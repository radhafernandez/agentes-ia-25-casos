"""Pipeline del caso 12.

pliego -> requisitos (cuestionario Excel: código; documento: modelo con cita verificada) -> metadatos con cita
-> por lote de requisitos: búsqueda en la biblioteca aprobada (código) -> respuesta propuesta (modelo)
-> verificación: fuentes existentes y vigentes, cifras de la respuesta presentes en las fuentes, sin fuente = requiere SME
-> asignación de especialistas y decisión de participar por reglas (código).
"""

from __future__ import annotations

import io
import json
import re
from datetime import date

from agentkit import prompts
from agentkit.citations import Citation, normalize, numbers_in
from agentkit.documents import Document
from agentkit.guardrails import injection_signals, wrap_untrusted
from agentkit.providers import LLMProvider
from agentkit.search import BM25Index
from agentkit.telemetry import step

from .schemas import BidDecision, DraftBatch, LibraryAnswer, Requirement, RequirementList, ReviewedAnswer, RfpMeta

BATCH = 8


def _P(name: str, **kw) -> str:
    return prompts.load(__file__, name, **kw)


def _block(doc: Document, pages=None) -> str:
    return "\n\n".join(wrap_untrusted(f"doc_id={doc.doc_id} page={n}\n{doc.pages[n]}", doc.doc_id) for n in (pages or sorted(doc.pages)))


def _cite_ok(c: Citation | None, docs: dict[str, Document]) -> bool:
    return bool(c and c.doc_id in docs and c.page in docs[c.doc_id].pages and normalize(c.quote) in normalize(docs[c.doc_id].pages[c.page]))


# ------------------------------------------------------------------ lectura del pliego
def docx_document(data: bytes, doc_id: str, size: int = 3000) -> Document:
    from docx import Document as Docx

    d = Docx(io.BytesIO(data))
    lines = [p.text for p in d.paragraphs if p.text.strip()]
    for t in d.tables:
        for row in t.rows:
            lines.append(" | ".join(c.text.strip() for c in row.cells))
    pages, buf, n = {}, "", 0
    for line in lines:
        if buf and len(buf) + len(line) > size:
            n += 1
            pages[n], buf = buf, ""
        buf += line + "\n"
    pages[n + 1] = buf
    return Document(doc_id, pages, {})


def questionnaire_requirements(data: bytes, doc_id: str) -> list[Requirement]:
    """Cuestionario en Excel: primera hoja con encabezados; columnas de pregunta y, si existen, categoría y obligatoriedad."""
    from openpyxl import load_workbook

    ws = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
    rows = list(ws.iter_rows(values_only=True))
    head = [str(h or "").strip().lower() for h in rows[0]]

    def col(*names):
        return next((i for i, h in enumerate(head) if any(n in h for n in names)), None)

    q, cat, mand, qid = col("pregunta", "requisito", "question", "requirement"), col("categor"), col("obligator", "mandatory"), col("id", "n°", "no.")
    if q is None:
        raise ValueError("El cuestionario no tiene una columna de pregunta o requisito")
    out = []
    valid = {"tecnico", "seguridad", "servicio", "comercial", "legal", "experiencia"}
    for i, r in enumerate(rows[1:], start=2):
        if not r[q]:
            continue
        c = str(r[cat]).strip().lower() if cat is not None and r[cat] else "otro"
        out.append(Requirement(id=str(r[qid]) if qid is not None and r[qid] else f"R-{i - 1:03d}", text=str(r[q]).strip(),
                               category=c if c in valid else "otro", mandatory=str(r[mand]).strip().lower() in ("si", "sí", "yes", "x", "true", "1") if mand is not None else False,
                               citation=Citation(doc_id=doc_id, page=1, quote=str(r[q]).strip()[:200])))
    return out


def extract_requirements(doc: Document, llm: LLMProvider) -> tuple[list[Requirement], list[dict]]:
    pages = sorted(doc.pages)
    reqs, bad = [], []
    for i in range(0, len(pages), 6):
        with step("requirements", pages=len(pages[i:i + 6])):
            out = llm.generate_json(_P("requirements"), _block(doc, pages[i:i + 6]), RequirementList, max_tokens=8000)
        for r in out.requirements:
            if _cite_ok(r.citation, {doc.doc_id: doc}):
                reqs.append(r)
            else:
                bad.append({"requirement": r.text[:120], "reason": "cita no encontrada"})
    seen, unique = set(), []
    for r in reqs:
        k = normalize(r.text)
        if k not in seen:
            seen.add(k)
            unique.append(r)
    for n, r in enumerate(unique, 1):
        r.id = f"R-{n:03d}"
    return unique, bad


def extract_meta(doc: Document, llm: LLMProvider) -> RfpMeta:
    with step("meta"):
        meta = llm.generate_json(_P("meta"), _block(doc, sorted(doc.pages)[:8]), RfpMeta, max_tokens=1500)
    for name in ("issuer", "title", "due_date", "questions_deadline", "submission_format"):
        f = getattr(meta, name)
        if f.value and not _cite_ok(f.citation, {doc.doc_id: doc}):
            setattr(meta, name, type(f)())
    return meta


# ------------------------------------------------------------------ biblioteca y respuestas
def active_library(items: list[LibraryAnswer], today: date) -> list[LibraryAnswer]:
    return [a for a in items if not a.expires or date.fromisoformat(a.expires) >= today]


def draft_answers(reqs: list[Requirement], library: list[LibraryAnswer], docs: list[Document], llm: LLMProvider) -> list[dict]:
    lib_docs = [Document(f"LIB:{a.id}", {1: f"{a.question}\n{a.answer}"}, {}) for a in library]
    index = BM25Index(lib_docs + docs) if (lib_docs or docs) else None
    by_doc = {d.doc_id: d for d in docs}
    results = []
    for i in range(0, len(reqs), BATCH):
        batch = reqs[i:i + BATCH]
        ctx, ids = [], set()
        for r in batch:
            for h in index.search(r.text, 4) if index else []:
                if (h.doc_id, h.page) not in ids:
                    ids.add((h.doc_id, h.page))
                    text = next(x for x in lib_docs if x.doc_id == h.doc_id).pages[1] if h.doc_id.startswith("LIB:") else by_doc[h.doc_id].pages[h.page]
                    ctx.append(wrap_untrusted(f"fuente={h.doc_id} page={h.page}\n{text}", "biblioteca"))
        reqs_json = json.dumps([{"requirement_id": r.id, "texto": r.text, "categoria": r.category, "obligatorio": r.mandatory} for r in batch], ensure_ascii=False)
        with step("draft", requirements=len(batch)):
            out = llm.generate_json(_P("draft"), f"Requisitos:\n{wrap_untrusted(reqs_json, 'pliego')}\n\nBiblioteca aprobada y fichas:\n" + "\n\n".join(ctx), DraftBatch, max_tokens=8000)
        results += [a.model_dump() for a in out.answers]
    return results


def review(reqs: list[Requirement], drafts: list[dict], library: list[LibraryAnswer], docs: list[Document], owners: dict[str, str]) -> list[ReviewedAnswer]:
    lib = {a.id: a for a in library}
    by_doc = {d.doc_id: d for d in docs}
    by_req = {d["requirement_id"]: d for d in drafts}
    out = []
    for r in reqs:
        d = by_req.get(r.id) or {"requirement_id": r.id, "answer": "", "compliance": "requiere_sme", "gaps": ["Sin respuesta propuesta"]}
        ra = ReviewedAnswer(**d, category=r.category, mandatory=r.mandatory, requirement=r.text, sme=owners.get(r.category) or owners.get("default"))
        ra.library_ids = [x.removeprefix("LIB:") for x in ra.library_ids]
        unknown = [x for x in ra.library_ids if x not in lib]
        if unknown:
            ra.issues.append(f"fuentes inexistentes o vencidas: {unknown}")
            ra.library_ids = [x for x in ra.library_ids if x in lib]
        good_cites = [c for c in ra.doc_citations if _cite_ok(c, by_doc)]
        if len(good_cites) != len(ra.doc_citations):
            ra.issues.append("citas a fichas no encontradas")
        ra.doc_citations = good_cites
        source_text = " ".join(lib[x].answer for x in ra.library_ids) + " " + " ".join(by_doc[c.doc_id].pages[c.page] for c in good_cites)
        extra = numbers_in(ra.answer) - numbers_in(source_text) - numbers_in(r.text)
        if extra:
            ra.issues.append(f"cifras sin respaldo en la biblioteca: {sorted(extra)}")
        if not ra.library_ids and not ra.doc_citations and ra.compliance != "requiere_sme":
            ra.issues.append("respuesta sin fuente aprobada")
        if ra.issues and ra.compliance != "no_cumple":
            ra.compliance = "requiere_sme"
        out.append(ra)
    return out


def bid_decision(answers: list[ReviewedAnswer], meta: RfpMeta, cfg: dict, strategic_fit: float, today: date) -> BidDecision:
    """Puntaje 0-100 con pesos configurables; los obligatorios que no se cumplen excluyen."""
    mand = [a for a in answers if a.mandatory]
    mand_fail = [a for a in mand if a.compliance == "no_cumple"]
    covered = sum(1 for a in answers if a.compliance in ("cumple", "parcial")) / len(answers) if answers else 0
    mand_ok = sum(1 for a in mand if a.compliance == "cumple") / len(mand) if mand else 1
    days = (date.fromisoformat(meta.due_date.value) - today).days if meta.due_date.value and re.match(r"\d{4}-\d{2}-\d{2}$", meta.due_date.value) else None
    time_score = 0.5 if days is None else 0 if days < 5 else 0.5 if days < 15 else 1.0
    factors = {"cobertura": round(covered, 3), "obligatorios_cumplidos": round(mand_ok, 3), "tiempo": time_score, "ajuste_estrategico": strategic_fit}
    weights = cfg.get("pesos", {"cobertura": 0.35, "obligatorios_cumplidos": 0.35, "tiempo": 0.1, "ajuste_estrategico": 0.2})
    score = round(100 * sum(weights.get(k, 0) * v for k, v in factors.items()) / max(sum(weights.values()), 1e-9), 1)
    reasons = []
    if mand_fail:
        reasons.append(f"{len(mand_fail)} requisitos obligatorios no se cumplen: {', '.join(a.requirement_id for a in mand_fail)}")
    if days is not None:
        reasons.append(f"{days} días hasta la fecha límite")
    sme = sum(1 for a in answers if a.compliance == "requiere_sme")
    if sme:
        reasons.append(f"{sme} respuestas requieren especialista")
    rec = ("no_participar" if mand_fail or score < cfg.get("umbral_no", 45)
           else "participar" if score >= cfg.get("umbral_si", 70) and sme == 0 else "participar_con_condiciones")
    return BidDecision(score=score, recommendation=rec, factors=factors, reasons=reasons)


def injection_check(docs: list[Document]) -> list[dict]:
    return [{"doc_id": d.doc_id, "signals": s} for d in docs if (s := injection_signals(d.text))]
