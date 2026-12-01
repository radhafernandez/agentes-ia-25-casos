"""Planes y respuestas grabados del modelo (modo replay) para los libros de ejemplo."""

import csv
import io
import re
import shutil
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"
VENTAS, GASTOS = "workbooks/inbox/ventas_2025.xlsx", "workbooks/inbox/gastos_2025.csv"

Q_MARGEN = "¿Cuál fue el margen bruto por región en 2025? Incluye un gráfico de barras."
Q_TOP = "Top 3 productos por unidades vendidas en el primer trimestre"
Q_CATEGORIA = "Ingresos por categoría de producto"
Q_GASTOS = "Gasto total de TI por concepto"

BASE = [{"op": "load", "sheet": "Ventas"}, {"op": "dedupe"}, {"op": "clean", "column": "costo_unitario", "action": "to_number"},
        {"op": "clean", "column": "vendedor", "action": "trim"}]
PLANS = {
    Q_MARGEN: {"steps": BASE + [
        {"op": "filter", "expr": "year(col('fecha')) == 2025"},
        {"op": "compute", "name": "ingreso", "expr": "col('cantidad') * col('precio_unitario')"},
        {"op": "compute", "name": "margen", "expr": "col('cantidad') * (col('precio_unitario') - col('costo_unitario'))"},
        {"op": "group", "by": ["region"], "aggs": [{"column": "ingreso", "func": "sum", "alias": "ingreso"}, {"column": "margen", "func": "sum", "alias": "margen"}]},
        {"op": "compute", "name": "margen_pct", "expr": "round(col('margen') / col('ingreso'), 4)"},
        {"op": "sort", "by": ["margen"], "ascending": False}],
        "output_name": "Margen por región", "chart": {"type": "bar", "x": "region", "y": ["margen"], "title": "Margen bruto por región 2025"},
        "assumptions": ["Se eliminaron filas duplicadas exactas."]},
    Q_TOP: {"steps": BASE + [
        {"op": "filter", "expr": "quarter(col('fecha')) == 1"},
        {"op": "group", "by": ["producto"], "aggs": [{"column": "cantidad", "func": "sum", "alias": "unidades"}]},
        {"op": "sort", "by": ["unidades"], "ascending": False}, {"op": "limit", "n": 3}],
        "output_name": "Top 3 T1", "assumptions": ["Primer trimestre = enero a marzo de 2025."]},
    Q_CATEGORIA: {"steps": BASE + [
        {"op": "join", "sheet": "Productos", "on": ["producto"], "how": "left"},
        {"op": "compute", "name": "ingreso", "expr": "col('cantidad') * col('precio_unitario')"},
        {"op": "group", "by": ["categoria"], "aggs": [{"column": "ingreso", "func": "sum", "alias": "ingreso"}]},
        {"op": "sort", "by": ["ingreso"], "ascending": False}],
        "output_name": "Ingresos por categoría", "chart": {"type": "pie", "x": "categoria", "y": ["ingreso"], "title": "Ingresos por categoría"}},
    Q_GASTOS: {"steps": [{"op": "load", "sheet": "datos"}, {"op": "filter", "expr": "col('departamento') == 'TI'"},
                         {"op": "group", "by": ["concepto"], "aggs": [{"column": "monto", "func": "sum", "alias": "total"}]},
                         {"op": "sort", "by": ["total"], "ascending": False}], "output_name": "Gasto TI"},
}


def _question(u: str) -> str:
    return re.search(r"Pregunta: (.+)", u).group(1).strip()


def _answer(s, u):
    """Redacta la respuesta con la primera fila real del resultado (como haría el modelo)."""
    table = u.split("):\n", 1)[1].split("\n", 1)[1].rsplit("\n</untrusted_", 1)[0]
    rows = list(csv.reader(io.StringIO(table)))
    head, first = rows[0], rows[1]
    num = next((v for v in reversed(first) if re.fullmatch(r"-?\d+(\.\d+)?", v) and "." not in v), first[-1])
    return {"answer": f"El primer resultado es {first[0]} con {head[-1] if num == first[-1] else 'valor'} de {float(num):,.0f}.", "caveats": []}


def make_llm() -> FakeProvider:
    llm = FakeProvider()
    llm.on_json("Plan", lambda s, u: PLANS[_question(u)])
    llm.on_json("Answer", _answer)
    llm.on_json("Formula", lambda s, u: {"formula": "=D2*(E2-F2)", "target_cell": "I2", "fill_down": True,
                                         "explanation": "Margen bruto de cada venta: cantidad por la diferencia entre precio y costo."})
    return llm


@pytest.fixture
def store(tmp_path):
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    return LocalStore(tmp_path)
