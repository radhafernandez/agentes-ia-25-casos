"""Definición del caso 14 para los runtimes.

Almacenamiento:
  db/semantic.yaml                 capa semántica: esquemas, tablas bloqueadas, columnas con datos personales, métricas, glosario
  db/catalog.json                  catálogo introspectado (se regenera con la acción refresh_catalog)
  db/audit/<fecha>/<ts>.json       bitácora de cada pregunta: usuario, SQL, filas, estado
  db/outputs/<ts>/                 consulta.xlsx | rendimiento.xlsx, migracion.sql, aprobacion.json
"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import yaml

from agentkit import prompts
from agentkit.hitl import ApprovalRequest
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import catalog as cat_mod
from . import pipeline
from .executors import Executor, get_executor
from .render import migration_sql, performance_xlsx, result_xlsx
from .schemas import Catalog

AGENT_NAME = "db-agent"
DESCRIPTION = "Responde preguntas de negocio sobre PostgreSQL con SQL validado de solo lectura y revisa el rendimiento de la base."
APPROVAL_REQUIRED: set[str] = set()
INSTRUCTIONS = prompts.load(__file__, "chat")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_state: dict = {}


def _executor(ex: Executor | None) -> Executor:
    if ex is not None:
        return ex
    if "ex" not in _state:
        _state["ex"] = get_executor()
    return _state["ex"]


def _semantic(store: BlobStore) -> dict:
    try:
        return yaml.safe_load(store.get("db/semantic.yaml")) or {}
    except Exception:
        return {"schemas": ["public"], "max_rows": 200}


def _catalog(store: BlobStore, ex: Executor, semantic: dict, refresh: bool = False) -> Catalog:
    if refresh or not store.list("db/catalog.json"):
        cat = ex.introspect(semantic.get("schemas") or ["public"])
        store.put("db/catalog.json", cat.model_dump_json(indent=2).encode(), "application/json")
    else:
        cat = Catalog.model_validate_json(store.get("db/catalog.json"))
    return cat_mod.apply_policy(cat, semantic)


def _ts() -> str:
    return f"{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}"


def run_refresh_catalog(payload: dict, store: BlobStore | None = None, llm=None, ex: Executor | None = None) -> dict:
    """Actualiza el catálogo de tablas y columnas de la base y marca las columnas con datos personales."""
    store, ex = store or get_store(), _executor(ex)
    sem = _semantic(store)
    cat = _catalog(store, ex, sem, refresh=True)
    pii = [f"{fq}.{c.name}" for fq, t in cat.tables.items() for c in t.columns if c.pii]
    return {"tables": len(cat.tables), "columns": sum(len(t.columns) for t in cat.tables.values()), "pii_columns": pii}


def run_ask(payload: dict, store: BlobStore | None = None, llm=None, ex: Executor | None = None) -> dict:
    """Responde una pregunta en lenguaje natural con SQL de solo lectura validado por código y entrega el resultado en Excel."""
    store, ex = store or get_store(), _executor(ex)
    question = str(payload.get("question", "")).strip()
    if not question or len(question) > 2000:
        raise ValueError("pregunta vacía o demasiado larga")
    sem = _semantic(store)
    res = pipeline.ask(question, _catalog(store, ex, sem), sem, ex, llm or get_provider())
    ts = _ts()
    if res["status"] == "ok":
        res["output"] = store.put(f"db/outputs/{ts}/consulta.xlsx", result_xlsx(res), XLSX)
    audit = {k: res.get(k) for k in ("question", "status", "sql", "proposed_sql", "tables", "row_count", "truncated", "issues")}
    audit.update(user=payload.get("user", "desconocido"), ts=ts)
    store.put(f"db/audit/{ts[:8]}/{ts}.json", json.dumps(audit, ensure_ascii=False, indent=2).encode(), "application/json")
    _state["last"] = res
    res = dict(res)
    res["rows"] = res["rows"][:50]  # la respuesta del agente lleva una muestra; el Excel lleva todo
    return res


def run_performance_review(payload: dict, store: BlobStore | None = None, llm=None, ex: Executor | None = None) -> dict:
    store, ex = store or get_store(), _executor(ex)
    sem = _semantic(store)
    cat = _catalog(store, ex, sem, refresh=bool(payload.get("refresh", True)))
    statements, suggestions = pipeline.performance_review(cat, sem, ex, int(payload.get("top", 10)))
    ts = _ts()
    base = f"db/outputs/{ts}"
    xlsx = store.put(f"{base}/rendimiento.xlsx", performance_xlsx(statements, suggestions), XLSX)
    store.put(f"{base}/migracion.sql", migration_sql(suggestions, ts).encode(), "text/plain")
    approval = ApprovalRequest(case="14-database-assistant", artifact_uri=f"{base}/migracion.sql", approver_role="dba",
                               summary=f"{len(suggestions)} índices sugeridos sobre {len(statements)} consultas analizadas",
                               risk_flags=[s.reason for s in suggestions])
    store.put(f"{base}/aprobacion.json", approval.model_dump_json(indent=2).encode(), "application/json")
    return {"status": "pending_approval", "report": xlsx, "migration": f"{base}/migracion.sql", "statements": len(statements),
            "suggestions": [s.model_dump() for s in suggestions]}


# ------------------------------------------------------------------ herramientas
def ask_database(question: str) -> str:
    """Responde una pregunta de negocio consultando la base en solo lectura. Devuelve SQL, muestra de filas y respuesta.

    Args:
        question: pregunta en lenguaje natural, con periodo y filtros si se conocen.
    """
    return json.dumps(run_ask({"question": question, "user": _state.get("user", "chat")}), ensure_ascii=False, default=str)


def describe_table(table: str) -> str:
    """Columnas (sin datos personales), claves y descripción de una tabla permitida.

    Args:
        table: nombre esquema.tabla, por ejemplo ventas.facturas.
    """
    store = get_store()
    cat = _catalog(store, _executor(None), _semantic(store))
    if table not in cat.tables:
        return f"Tabla no disponible. Tablas permitidas: {', '.join(sorted(cat.tables))}"
    return cat_mod.render(cat, [table])


def explain_query(sql: str) -> str:
    """Explica el plan de ejecución de una consulta SELECT y sugiere índices (no ejecuta la consulta ni crea índices).

    Args:
        sql: consulta SELECT de PostgreSQL.
    """
    store, ex = get_store(), _executor(None)
    sem = _semantic(store)
    return json.dumps(pipeline.explain_query(sql, _catalog(store, ex, sem), sem, ex, get_provider()), ensure_ascii=False, default=str)


def review_performance() -> str:
    """Analiza las consultas más costosas (pg_stat_statements) y las FK sin índice; genera migración para aprobación del DBA."""
    return json.dumps(run_performance_review({}), ensure_ascii=False, default=str)


TOOLS = [ask_database, describe_table, explain_query, review_performance]
ADK_TOOLS = TOOLS
ACTIONS = {"ask": run_ask, "refresh_catalog": run_refresh_catalog, "performance_review": run_performance_review}


def prepare_session(payload: dict) -> None:
    _state["user"] = str(payload.get("user") or payload.get("user_id") or "chat")
