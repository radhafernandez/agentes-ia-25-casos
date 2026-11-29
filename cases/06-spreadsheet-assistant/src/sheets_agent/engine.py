"""Ejecución determinista: perfil de datos, evaluador de expresiones restringido y ejecutor de planes con pandas.

El modelo nunca ejecuta código: propone un plan con operaciones permitidas y expresiones de un
subconjunto de Python que se valida nodo por nodo (sin atributos, sin importaciones, sin llamadas
fuera de la lista blanca).
"""

from __future__ import annotations

import ast
import io
import operator
import re

import pandas as pd

from .schemas import ColumnProfile, Plan, SheetProfile, Step

MAX_ROWS = 1_000_000


class PlanError(ValueError):
    pass


# ------------------------------------------------------------------ carga y perfil
def read_workbook(data: bytes, name: str) -> dict[str, pd.DataFrame]:
    if name.lower().endswith(".csv"):
        return {"datos": pd.read_csv(io.BytesIO(data), nrows=MAX_ROWS)}
    sheets = pd.read_excel(io.BytesIO(data), sheet_name=None, engine="openpyxl", nrows=MAX_ROWS)
    return {str(k): v for k, v in sheets.items()}


_NUMERIC_TEXT = re.compile(r"^\s*-?[\d.,]+\s*$")


def profile(sheets: dict[str, pd.DataFrame], sample_size: int = 3) -> list[SheetProfile]:
    from agentkit.guardrails import redact_pii

    out = []
    for name, df in sheets.items():
        cols, issues = [], []
        for c in df.columns:
            s = df[c]
            non_null = s.dropna()
            sample = [redact_pii(str(v))[:40] for v in non_null.head(sample_size).tolist()]
            mn = mx = None
            if pd.api.types.is_numeric_dtype(s) or pd.api.types.is_datetime64_any_dtype(s):
                if len(non_null):
                    mn, mx = str(non_null.min()), str(non_null.max())
            elif len(non_null) and non_null.astype(str).str.match(_NUMERIC_TEXT).mean() > 0.9:
                issues.append(f"'{c}' parece numérica pero está como texto: use clean to_number")
            if (s.dtype == object or pd.api.types.is_string_dtype(s)) and len(non_null) and (non_null.astype(str) != non_null.astype(str).str.strip()).any():
                issues.append(f"'{c}' tiene espacios al inicio o final: use clean trim")
            cols.append(ColumnProfile(name=str(c), dtype=str(s.dtype), nulls=int(s.isna().sum()), unique=int(s.nunique()), sample=sample, min=mn, max=mx))
        if df.duplicated().any():
            issues.append(f"{int(df.duplicated().sum())} filas duplicadas")
        out.append(SheetProfile(sheet=name, rows=len(df), columns=cols, issues=issues))
    return out


# ------------------------------------------------------------------ expresiones restringidas
_ALLOWED = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.Call, ast.Name, ast.Constant, ast.Load,
            ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.Pow, ast.FloorDiv, ast.USub, ast.UAdd, ast.Not,
            ast.And, ast.Or, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn, ast.List, ast.Tuple)


def _funcs(df: pd.DataFrame):
    def col(name):
        if name not in df.columns:
            raise PlanError(f"columna inexistente: {name}")
        return df[name]

    def dt(s):
        return pd.to_datetime(s, errors="coerce")

    return {
        "col": col,
        "abs": lambda s: s.abs() if hasattr(s, "abs") else abs(s),
        "round": lambda s, n=0: s.round(int(n)) if hasattr(s, "round") else round(s, int(n)),
        "year": lambda s: dt(s).dt.year,
        "month": lambda s: dt(s).dt.month,
        "quarter": lambda s: dt(s).dt.quarter,
        "date": lambda text: pd.Timestamp(text),
        "upper": lambda s: s.astype(str).str.upper(),
        "lower": lambda s: s.astype(str).str.lower(),
        "contains": lambda s, text: s.astype(str).str.contains(str(text), case=False, regex=False),
        "if_": lambda cond, a, b: pd.Series(pd.NA, index=df.index).mask(cond, a).where(cond, b) if isinstance(cond, pd.Series) else (a if cond else b),
        "isnull": lambda s: s.isna(),
        "coalesce": lambda s, v: s.fillna(v),
    }


def validate_expr(expr: str) -> ast.Expression:
    if len(expr) > 500:
        raise PlanError("expresión demasiado larga")
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise PlanError(f"sintaxis inválida: {e.msg}") from e
    names = set(_funcs(pd.DataFrame()))
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED):
            raise PlanError(f"construcción no permitida: {type(node).__name__}")
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name) and node.func.id in names):
            raise PlanError("solo se permiten las funciones de la lista blanca")
        if isinstance(node, ast.Name) and node.id not in names and node.id not in ("True", "False", "None"):
            raise PlanError(f"nombre no permitido: {node.id}; use col('{node.id}')")
    return tree


_CMP = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge}


