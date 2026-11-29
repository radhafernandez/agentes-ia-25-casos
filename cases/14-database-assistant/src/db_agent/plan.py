"""Reglas de rendimiento sobre planes de PostgreSQL (EXPLAIN FORMAT JSON) y sobre el catálogo.

seq_scan_filtro  Seq Scan sobre una tabla grande con filtro en columnas sin índice que empiece por ellas.
fk_sin_indice    Clave foránea sin índice cuya primera columna sea la de la FK (joins y borrados en cascada lentos).
Las sugerencias son CREATE INDEX CONCURRENTLY: nunca se ejecutan, van a un archivo de migración que aprueba el DBA.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from .schemas import Catalog, IndexSuggestion

_COND = re.compile(r"\(?\b([a-z_][a-z0-9_]*)\b\)?(?:::[a-z ]+)?\s*(=|>=|<=|<>|>|<|~~\*?|ANY)", re.I)


def walk(node: dict) -> Iterator[dict]:
    yield node
    for child in node.get("Plans", []) or []:
        yield from walk(child)


def _covered(cols: list[str], indexes: list[list[str]]) -> bool:
    return any(ix and ix[0] == cols[0] for ix in indexes)


def _ix_sql(fq: str, cols: list[str]) -> str:
    name = f"ix_{fq.split('.')[-1]}_{'_'.join(cols)}"[:63]
    return f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} ON {fq} ({', '.join(cols)});"


def from_plan(plan: dict, catalog: Catalog, min_rows: int = 10_000) -> list[IndexSuggestion]:
    out: list[IndexSuggestion] = []
    for n in walk(plan.get("Plan", plan)):
        if n.get("Node Type") != "Seq Scan" or not n.get("Filter"):
            continue
        fq = f"{n.get('Schema', 'public')}.{n.get('Relation Name')}"
        t = catalog.tables.get(fq)
        if not t or max(t.row_estimate, int(n.get("Plan Rows", 0))) < min_rows:
            continue
        names = {c.name for c in t.columns}
        cols = []
        for col, _ in _COND.findall(n["Filter"]):
            if col in names and col not in cols:
                cols.append(col)
        if cols and not _covered(cols, t.indexes):
            out.append(IndexSuggestion(table=fq, columns=cols[:2], source="seq_scan_filtro", sql=_ix_sql(fq, cols[:2]),
                                       reason=f"Seq Scan sobre ~{t.row_estimate} filas filtrando por {', '.join(cols)} (costo {n.get('Total Cost')})"))
    return out


def from_catalog(catalog: Catalog) -> list[IndexSuggestion]:
    out = []
    for fq, t in sorted(catalog.tables.items()):
        for fk in t.foreign_keys:
            if not _covered(fk.columns, t.indexes):
                out.append(IndexSuggestion(table=fq, columns=fk.columns, source="fk_sin_indice", sql=_ix_sql(fq, fk.columns),
                                           reason=f"FK {', '.join(fk.columns)} -> {fk.ref_table} sin índice"))
    return out


def dedupe(items: list[IndexSuggestion]) -> list[IndexSuggestion]:
    seen, out = set(), []
    for s in items:
        key = (s.table, s.columns[0])
        if key not in seen:
            seen.add(key)
            out.append(s)
    return out


def plan_numbers(plan: dict) -> str:
    """Texto con las cifras del plan, para verificar las que cite la explicación del modelo."""
    vals = []
    for n in walk(plan.get("Plan", plan)):
        vals += [str(n.get(k)) for k in ("Total Cost", "Startup Cost", "Plan Rows", "Plan Width", "Actual Rows", "Actual Total Time") if k in n]
    return " ".join(vals)
