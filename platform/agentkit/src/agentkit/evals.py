"""Evaluación con golden set como compuerta de CI.

Formato del golden set (JSONL, una línea por caso):
  {"id": "...", "input": {...}, "expected": {...}, "tags": ["..."]}

Cada caso define sus métricas con funciones scorer(expected, actual) -> float en [0, 1]
y umbrales mínimos. run_suite devuelve el reporte y main() sale con código 1 si algún
umbral no se cumple, para bloquear el despliegue en GitHub Actions.
"""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

Scorer = Callable[[dict, Any], float]


@dataclass
class SuiteReport:
    metrics: dict[str, float]
    thresholds: dict[str, float]
    failures: list[dict] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(self.metrics.get(k, 0.0) >= v for k, v in self.thresholds.items())

    def to_markdown(self) -> str:
        lines = ["| Métrica | Valor | Umbral | Estado |", "| --- | --- | --- | --- |"]
        for k, threshold in self.thresholds.items():
            value = self.metrics.get(k, 0.0)
            lines.append(f"| {k} | {value:.3f} | {threshold:.3f} | {'OK' if value >= threshold else 'FALLA'} |")
        return "\n".join(lines)


def load_jsonl(path: str | Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def run_suite(
    cases: list[dict],
    run: Callable[[dict], Any],
    scorers: dict[str, Scorer],
    thresholds: dict[str, float],
) -> SuiteReport:
    """Un scorer que devuelve None no aplica a ese caso: no suma ni cuenta en el promedio de esa métrica."""
    totals = {name: 0.0 for name in scorers}
    counts = {name: 0 for name in scorers}
    failures = []
    for case in cases:
        try:
            actual = run(case["input"])
        except Exception as exc:  # un error cuenta como 0 en todas las métricas
            failures.append({"id": case.get("id"), "error": repr(exc)})
            for name in scorers:
                counts[name] += 1
            continue
        for name, scorer in scorers.items():
            raw = scorer(case["expected"], actual)
            if raw is None:
                continue
            score = float(raw)
            totals[name] += score
            counts[name] += 1
            if score < 1.0:
                failures.append({"id": case.get("id"), "metric": name, "score": score})
    return SuiteReport({k: v / max(counts[k], 1) for k, v in totals.items()}, thresholds, failures)


# Scorers reutilizables
def numeric_close(expected: float, actual: float, rel_tol: float = 0.005) -> float:
    if expected is None or actual is None:
        return 1.0 if expected == actual else 0.0
    return 1.0 if math.isclose(float(expected), float(actual), rel_tol=rel_tol, abs_tol=1e-9) else 0.0


def set_recall(expected: list, actual: list) -> float:
    exp = {str(x).lower() for x in expected}
    if not exp:
        return 1.0
    act = {str(x).lower() for x in actual}
    return len(exp & act) / len(exp)


def set_precision(expected: list, actual: list) -> float:
    act = {str(x).lower() for x in actual}
    if not act:
        return 1.0 if not expected else 0.0
    exp = {str(x).lower() for x in expected}
    return len(exp & act) / len(act)


def gate(report: SuiteReport) -> None:
    """Imprime el reporte y termina con código 1 si una métrica queda bajo su umbral o si algún caso lanzó una excepción."""
    print(report.to_markdown())
    errors = [f for f in report.failures if "error" in f]
    below = [f for f in report.failures if "error" not in f]
    if below:
        print(f"\nResultados individuales por debajo de 1.0 (informativo; el umbral se evalúa sobre el promedio): {len(below)}")
        for f in below[:20]:
            print(f"  - {f['id']}: {f['metric']} = {f['score']:.3f}")
    if errors:
        print(f"\nCasos con error: {len(errors)}")
        for f in errors:
            print(f"  - {f['id']}: {f['error'][:300]}")
    sys.exit(0 if report.passed and not errors else 1)
