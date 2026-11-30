"""Preguntas del equipo del sitio con cita exacta; si el protocolo no responde, se indica escalar al monitor o al IP."""

from __future__ import annotations

from agentkit import prompts
from agentkit.documents import Document
from agentkit.guardrails import wrap_untrusted
from agentkit.providers import LLMProvider
from agentkit.search import BM25Index

from .extract import cited
from .schemas import Answer

ESCALATE = "El protocolo no responde esta pregunta de forma explícita. Escale la consulta al monitor del estudio o al investigador principal."


def ask(question: str, docs: list[Document], version: str, llm: LLMProvider, k: int = 4) -> dict:
    hits = BM25Index(docs).search(question, k=k)
    context = "\n\n".join(wrap_untrusted(f"doc_id={h.doc_id} page={h.page}\n{h.text}", h.doc_id) for h in hits)
    a = llm.generate_json(prompts.load(__file__, "qa"), f"VERSIÓN DEL PROTOCOLO: {version}\n\nPREGUNTA: {question}\n\nEXTRACTOS:\n{context}", Answer,
                          max_tokens=1200)
    by = {d.doc_id: d for d in docs}
    good = [c for c in a.citations if cited(c, by)]
    if not a.answerable or not good:
        return {"answerable": False, "answer": ESCALATE, "citations": [], "version": version,
                "issues": [] if not a.answerable else ["la respuesta del modelo no tenía citas verificables"]}
    return {"answerable": True, "answer": a.answer, "citations": [c.model_dump() for c in good], "version": version,
            "issues": [f"{len(a.citations) - len(good)} citas no verificadas descartadas"] if len(good) < len(a.citations) else []}
