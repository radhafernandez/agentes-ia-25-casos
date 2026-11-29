"""Pregunta en lenguaje natural -> SQL validado -> resultado -> respuesta con cifras verificadas.

1. Contexto: tablas relevantes del catálogo (sin columnas con datos personales) + capa semántica.
2. El modelo propone SQL o pide una aclaración.
3. guard.validate decide. Escrituras, datos personales y funciones peligrosas se rechazan sin reintento; tablas o sintaxis
   inválidas y errores de ejecución permiten un único reintento con el error como contexto.
4. EXPLAIN: si el costo estimado supera max_cost, no se ejecuta.
5. Ejecución en transacción de solo lectura con timeout y límite de filas.
6. El modelo redacta la respuesta; toda cifra debe aparecer en el resultado o en la pregunta. Si no, se usa un resumen
   determinista. Las filas se pasan como dato no confiable y se alerta si contienen instrucciones.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal

from agentkit import prompts
from agentkit.citations import numbers_in
from agentkit.guardrails import injection_signals, wrap_untrusted
from agentkit.providers import LLMProvider
from agentkit.telemetry import step

from . import catalog as cat_mod
from . import guard
from . import plan as plan_mod
from .executors import Executor, total_cost
from .schemas import Answer, Catalog, IndexSuggestion, PlanExplanation, SqlProposal

NO_RETRY = {"escritura", "datos_personales", "funcion"}


def _P(name: str, **kw) -> str:
    return prompts.load(__file__, name, **kw)


def _cell(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


def _allowed_numbers(question: str, cols: list[str], rows: list[tuple]) -> set[str]:
    texts = [question, str(len(rows))]
    for r in rows:
        for v in r:
            texts.append(str(v))
            if isinstance(v, (int, float, Decimal)):
                f = float(v)
                texts += [f"{f:.2f}", f"{f:,.2f}", f"{round(f)}", f"{round(f, 1)}", f"{f:,.0f}"]
    return numbers_in(" ".join(texts))


def _fallback(cols: list[str], rows: list[tuple], truncated: bool) -> str:
    if not rows:
        return "La consulta no devolvió filas."
    if len(rows) == 1 and len(cols) <= 4:
        return "Resultado: " + ", ".join(f"{c} = {_cell(v)}" for c, v in zip(cols, rows[0], strict=True)) + "."
    return f"La consulta devolvió {len(rows)} filas{' (truncado)' if truncated else ''}; vea la tabla de resultados."


def ask(question: str, cat: Catalog, semantic: dict, ex: Executor, llm: LLMProvider) -> dict:
    max_rows = int(semantic.get("max_rows", 200))
    max_cost = float(semantic.get("max_cost", 0) or 0)
    default_schema = (semantic.get("schemas") or ["public"])[0]
    tables = cat_mod.relevant_tables(cat, question)
    context = cat_mod.render(cat, tables) + "\n\n" + cat_mod.semantic_text(semantic)
    user = f"ESQUEMA DISPONIBLE:\n{context}\n\nPREGUNTA DEL USUARIO:\n{wrap_untrusted(question, 'usuario')}"
    issues: list[str] = []
    out = {"question": question, "status": "ok", "sql": None, "explanation": "", "assumptions": [], "columns": [], "rows": [],
           "row_count": 0, "truncated": False, "answer": "", "issues": issues, "tables": []}

    feedback = ""
    for attempt in range(2):
        with step("sql_proposal"):
            prop = llm.generate_json(_P("sql"), user + feedback, SqlProposal, max_tokens=2000)
        if prop.needs_clarification:
            out.update(status="aclaracion", answer=prop.clarification_question or "¿Puede precisar periodo, métrica o filtro?")
            return out
        out.update(explanation=prop.explanation, assumptions=prop.assumptions)
        g = guard.validate(prop.sql, cat, max_rows, default_schema, ex.dialect)
        if not g.ok:
            issues.append(f"SQL rechazado: {g.issues[0]}")
            out["proposed_sql"] = prop.sql
            if g.category in NO_RETRY or attempt == 1:
                out.update(status="rechazada", answer=f"No puedo ejecutar esa consulta: {g.issues[0]}.")
                return out
            feedback = f"\n\nTU CONSULTA ANTERIOR FUE RECHAZADA: {g.issues[0]}\nCorrígela usando solo el esquema disponible."
            continue
        cost = total_cost(ex.explain(g.sql))
        if max_cost and cost and cost > max_cost:
            out.update(status="rechazada", sql=g.sql,
                       answer=f"La consulta es demasiado costosa (costo estimado {cost:,.0f}, máximo {max_cost:,.0f}). Agregue un filtro de fechas o agrupe.")
            issues.append("costo estimado excede el máximo")
            return out
        try:
            with step("sql_execute"):
                cols, rows = ex.query(g.sql, max_rows)
        except Exception as e:  # error de la base: un reintento con el mensaje
            msg = str(e).splitlines()[0][:300]
            issues.append(f"error al ejecutar: {msg}")
            if attempt == 1:
                out.update(status="error", sql=g.sql, answer="La consulta falló en la base de datos; revise el detalle técnico.")
                return out
            feedback = f"\n\nTU CONSULTA ANTERIOR FALLÓ EN LA BASE: {msg}\nCorrígela."
            continue
        break

    truncated = len(rows) > max_rows
    rows = rows[:max_rows]
    out.update(sql=g.sql, tables=g.tables, columns=cols, rows=[[_cell(v) for v in r] for r in rows], row_count=len(rows), truncated=truncated)
    data_text = json.dumps({"columns": cols, "rows": out["rows"][:50]}, ensure_ascii=False, default=str)
    if injection_signals(data_text):
        issues.append("el resultado contiene texto con instrucciones dirigidas a sistemas de IA (tratado como dato)")
    with step("answer"):
        ans = llm.generate_json(_P("answer"), f"PREGUNTA: {question}\nSUPUESTOS: {prop.assumptions}\n\nRESULTADO:\n"
                                + wrap_untrusted(data_text, "base_de_datos"), Answer, max_tokens=800)
    unsupported = numbers_in(ans.text) - _allowed_numbers(question, cols, rows)
    if unsupported:
        issues.append(f"cifras sin respaldo en el resultado: {', '.join(sorted(unsupported))}; se usó un resumen automático")
        out["answer"] = _fallback(cols, rows, truncated)
    else:
        out["answer"] = ans.text
    return out


def explain_query(sql: str, cat: Catalog, semantic: dict, ex: Executor, llm: LLMProvider | None) -> dict:
    g = guard.validate(sql, cat, int(semantic.get("max_rows", 200)), (semantic.get("schemas") or ["public"])[0], ex.dialect)
    if not g.ok:
        return {"status": "rechazada", "issues": g.issues}
    p = ex.explain(g.sql)
    if p is None:
        return {"status": "sin_plan", "issues": ["el motor local no entrega planes; use PostgreSQL"]}
    suggestions = plan_mod.from_plan(p, cat, int(semantic.get("seq_scan_min_rows", 10_000)))
    out = {"status": "ok", "total_cost": total_cost(p), "suggestions": [s.model_dump() for s in suggestions], "explanation": None, "issues": []}
    if llm:
        e = llm.generate_json(_P("plan"), wrap_untrusted(json.dumps(p, ensure_ascii=False), "plan"), PlanExplanation, max_tokens=1000)
        bad = numbers_in(e.summary + " " + " ".join(e.concerns)) - numbers_in(plan_mod.plan_numbers(p))
        if bad:
            out["issues"].append(f"cifras de la explicación que no están en el plan: {', '.join(sorted(bad))}")
        out["explanation"] = e.model_dump()
    return out


def performance_review(cat: Catalog, semantic: dict, ex: Executor, n: int = 10) -> tuple[list[dict], list[IndexSuggestion]]:
    """Consultas más costosas de pg_stat_statements con plan genérico + reglas de catálogo. No ejecuta cambios."""
    min_rows = int(semantic.get("seq_scan_min_rows", 10_000))
    statements, found = [], []
    for s in ex.top_statements(n):
        row = {**s, "total_cost": None, "suggestions": [], "note": ""}
        g = guard.validate(s["query"], cat, 10**9, (semantic.get("schemas") or ["public"])[0], "postgres")
        if not g.ok:
            row["note"] = f"no analizada: {g.issues[0]}"
        else:
            try:
                p = ex.explain(s["query"], generic=True)
                sug = plan_mod.from_plan(p, cat, min_rows) if p else []
                row.update(total_cost=total_cost(p), suggestions=[x.sql for x in sug])
                found += sug
            except Exception as e:
                row["note"] = f"sin plan: {str(e).splitlines()[0][:200]}"
        statements.append(row)
    return statements, plan_mod.dedupe(found + plan_mod.from_catalog(cat))
