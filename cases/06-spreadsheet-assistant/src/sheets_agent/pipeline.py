"""Pipelines del caso 6.

analyze: perfil (código) -> plan restringido (modelo) -> ejecución con pandas (código; un reintento con el error)
         -> respuesta (modelo) -> cada cifra de la respuesta debe estar en el resultado -> libro con hoja de
         resultado, gráfico y hoja de pasos (el original no se modifica).
formula: perfil con letras de columna -> fórmula (modelo) -> validación sintáctica y de referencias (código)
         -> se escribe en una copia del libro.
"""

from __future__ import annotations

import io
import json
import re

import pandas as pd

from agentkit import prompts
from agentkit.citations import numbers_in
from agentkit.guardrails import wrap_untrusted
from agentkit.providers import LLMProvider
from agentkit.telemetry import step

from .engine import PlanError, numbers_of, profile, read_workbook, run_plan
from .schemas import Answer, Formula, Plan

BLOCKED_FUNCTIONS = {"WEBSERVICE", "FILTERXML", "CALL", "REGISTER.ID", "HYPERLINK", "RTD", "DDE", "INFO", "CELL", "IMPORTDATA", "IMPORTXML"}
MAX_ANSWER_ROWS = 50


def _P(name: str, **kw) -> str:
    return prompts.load(__file__, name, **kw)


def _profile_json(sheets) -> str:
    return json.dumps([p.model_dump() for p in profile(sheets)], ensure_ascii=False, default=str)


def plan_and_run(question: str, sheets: dict[str, pd.DataFrame], llm: LLMProvider) -> tuple[Plan, pd.DataFrame, list[str]]:
    user = f"Pregunta: {question}\n\nPerfil del libro (sin datos completos):\n{wrap_untrusted(_profile_json(sheets), 'perfil-del-libro')}"
    errors = []
    for attempt in range(2):
        with step("plan", attempt=attempt):
            plan = llm.generate_json(_P("plan"), user, Plan, max_tokens=3000)
        try:
            return plan, run_plan(plan, sheets), errors
        except PlanError as e:
            errors.append(str(e))
            user += f"\n\nEl plan anterior falló: {e}. Corrígelo usando solo columnas y hojas del perfil."
    raise PlanError("; ".join(errors))


def verify_answer(answer: Answer, result: pd.DataFrame, question: str) -> list[str]:
    allowed = numbers_of(result) | numbers_in(question)
    return sorted(numbers_in(answer.answer) - allowed)


def analyze(data: bytes, name: str, question: str, llm: LLMProvider) -> dict:
    sheets = read_workbook(data, name)
    plan, result, retries = plan_and_run(question, sheets, llm)
    table = result.head(MAX_ANSWER_ROWS).to_csv(index=False)
    with step("answer", rows=len(result)):
        ans = llm.generate_json(_P("answer"), f"Pregunta: {question}\nSupuestos: {plan.assumptions}\nFilas del resultado: {len(result)}\n"
                                f"Resultado (CSV, primeras {MAX_ANSWER_ROWS} filas):\n{wrap_untrusted(table, 'resultado')}", Answer, max_tokens=1500)
    unsupported = verify_answer(ans, result, question)
    if unsupported:
        ans.caveats.append(f"Cifras sin respaldo en el resultado (revise antes de usar): {unsupported}")
    return {"plan": plan, "result": result, "answer": ans, "unsupported": unsupported, "retries": retries, "sheets": sheets}


# ------------------------------------------------------------------ fórmulas
def column_map(df: pd.DataFrame) -> dict[str, str]:
    from openpyxl.utils import get_column_letter

    return {get_column_letter(i + 1): str(c) for i, c in enumerate(df.columns)}


_REF = re.compile(r"(?:'([^']+)'|([A-Za-z_][\w.]*))?!?\$?([A-Z]{1,3})\$?(\d+)")


def validate_formula(f: Formula, sheet: str, sheets: dict[str, pd.DataFrame]) -> list[str]:
    from openpyxl.formula import Tokenizer
    from openpyxl.utils import column_index_from_string

    problems = []
    if not f.formula.startswith("="):
        return ["la fórmula debe empezar con ="]
    if "[" in f.formula and re.search(r"\[[^\]]+\.(xlsx|xls|xlsm)\]", f.formula, re.I):
        problems.append("referencias a libros externos no permitidas")
    try:
        tokens = Tokenizer(f.formula).items
    except Exception as e:
        return [f"sintaxis inválida: {e}"]
    for t in tokens:
        if t.type == "FUNC" and t.subtype == "OPEN" and t.value.rstrip("(").upper() in BLOCKED_FUNCTIONS:
            problems.append(f"función no permitida: {t.value.rstrip('(')}")
        if t.type == "OPERAND" and t.subtype == "RANGE":
            ref = t.value
            if "!" in ref:
                sh = ref.split("!")[0].strip("'")
                if sh not in sheets:
                    problems.append(f"hoja inexistente en la fórmula: {sh}")
                    continue
                target = sheets[sh]
            else:
                target = sheets[sheet]
            for m in re.finditer(r"\$?([A-Z]{1,3})\$?(\d+)?", ref.split("!")[-1]):
                if column_index_from_string(m.group(1)) > len(target.columns) + 20:
                    problems.append(f"columna fuera del rango de datos: {m.group(1)}")
    if not re.fullmatch(r"[A-Z]{1,3}\d{1,7}", f.target_cell):
        problems.append("celda destino inválida")
    return problems


def write_formula(data: bytes, sheet: str, f: Formula, rows: int) -> bytes:
    from openpyxl import load_workbook
    from openpyxl.formula.translate import Translator

    wb = load_workbook(io.BytesIO(data))
    ws = wb[sheet]
    ws[f.target_cell] = f.formula
    if f.fill_down:
        col = re.match(r"[A-Z]+", f.target_cell).group(0)
        start = int(f.target_cell[len(col):])
        for r in range(start + 1, rows + 2):
            ws[f"{col}{r}"] = Translator(f.formula, origin=f.target_cell).translate_formula(f"{col}{r}")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def formula(data: bytes, name: str, sheet: str, question: str, llm: LLMProvider) -> dict:
    if name.lower().endswith(".csv"):
        raise ValueError("Las fórmulas requieren un libro .xlsx")
    sheets = read_workbook(data, name)
    if sheet not in sheets:
        raise ValueError(f"hoja inexistente: {sheet}")
    df = sheets[sheet]
    ctx = {"hoja": sheet, "filas_de_datos": len(df), "encabezados_en_fila": 1, "columnas": column_map(df),
           "otras_hojas": {k: column_map(v) for k, v in sheets.items() if k != sheet}, "primera_columna_libre": None}
    from openpyxl.utils import get_column_letter

    ctx["primera_columna_libre"] = get_column_letter(len(df.columns) + 1)
    user = f"Solicitud: {question}\n\nContexto del libro:\n{wrap_untrusted(json.dumps(ctx, ensure_ascii=False), 'contexto-del-libro')}"
    problems = []
    for attempt in range(2):
        with step("formula", attempt=attempt):
            f = llm.generate_json(_P("formula"), user, Formula, max_tokens=1200)
        problems = validate_formula(f, sheet, sheets)
        if not problems:
            return {"formula": f, "workbook": write_formula(data, sheet, f, len(df)), "problems": []}
        user += f"\n\nLa fórmula anterior tiene problemas: {problems}. Corrígela."
    return {"formula": f, "workbook": None, "problems": problems}
