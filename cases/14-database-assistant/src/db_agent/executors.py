"""Ejecución de consultas en solo lectura.

AGENT_DB:
  duckdb    base local en memoria con los datos de ejemplo (pruebas, demo sin servidor)
  password  PostgreSQL con usuario y contraseña (DB_PASSWORD), por ejemplo el contenedor local de docker compose
  aws       Aurora PostgreSQL con autenticación IAM (token de 15 min generado por el rol del runtime, sin secretos)
  gcp       Cloud SQL para PostgreSQL con Cloud SQL Python Connector y autenticación IAM de la cuenta de servicio
  azure     Azure Database for PostgreSQL Flexible Server con token de Microsoft Entra de la identidad administrada

Cada consulta corre en una transacción READ ONLY con statement_timeout y se revierte al final.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from .schemas import Catalog, Column, ForeignKey, Table


class Executor(Protocol):
    dialect: str

    def query(self, sql: str, max_rows: int) -> tuple[list[str], list[tuple]]: ...

    def explain(self, sql: str, generic: bool = False) -> dict | None: ...

    def introspect(self, schemas: list[str]) -> Catalog: ...

    def top_statements(self, n: int) -> list[dict]: ...


def total_cost(plan: dict | None) -> float | None:
    try:
        return float(plan["Plan"]["Total Cost"]) if plan else None
    except (KeyError, TypeError, ValueError):
        return None


# ------------------------------------------------------------------ DuckDB (local)
class DuckDBExecutor:
    dialect = "duckdb"

    def __init__(self, sql_files: list[Path] | None = None, database: str = "distribuidora"):
        import duckdb

        self.database = database
        self.con = duckdb.connect(":memory:")
        for f in sql_files or []:
            self.con.execute(Path(f).read_text(encoding="utf-8"))
        self.con.execute("SET enable_external_access = false")

    def query(self, sql: str, max_rows: int) -> tuple[list[str], list[tuple]]:
        cur = self.con.cursor()
        cur.execute(sql)
        return [d[0] for d in cur.description], cur.fetchmany(max_rows + 1)

    def explain(self, sql: str, generic: bool = False) -> dict | None:
        return None  # DuckDB no entrega costos comparables a los de PostgreSQL

    def top_statements(self, n: int) -> list[dict]:
        return []

    def introspect(self, schemas: list[str]) -> Catalog:
        c = self.con
        in_s = ",".join(f"'{s}'" for s in schemas) or "'main'"
        tables: dict[str, Table] = {}
        for sch, name, comment, rows in c.execute(
            f"SELECT schema_name, table_name, comment, estimated_size FROM duckdb_tables() WHERE schema_name IN ({in_s})"
        ).fetchall():
            tables[f"{sch}.{name}"] = Table(schema_name=sch, name=name, comment=comment or "", columns=[], row_estimate=int(rows or 0))
        for sch, tname, col, typ, comment in c.execute(
            f"SELECT schema_name, table_name, column_name, data_type, comment FROM duckdb_columns() WHERE schema_name IN ({in_s}) "
            "ORDER BY schema_name, table_name, column_index"
        ).fetchall():
            if f"{sch}.{tname}" in tables:
                tables[f"{sch}.{tname}"].columns.append(Column(name=col, type=typ.lower(), comment=comment or ""))
        for sch, tname, ctype, cols, ref_t, ref_cols in c.execute(
            "SELECT schema_name, table_name, constraint_type, constraint_column_names, referenced_table, referenced_column_names "
            f"FROM duckdb_constraints() WHERE schema_name IN ({in_s}) AND constraint_type IN ('PRIMARY KEY', 'FOREIGN KEY')"
        ).fetchall():
            t = tables.get(f"{sch}.{tname}")
            if not t:
                continue
            if ctype == "PRIMARY KEY":
                t.primary_key = list(cols)
                t.indexes.append(list(cols))
            else:
                t.foreign_keys.append(ForeignKey(columns=list(cols), ref_table=f"{sch}.{ref_t}", ref_columns=list(ref_cols)))
        for sch, tname, expr in c.execute(f"SELECT schema_name, table_name, expressions FROM duckdb_indexes() WHERE schema_name IN ({in_s})").fetchall():
            if f"{sch}.{tname}" in tables:
                cols = [x.strip().strip('"') for x in str(expr).strip("[]").replace("'", "").split(",")]
                tables[f"{sch}.{tname}"].indexes.append(cols)
        return Catalog(database=self.database, tables=tables)


# ------------------------------------------------------------------ PostgreSQL
_INTROSPECT_COLUMNS = """
SELECT n.nspname, c.relname, obj_description(c.oid, 'pg_class'), GREATEST(c.reltuples, 0)::bigint,
       a.attname, format_type(a.atttypid, a.atttypmod), col_description(c.oid, a.attnum)
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
WHERE c.relkind IN ('r', 'v', 'm', 'p') AND n.nspname = ANY(%s)
ORDER BY n.nspname, c.relname, a.attnum
"""
_INTROSPECT_CONSTRAINTS = """
SELECT n.nspname, c.relname, k.contype,
       ARRAY(SELECT attname FROM unnest(k.conkey) WITH ORDINALITY u(n, o) JOIN pg_attribute ON attrelid = k.conrelid AND attnum = u.n ORDER BY o),
       rn.nspname || '.' || r.relname,
       ARRAY(SELECT attname FROM unnest(k.confkey) WITH ORDINALITY u(n, o) JOIN pg_attribute ON attrelid = k.confrelid AND attnum = u.n ORDER BY o)
FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid JOIN pg_namespace n ON n.oid = c.relnamespace
LEFT JOIN pg_class r ON r.oid = k.confrelid LEFT JOIN pg_namespace rn ON rn.oid = r.relnamespace
WHERE k.contype IN ('p', 'f') AND n.nspname = ANY(%s)
"""
_INTROSPECT_INDEXES = """
SELECT n.nspname, c.relname,
       ARRAY(SELECT attname FROM unnest(i.indkey) WITH ORDINALITY u(n, o) JOIN pg_attribute ON attrelid = i.indrelid AND attnum = u.n ORDER BY o)
FROM pg_index i JOIN pg_class c ON c.oid = i.indrelid JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = ANY(%s)
"""
_TOP_STATEMENTS = """
SELECT queryid::text, query, calls, round(mean_exec_time::numeric, 2), round(total_exec_time::numeric, 2), rows
FROM pg_stat_statements
WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
  AND userid <> (SELECT oid FROM pg_roles WHERE rolname = current_user)  -- excluye las consultas del propio agente
  AND query ~* '^\\s*(select|with)\\s' AND query !~* '(pg_catalog|pg_stat|information_schema)'
ORDER BY total_exec_time DESC
LIMIT %s
"""


class PostgresExecutor:
    dialect = "postgres"

    def __init__(self, connect: Callable[[], Any], database: str, statement_timeout_ms: int = 15000):
        self.connect, self.database, self.timeout = connect, database, int(statement_timeout_ms)

    def _run(self, sql: str, params: tuple | None = None, max_rows: int | None = None):
        conn = self.connect()
        try:
            cur = conn.cursor()
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute(f"SET LOCAL statement_timeout = {self.timeout}")
            cur.execute(sql, params) if params else cur.execute(sql)
            cols = [d[0] for d in cur.description]
            rows = cur.fetchmany(max_rows + 1) if max_rows else cur.fetchall()
            return cols, [tuple(r) for r in rows]
        finally:
            conn.rollback()
            conn.close()

    def query(self, sql: str, max_rows: int) -> tuple[list[str], list[tuple]]:
        return self._run(sql, max_rows=max_rows)

    def explain(self, sql: str, generic: bool = False) -> dict | None:
        opts = "FORMAT JSON, GENERIC_PLAN" if generic else "FORMAT JSON"
        _, rows = self._run(f"EXPLAIN ({opts}) {sql}")
        plan = rows[0][0]
        if isinstance(plan, str):
            import json

            plan = json.loads(plan)
        return plan[0] if isinstance(plan, list) else plan

    def top_statements(self, n: int) -> list[dict]:
        try:
            _, rows = self._run(_TOP_STATEMENTS, (n,))
        except Exception:
            return []  # extensión pg_stat_statements no instalada o sin pg_read_all_stats
        keys = ["queryid", "query", "calls", "mean_ms", "total_ms", "rows"]
        return [dict(zip(keys, r, strict=True)) for r in rows]

    def introspect(self, schemas: list[str]) -> Catalog:
        tables: dict[str, Table] = {}
        _, rows = self._run(_INTROSPECT_COLUMNS, (schemas,))
        for sch, name, tcomment, est, col, typ, ccomment in rows:
            t = tables.setdefault(f"{sch}.{name}", Table(schema_name=sch, name=name, comment=tcomment or "", columns=[], row_estimate=int(est)))
            t.columns.append(Column(name=col, type=typ, comment=ccomment or ""))
        _, rows = self._run(_INTROSPECT_CONSTRAINTS, (schemas,))
        for sch, name, ctype, cols, ref, ref_cols in rows:
            t = tables.get(f"{sch}.{name}")
            if t and ctype == "p":
                t.primary_key = list(cols)
            elif t:
                t.foreign_keys.append(ForeignKey(columns=list(cols), ref_table=ref, ref_columns=list(ref_cols)))
        _, rows = self._run(_INTROSPECT_INDEXES, (schemas,))
        for sch, name, cols in rows:
            if f"{sch}.{name}" in tables:
                tables[f"{sch}.{name}"].indexes.append(list(cols))
        return Catalog(database=self.database, tables=tables)


# ------------------------------------------------------------------ conexiones por nube
def _env(name: str, default: str | None = None) -> str:
    v = os.environ.get(name, default)
    if v is None:
        raise RuntimeError(f"Falta la variable de entorno {name}")
    return v


def _psycopg(password: Callable[[], str]):
    import psycopg

    host, port, db, user = _env("DB_HOST"), int(_env("DB_PORT", "5432")), _env("DB_NAME"), _env("DB_USER")
    sslmode = os.environ.get("DB_SSLMODE", "require")
    return lambda: psycopg.connect(host=host, port=port, dbname=db, user=user, password=password(), sslmode=sslmode, connect_timeout=10)


def _aws_token() -> Callable[[], str]:
    import boto3

    rds = boto3.client("rds")
    return lambda: rds.generate_db_auth_token(DBHostname=_env("DB_HOST"), Port=int(_env("DB_PORT", "5432")), DBUsername=_env("DB_USER"))


def _azure_token() -> Callable[[], str]:
    from azure.identity import DefaultAzureCredential

    cred = DefaultAzureCredential()
    return lambda: cred.get_token("https://ossrdbms-aad.database.windows.net/.default").token


def _gcp_connect():
    from google.cloud.sql.connector import Connector, IPTypes

    connector = Connector(refresh_strategy="lazy")
    ip = IPTypes.PRIVATE if os.environ.get("DB_IP_TYPE", "public").lower() == "private" else IPTypes.PUBLIC
    return lambda: connector.connect(_env("DB_INSTANCE"), "pg8000", user=_env("DB_USER"), db=_env("DB_NAME"), enable_iam_auth=True, ip_type=ip)


def get_executor() -> Executor:
    mode = os.environ.get("AGENT_DB", "duckdb").lower()
    timeout = int(os.environ.get("DB_STATEMENT_TIMEOUT_MS", "15000"))
    db = os.environ.get("DB_NAME", "distribuidora")
    if mode == "duckdb":
        if os.environ.get("AGENT_CLOUD", "local") != "local":
            raise RuntimeError("AGENT_DB es obligatorio en la nube (aws, gcp, azure o password): la base de ejemplo solo se usa en local")
        root = Path(os.environ.get("DB_SAMPLE_DIR", Path(__file__).resolve().parents[2] / "sample_data" / "db"))
        return DuckDBExecutor([root / "schema.sql", root / "seed.sql"], db)
    if mode == "password":
        return PostgresExecutor(_psycopg(lambda: _env("DB_PASSWORD")), db, timeout)
    if mode == "aws":
        return PostgresExecutor(_psycopg(_aws_token()), db, timeout)
    if mode == "azure":
        return PostgresExecutor(_psycopg(_azure_token()), db, timeout)
    if mode == "gcp":
        return PostgresExecutor(_gcp_connect(), db, timeout)
    raise ValueError(f"AGENT_DB no reconocido: {mode}")
