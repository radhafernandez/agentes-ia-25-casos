"""Validación del SQL propuesto por el modelo (el modelo propone, el código decide).

Reglas, en orden:
  1. Una sola sentencia, que sea una consulta (SELECT, WITH ... SELECT, UNION). Nada de INSERT, UPDATE, DELETE, DDL,
     COPY, SELECT INTO, FOR UPDATE ni comandos.
  2. Sin funciones peligrosas (lectura de archivos, pausas, conexiones externas, cambios de configuración, señales a procesos).
  3. Solo tablas del catálogo permitido (esquemas de la capa semántica, sin tablas bloqueadas ni catálogos del sistema).
  4. Sin columnas con datos personales en ninguna parte de la consulta, ni SELECT * sobre tablas que las tengan.
  5. LIMIT obligatorio: se agrega o se reduce a max_rows + 1 (la fila extra solo indica que hubo truncamiento).
La base aplica además rol de solo lectura, privilegios por columna y statement_timeout (defensa en profundidad).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp

from .schemas import Catalog

_WRITE_NODES = (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Alter, exp.Command, exp.Into, exp.Lock,
                exp.TruncateTable, exp.Copy, exp.Set, exp.Grant)
_BLOCKED_FUNCS = {
    "pg_sleep", "pg_sleep_for", "pg_sleep_until", "pg_read_file", "pg_read_binary_file", "pg_ls_dir", "pg_stat_file", "lo_import",
    "lo_export", "lo_get", "dblink", "dblink_exec", "dblink_connect", "set_config", "pg_terminate_backend", "pg_cancel_backend",
    "pg_reload_conf", "pg_rotate_logfile", "query_to_xml", "query_to_json", "pg_advisory_lock", "txid_current", "nextval", "setval",
    "currval", "pg_switch_wal", "pg_create_restore_point", "read_csv", "read_parquet", "read_json", "read_text", "read_blob", "glob",
}


@dataclass
class GuardResult:
    sql: str | None
    tables: list[str] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)
    category: str = ""  # escritura | datos_personales | tabla | sintaxis | funcion

    @property
    def ok(self) -> bool:
        return self.sql is not None and not self.issues


def _fail(msg: str, category: str) -> GuardResult:
    return GuardResult(sql=None, issues=[msg], category=category)


def validate(sql: str, catalog: Catalog, max_rows: int = 200, default_schema: str = "public", dialect: str = "postgres") -> GuardResult:
    try:
        stmts = [s for s in sqlglot.parse(sql or "", read="postgres") if s is not None]
    except sqlglot.errors.ParseError as e:
        return _fail(f"SQL inválido: {str(e).splitlines()[0][:200]}", "sintaxis")
    if len(stmts) != 1:
        return _fail("solo se permite una sentencia", "escritura" if len(stmts) > 1 else "sintaxis")
    tree = stmts[0]
    if not isinstance(tree, (exp.Select, exp.SetOperation)):
        return _fail(f"solo se permiten consultas de lectura (recibido: {type(tree).__name__.upper()})", "escritura")
    for node in tree.walk():
        if isinstance(node, _WRITE_NODES):
            return _fail(f"operación no permitida en una consulta: {type(node).__name__.upper()}", "escritura")

    for f in tree.find_all(exp.Func):
        name = (f.name if isinstance(f, exp.Anonymous) else f.sql_name()).lower()
        if name in _BLOCKED_FUNCS:
            return _fail(f"función no permitida: {name}", "funcion")

    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    aliases: dict[str, str] = {}
    used: list[str] = []
    for t in tree.find_all(exp.Table):
        if not isinstance(t.this, exp.Identifier):
            return _fail("funciones de tabla no permitidas en FROM", "funcion")
        name, schema = t.name.lower(), (t.db or "").lower()
        if not schema and name in ctes:
            continue
        fq = f"{schema or default_schema}.{name}"
        if fq not in catalog.tables:
            return _fail(f"tabla no permitida o inexistente: {fq}", "tabla")
        aliases[(t.alias or name).lower()] = fq
        aliases.setdefault(name, fq)
        if fq not in used:
            used.append(fq)

    pii = {(fq, c.name.lower()) for fq in used for c in catalog.tables[fq].columns if c.pii}
    pii_tables = {fq for fq, _ in pii}
    for col in tree.find_all(exp.Column):
        if isinstance(col.this, exp.Star):
            fq = aliases.get(col.table.lower())
            if fq in pii_tables:
                return _fail(f"SELECT {col.table}.* no permitido: {fq} tiene datos personales", "datos_personales")
            continue
        name = col.name.lower()
        if col.table:
            fq = aliases.get(col.table.lower())
            if fq and (fq, name) in pii:
                return _fail(f"columna con datos personales: {fq}.{name}", "datos_personales")
        elif any((fq, name) in pii for fq in used):
            hit = next(fq for fq in used if (fq, name) in pii)
            return _fail(f"columna con datos personales: {hit}.{name}", "datos_personales")
    for sel in tree.find_all(exp.Select):
        if any(isinstance(p, exp.Star) for p in sel.expressions):
            from_tables = {aliases.get(t.alias_or_name.lower()) for t in sel.find_all(exp.Table)}
            bad = sorted(t for t in from_tables if t in pii_tables)
            if bad:
                return _fail(f"SELECT * no permitido: {bad[0]} tiene datos personales", "datos_personales")

    limit = tree.args.get("limit")
    current = None
    if limit is not None:
        try:
            current = int(limit.expression.this) if isinstance(limit, exp.Limit) else None
        except (AttributeError, TypeError, ValueError):
            current = None
    if current is None or current > max_rows + 1:
        tree = tree.limit(max_rows + 1)
    return GuardResult(sql=tree.sql(dialect=dialect), tables=used)
