"""Investigación sobre fuentes internas: pasajes numerados [S#] con documento de origen.

Las fuentes viven en writing/knowledge/ (Markdown, texto o PDF); las de terceros (estudios, informes, prensa), en
writing/knowledge/terceros/: de ellas se puede citar el dato, pero no copiar el texto. Cada párrafo es un pasaje. Se recuperan los más
relevantes para el brief (BM25) y todos los de las fuentes obligatorias. En producción, el índice puede ser
Bedrock Knowledge Bases, Vertex AI Search o Foundry IQ; el contrato (pasajes con id y documento) no cambia.
"""

from __future__ import annotations

from agentkit.documents import Document, load_any
from agentkit.search import BM25Index

MAX_PASSAGES = 14


def _paragraphs(key: str, data: bytes) -> Document:
    doc = load_any(key, data)
    third = "/terceros/" in key
    paras, n = {}, 0
    for page in doc.pages.values():
        for block in page.split("\n\n"):
            block = block.strip()
            if block and not block.startswith("#"):
                n += 1
                paras[n] = block
    return Document(doc.doc_id, paras, {"third_party": third})


def load(store, prefix: str) -> list[Document]:
    return [_paragraphs(k, store.get(k)) for k in sorted(store.list(prefix)) if k.rsplit(".", 1)[-1].lower() in ("md", "txt", "pdf")]


def passages(store, brief: dict) -> dict[str, dict]:
    docs = load(store, "writing/knowledge/")
    known = {d.doc_id for d in docs}
    missing = [s for s in brief.get("required_sources", []) if s not in known]
    if missing:
        raise ValueError(f"fuentes obligatorias inexistentes en writing/knowledge/: {', '.join(missing)}")
    third = {d.doc_id for d in docs if d.metadata.get("third_party")}
    picked: list[tuple[str, int, str]] = []
    for d in docs:
        if d.doc_id in brief.get("required_sources", []):
            picked += [(d.doc_id, n, t) for n, t in d.pages.items()]
    query = " ".join([brief["topic"], brief.get("goal", ""), brief.get("audience", "")])
    for h in BM25Index(docs).search(query, k=MAX_PASSAGES):
        if (h.doc_id, h.page, h.text) not in picked:
            picked.append((h.doc_id, h.page, h.text))
    return {f"S{i}": {"doc_id": d, "para": n, "text": t, "third_party": d in third} for i, (d, n, t) in enumerate(picked[:MAX_PASSAGES], 1)}


def voice_examples(store, brief: dict, k: int = 3) -> list[str]:
    docs = [load_any(key, store.get(key)) for key in sorted(store.list("writing/brand/voice/"))]
    if not docs:
        return []
    hits = BM25Index(docs).search(brief["topic"] + " " + brief.get("format", ""), k=len(docs))
    order = list(dict.fromkeys(h.doc_id for h in hits)) + [d.doc_id for d in docs]
    by_id = {d.doc_id: "\n\n".join(d.pages.values()) for d in docs}
    return [by_id[i] for i in list(dict.fromkeys(order))[:k]]
