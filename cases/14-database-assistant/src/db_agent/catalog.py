"""Catálogo de la base: marca columnas con datos personales, aplica la capa semántica y elige tablas relevantes.

La capa semántica (db/semantic.yaml) la mantiene el equipo de datos: esquemas permitidos, tablas bloqueadas,
columnas con datos personales, descripciones de negocio, métricas, glosario y ejemplos.
"""

from __future__ import annotations

from agentkit.documents import Document
from agentkit.search import BM25Index

from .schemas import Catalog


def apply_policy(cat: Catalog, semantic: dict) -> Catalog:
    schemas = set(semantic.get("schemas") or [])
    blocked = set(semantic.get("blocked_tables") or [])
    pii = {c.lower() for c in semantic.get("pii_columns") or []}
    descr = semantic.get("tables") or {}
    keep = {}
    for fq, t in cat.tables.items():
        if (schemas and t.schema_name not in schemas) or fq in blocked:
            continue
        if fq in descr:
            t.comment = str(descr[fq])
        for c in t.columns:
            c.pii = c.pii or f"{fq}.{c.name}".lower() in pii
        keep[fq] = t
    cat.tables = keep
    return cat


def render(cat: Catalog, tables: list[str] | None = None) -> str:
    out = []
    for fq in tables or sorted(cat.tables):
        t = cat.tables[fq]
        cols = []
        for c in t.columns:
            if c.pii:
                continue  # el modelo no ve columnas con datos personales
            cols.append(f"  - {c.name} {c.type}" + (f"  -- {c.comment}" if c.comment else ""))
        fks = [f"  FK ({', '.join(f.columns)}) -> {f.ref_table} ({', '.join(f.ref_columns)})" for f in t.foreign_keys]
        head = f"TABLE {fq}" + (f"  -- {t.comment}" if t.comment else "") + (f"  [~{t.row_estimate} filas]" if t.row_estimate else "")
        out.append("\n".join([head, *cols, *fks]))
    return "\n\n".join(out)


def semantic_text(semantic: dict) -> str:
    parts = []
    if semantic.get("metrics"):
        parts.append("MÉTRICAS DEFINIDAS:\n" + "\n".join(f"- {k}: {v}" for k, v in semantic["metrics"].items()))
    if semantic.get("glossary"):
        parts.append("GLOSARIO:\n" + "\n".join(f"- {k}: {v}" for k, v in semantic["glossary"].items()))
    if semantic.get("examples"):
        parts.append("EJEMPLOS VALIDADOS:\n" + "\n".join(f"P: {e['question']}\nSQL: {e['sql']}" for e in semantic["examples"]))
    return "\n\n".join(parts)


def relevant_tables(cat: Catalog, question: str, k: int = 8) -> list[str]:
    """Con pocas tablas se envían todas; con muchas, BM25 sobre nombres y comentarios más las tablas relacionadas por FK."""
    if len(cat.tables) <= k:
        return sorted(cat.tables)
    docs = [Document(doc_id=fq, pages={1: f"{fq} {t.comment} " + " ".join(f"{c.name} {c.comment}" for c in t.columns)})
            for fq, t in cat.tables.items()]
    hits = [h.doc_id for h in BM25Index(docs).search(question, k=k)]
    related = {f.ref_table for fq in hits for f in cat.tables[fq].foreign_keys if f.ref_table in cat.tables}
    return sorted(set(hits) | related)