def _eval(node, env):
    if isinstance(node, ast.Expression):
        return _eval(node.body, env)
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_eval(e, env) for e in node.elts]
    if isinstance(node, ast.Name):
        return {"True": True, "False": False, "None": None}.get(node.id, env.get(node.id))
    if isinstance(node, ast.Call):
        return env[node.func.id](*[_eval(a, env) for a in node.args])
    if isinstance(node, ast.UnaryOp):
        v = _eval(node.operand, env)
        return -v if isinstance(node.op, ast.USub) else (+v if isinstance(node.op, ast.UAdd) else ~v if isinstance(v, pd.Series) else not v)
    if isinstance(node, ast.BinOp):
        a, b = _eval(node.left, env), _eval(node.right, env)
        ops = {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b, ast.Div: lambda: a / b,
               ast.Mod: lambda: a % b, ast.Pow: lambda: a ** b, ast.FloorDiv: lambda: a // b}
        return ops[type(node.op)]()
    if isinstance(node, ast.BoolOp):
        vals = [_eval(v, env) for v in node.values]
        out = vals[0]
        for v in vals[1:]:
            out = (out & v) if isinstance(node.op, ast.And) else (out | v)
        return out
    if isinstance(node, ast.Compare):
        left = _eval(node.left, env)
        result = None
        for op, comp in zip(node.ops, node.comparators, strict=True):
            right = _eval(comp, env)
            if isinstance(op, ast.In):
                r = left.isin(right) if isinstance(left, pd.Series) else left in right
            elif isinstance(op, ast.NotIn):
                r = ~left.isin(right) if isinstance(left, pd.Series) else left not in right
            else:
                r = _CMP[type(op)](left, right)
            result = r if result is None else (result & r)
            left = right
        return result
    raise PlanError(f"nodo no soportado: {type(node).__name__}")


def evaluate(expr: str, df: pd.DataFrame):
    return _eval(validate_expr(expr), _funcs(df))


# ------------------------------------------------------------------ ejecutor
def _need(cols: list[str], df: pd.DataFrame, op: str):
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise PlanError(f"{op}: columnas inexistentes {missing}; disponibles {list(df.columns)}")


def _to_number(s: pd.Series) -> pd.Series:
    from agentkit.citations import parse_number

    return s.map(lambda v: v if isinstance(v, int | float) else parse_number(str(v)) if pd.notna(v) else None).astype("Float64")


def run_step(step: Step, df: pd.DataFrame | None, sheets: dict[str, pd.DataFrame]) -> pd.DataFrame:
    op = step.op
    if op == "load":
        if step.sheet not in sheets:
            raise PlanError(f"hoja inexistente: {step.sheet}; disponibles {list(sheets)}")
        return sheets[step.sheet].copy()
    if df is None:
        raise PlanError("el primer paso debe ser load")
    if op == "filter":
        mask = evaluate(step.expr or "", df)
        if not isinstance(mask, pd.Series):
            raise PlanError("filter: la expresión debe producir una condición por fila")
        return df[mask.fillna(False).astype(bool)]
    if op == "compute":
        if not step.name:
            raise PlanError("compute: falta name")
        df = df.copy()
        df[step.name] = evaluate(step.expr or "", df)
        return df
    if op == "clean":
        _need([step.column], df, op)
        df = df.copy()
        s = df[step.column]
        df[step.column] = {
            "trim": lambda: s.astype("string").str.strip(),
            "to_number": lambda: _to_number(s),
            "to_date": lambda: pd.to_datetime(s, errors="coerce", dayfirst=True),
            "upper": lambda: s.astype("string").str.upper(),
            "lower": lambda: s.astype("string").str.lower(),
            "fill_null": lambda: s.fillna(step.value),
        }[step.action or "trim"]()
        return df
    if op == "group":
        _need(step.by + [a.column for a in step.aggs], df, op)
        if not step.aggs:
            raise PlanError("group: faltan agregaciones")
        return df.groupby(step.by, dropna=False).agg(**{a.alias: (a.column, a.func) for a in step.aggs}).reset_index()
    if op == "sort":
        _need(step.by, df, op)
        return df.sort_values(step.by, ascending=step.ascending)
    if op == "select":
        _need(step.columns, df, op)
        return df[step.columns]
    if op == "dedupe":
        _need(step.by, df, op)
        return df.drop_duplicates(subset=step.by or None)
    if op == "pivot":
        _need(step.index + step.columns[:1] + [step.values or ""], df, op)
        return pd.pivot_table(df, index=step.index, columns=step.columns[0], values=step.values, aggfunc=step.func or "sum", fill_value=0).reset_index()
    if op == "join":
        if step.sheet not in sheets:
            raise PlanError(f"join: hoja inexistente {step.sheet}")
        right = sheets[step.sheet]
        _need(step.on, df, op)
        _need(step.on, right, op)
        return df.merge(right, on=step.on, how=step.how)
    if op == "limit":
        return df.head(max(1, min(step.n or 10, 10_000)))
    raise PlanError(f"operación no soportada: {op}")


def run_plan(plan: Plan, sheets: dict[str, pd.DataFrame]) -> pd.DataFrame:
    if not plan.steps or plan.steps[0].op != "load":
        raise PlanError("el plan debe empezar con load")
    if len(plan.steps) > 25:
        raise PlanError("plan demasiado largo")
    df = None
    for i, step in enumerate(plan.steps, 1):
        try:
            df = run_step(step, df, sheets)
        except PlanError as e:
            raise PlanError(f"paso {i} ({step.op}): {e}") from e
        except Exception as e:  # errores de pandas con tipos incompatibles
            raise PlanError(f"paso {i} ({step.op}): {type(e).__name__}: {e}") from e
    return df.reset_index(drop=True)


def numbers_of(df: pd.DataFrame) -> set[str]:
    """Cifras presentes en el resultado (redondeadas a 0, 1 y 2 decimales) para verificar la respuesta."""
    out = set()
    for v in df.select_dtypes("number").to_numpy().ravel().tolist() + [len(df)]:
        try:
            f = float(v)
        except (TypeError, ValueError):
            continue
        if pd.isna(f):
            continue
        for d in (0, 1, 2):
            out.add(f"{round(f, d):.4f}".rstrip("0").rstrip("."))
        if 0 < abs(f) <= 1:  # proporciones expresadas como porcentaje
            for d in (0, 1, 2):
                out.add(f"{round(f * 100, d):.4f}".rstrip("0").rstrip("."))
    return out
