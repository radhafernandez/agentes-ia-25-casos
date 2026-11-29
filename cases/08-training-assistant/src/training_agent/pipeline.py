"""Construcción del curso y tutor.

build_course: documentos -> esquema de módulos (modelo) -> por módulo: resumen con citas y preguntas (modelo)
              -> citas verificadas y preguntas validadas (código) -> curso en borrador para el dueño del contenido.
tutor:        pregunta -> búsqueda en los documentos del curso -> respuesta con citas verificadas o escalamiento.
"""

from __future__ import annotations

import json

from agentkit import prompts
from agentkit.citations import normalize, verify_all
from agentkit.documents import Document
from agentkit.guardrails import wrap_untrusted
from agentkit.providers import LLMProvider
from agentkit.search import BM25Index
from agentkit.telemetry import step

from .learning import validate_question
from .schemas import Course, CourseOutline, Module, ModuleContent, TutorAnswer


def _P(name: str, **kw) -> str:
    return prompts.load(__file__, name, **kw)


def _block(doc: Document, pages: list[int]) -> str:
    return "\n\n".join(wrap_untrusted(f"doc_id={doc.doc_id} page={n}\n{doc.pages[n]}", doc.doc_id) for n in pages if n in doc.pages)


def build_course(course_id: str, docs: list[Document], llm: LLMProvider, version: str, questions_per_module: int = 5) -> Course:
    by_id = {d.doc_id: d for d in docs}
    overview = "\n\n".join(_block(d, sorted(d.pages)[:30]) for d in docs)
    with step("outline", docs=len(docs)):
        outline = llm.generate_json(_P("outline"), overview, CourseOutline, max_tokens=4000)
    modules, rejected = [], []
    for mp in outline.modules:
        doc = by_id.get(mp.doc_id)
        if doc is None:
            rejected.append({"module": mp.id, "reason": f"documento inexistente {mp.doc_id}"})
            continue
        pages = [p for p in mp.pages if p in doc.pages] or sorted(doc.pages)
        mp.pages = pages
        user = (f"Módulo {mp.id}: {mp.title}\nObjetivos: {json.dumps(mp.objectives, ensure_ascii=False)}\n"
                f"Preguntas requeridas: {questions_per_module}\n\n{_block(doc, pages)}")
        with step("module", module=mp.id):
            content = llm.generate_json(_P("module"), user, ModuleContent, max_tokens=6000)
        corpus = {doc.doc_id: doc.pages}
        keep_summary = []
        for c, v in zip(content.summary, verify_all(content.summary, corpus), strict=True):
            if v.verified:
                keep_summary.append(c)
            else:
                rejected.append({"module": mp.id, "summary": c.text[:120], "reason": v.reason})
        content.summary = keep_summary
        keep_q, seen = [], set()
        for i, q in enumerate(content.questions, 1):
            reason = validate_question(q, doc.pages, doc.doc_id)
            if reason is None and normalize(q.stem) in seen:
                reason = "pregunta duplicada"
            if reason:
                rejected.append({"module": mp.id, "question": q.stem[:120], "reason": reason})
                continue
            seen.add(normalize(q.stem))
            q.id = f"{course_id}-{mp.id}-Q{i}"
            keep_q.append(q)
        content.questions = keep_q
        modules.append(Module(plan=mp, content=content))
    return Course(id=course_id, title=outline.title, audience=outline.audience, version=version, modules=modules, rejected=rejected)


def tutor(question: str, docs: list[Document], llm: LLMProvider, top_k: int = 5) -> TutorAnswer:
    hits = BM25Index(docs).search(question, top_k)
    by_id = {d.doc_id: d for d in docs}
    ctx = "\n\n".join(wrap_untrusted(f"doc_id={h.doc_id} page={h.page}\n{by_id[h.doc_id].pages[h.page]}", h.doc_id) for h in hits)
    with step("tutor"):
        ans = llm.generate_json(_P("tutor"), f"Pregunta del colaborador: {question}\n\nFragmentos:\n{ctx}", TutorAnswer, max_tokens=1500)
    valid = [c for c in ans.citations if c.doc_id in by_id and c.page in by_id[c.doc_id].pages
             and normalize(c.quote) in normalize(by_id[c.doc_id].pages[c.page])]
    if not valid and not ans.escalate:
        return TutorAnswer(answer="No encontré esta respuesta en los procedimientos vigentes. La paso a tu supervisor.", citations=[], escalate=True)
    ans.citations = valid
    return ans
