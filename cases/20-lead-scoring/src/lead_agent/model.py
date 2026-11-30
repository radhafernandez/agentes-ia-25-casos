"""Modelo predictivo de conversión: regresión logística regularizada, exportada como JSON.

Por qué este diseño:
- Calibrado y auditable: la probabilidad es la de un modelo con coeficientes legibles.
- Explicación exacta: en un modelo lineal la contribución de cada variable al logit es coeficiente por valor
  estandarizado (lo que SHAP calcula para modelos lineales); no hay aproximación.
- Sin pickle: el modelo es JSON (coeficientes, medias, categorías, umbrales). Leerlo no ejecuta código, a diferencia
  de cargar un .pkl o .joblib desde un bucket. scikit-learn solo se usa al entrenar.

Validación temporal: los últimos `valid_months` meses no se usan para entrenar; ahí se miden AUC, lift del decil
superior, Brier, error de calibración (ECE) y la auditoría por segmento. Después se reentrena con todo el historial.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from datetime import UTC, date, datetime

from .features import CATEGORICAL, NUMERIC, numeric, size_band

POLICY = {"min_auc": 0.70, "min_lift": 2.0, "max_ece": 0.05, "max_auc_drop": 0.02, "max_segment_gap": 0.06, "min_segment_n": 50}


def _sigmoid(z: float) -> float:
    return 1 / (1 + math.exp(-z)) if z >= 0 else math.exp(z) / (1 + math.exp(z))


# ------------------------------------------------------------------ entrenamiento
def _fit(rows: list[dict], C: float):
    import numpy as np
    from sklearn.linear_model import LogisticRegression

    emp = sorted(float(r["employees"]) for r in rows if r.get("employees") not in (None, ""))
    median = emp[len(emp) // 2] if emp else 100.0
    nums = [numeric(r, median) for r in rows]
    stats = {}
    for f in NUMERIC:
        vals = [n[f] for n in nums]
        mean = sum(vals) / len(vals)
        std = math.sqrt(sum((v - mean) ** 2 for v in vals) / len(vals)) or 1.0
        stats[f] = {"mean": mean, "std": std}
    cats = {c: sorted({str(r.get(c) or "desconocido") for r in rows}) for c in CATEGORICAL}
    keys = NUMERIC + [f"{c}={v}" for c in CATEGORICAL for v in cats[c]]
    X = np.zeros((len(rows), len(keys)))
    idx = {k: i for i, k in enumerate(keys)}
    for i, (r, n) in enumerate(zip(rows, nums, strict=True)):
        for f in NUMERIC:
            X[i, idx[f]] = (n[f] - stats[f]["mean"]) / stats[f]["std"]
        for c in CATEGORICAL:
            X[i, idx[f"{c}={r.get(c) or 'desconocido'}"]] = 1.0
    y = np.array([int(r["converted"]) for r in rows])
    clf = LogisticRegression(C=C, max_iter=2000).fit(X, y)
    freq = {c: Counter(str(r.get(c) or "desconocido") for r in rows) for c in CATEGORICAL}
    return {"employees_median": median, "numeric": stats, "categories": cats,
            "coef": {k: float(w) for k, w in zip(keys, clf.coef_[0], strict=True)}, "intercept": float(clf.intercept_[0]),
            "category_freq": {c: {v: n / len(rows) for v, n in freq[c].items()} for c in CATEGORICAL}}


def _month_cut(rows: list[dict], months: int) -> str:
    last = max(r["created_at"][:10] for r in rows)
    y, m = int(last[:4]), int(last[5:7]) - months + 1
    while m <= 0:
        y, m = y - 1, m + 12
    return date(y, m, 1).isoformat()


def train(rows: list[dict], valid_months: int = 3, C: float = 1.0, current: dict | None = None, policy: dict | None = None) -> dict:
    policy = {**POLICY, **(policy or {})}
    rows = [r for r in rows if str(r.get("converted", "")) in ("0", "1", 0, 1)]
    cut = _month_cut(rows, valid_months)
    tr = [r for r in rows if r["created_at"][:10] < cut]
    va = [r for r in rows if r["created_at"][:10] >= cut]
    if len(tr) < 500 or len(va) < 200 or len({int(r["converted"]) for r in va}) < 2:
        raise ValueError(f"historial insuficiente: {len(tr)} para entrenar y {len(va)} para validar (mínimo 500 y 200, con ambos resultados)")
    m_tr = _fit(tr, C)
    probs = [score(m_tr, r)["probability"] for r in va]
    ys = [int(r["converted"]) for r in va]
    metrics = evaluate(ys, probs)
    segments = segment_audit(va, probs, policy)
    final = _fit(rows, C)
    all_probs = sorted(score(final, r)["probability"] for r in rows)
    final.update(
        version=datetime.now(UTC).strftime("%Y%m%dT%H%M%S"),
        trained_at=datetime.now(UTC).isoformat(),
        window={"from": rows[0]["created_at"][:10], "to": rows[-1]["created_at"][:10], "valid_from": cut,
                "n_train": len(tr), "n_valid": len(va), "base_rate": sum(int(r["converted"]) for r in rows) / len(rows)},
        validation=metrics, segments=segments,
        deciles=[all_probs[int(len(all_probs) * q / 10)] for q in range(1, 10)],
        baseline=drift_baseline(rows, final),
        algorithm="regresion_logistica_l2", C=C,
    )
    final["gate"] = gate(final, current, policy)
    return final


def gate(m: dict, current: dict | None, policy: dict) -> dict:
    v = m["validation"]
    reasons = []
    if v["auc"] < policy["min_auc"]:
        reasons.append(f"AUC {v['auc']:.3f} < {policy['min_auc']}")
    if v["lift_top_decile"] < policy["min_lift"]:
        reasons.append(f"lift del decil superior {v['lift_top_decile']:.2f} < {policy['min_lift']}")
    if v["ece"] > policy["max_ece"]:
        reasons.append(f"error de calibración {v['ece']:.3f} > {policy['max_ece']}")
    if current and v["auc"] < current["validation"]["auc"] - policy["max_auc_drop"]:
        reasons.append(f"AUC cae frente al modelo vigente ({current['validation']['auc']:.3f})")
    flagged = [s for s in m["segments"] if s["flag"]]
    return {"passed": not reasons, "reasons": reasons, "segment_flags": [f"{s['dimension']}={s['segment']}: {s['flag']}" for s in flagged],
            "needs_justification": bool(flagged)}


# ------------------------------------------------------------------ puntuación y explicación
def score(m: dict, row: dict) -> dict:
    n = numeric(row, m["employees_median"])
    contrib = {}
    for f in NUMERIC:
        s = m["numeric"][f]
        contrib[f] = m["coef"][f] * (n[f] - s["mean"]) / s["std"]
    for c in CATEGORICAL:
        val = str(row.get(c) or "desconocido")
        avg = sum(m["coef"].get(f"{c}={v}", 0.0) * p for v, p in m["category_freq"][c].items())
        contrib[c] = m["coef"].get(f"{c}={val}", 0.0) - avg  # categoría nueva: sin efecto propio
    z = m["intercept"] + sum(m["coef"][f] * (n[f] - m["numeric"][f]["mean"]) / m["numeric"][f]["std"] for f in NUMERIC) \
        + sum(m["coef"].get(f"{c}={row.get(c) or 'desconocido'}", 0.0) for c in CATEGORICAL)
    p = _sigmoid(z)
    decile = 1 + sum(p >= t for t in m.get("deciles", []))
    return {"probability": p, "score": round(100 * p), "decile": decile, "contributions": contrib}


def top_factors(contrib: dict, row: dict, k: int = 3) -> list[dict]:
    from .features import LABELS

    items = sorted(contrib.items(), key=lambda kv: -abs(kv[1]))[:k]
    out = []
    for f, c in items:
        value = row.get("employees", "") if f in ("log_employees", "employees_unknown") else row.get(f, "")
        out.append({"feature": f, "label": LABELS[f], "value": value if value != "" else "desconocido",
                    "direction": "sube" if c > 0 else "baja", "effect": round(c, 3)})
    return out


# ------------------------------------------------------------------ métricas
def auc(ys: list[int], ps: list[float]) -> float:
    pairs = sorted(zip(ps, ys, strict=True))
    ranks, i = [0.0] * len(pairs), 0
    while i < len(pairs):
        j = i
        while j + 1 < len(pairs) and pairs[j + 1][0] == pairs[i][0]:
            j += 1
        for k in range(i, j + 1):
            ranks[k] = (i + j) / 2 + 1
        i = j + 1
    pos = sum(ys)
    neg = len(ys) - pos
    rank_sum = sum(r for r, (_, y) in zip(ranks, pairs, strict=True) if y == 1)
    return (rank_sum - pos * (pos + 1) / 2) / (pos * neg)


def evaluate(ys: list[int], ps: list[float]) -> dict:
    n = len(ys)
    base = sum(ys) / n
    order = sorted(range(n), key=lambda i: -ps[i])
    top = order[: max(1, n // 10)]
    bins = defaultdict(list)
    for y, p in zip(ys, ps, strict=True):
        bins[min(int(p * 10), 9)].append((y, p))
    ece = sum(len(b) / n * abs(sum(y for y, _ in b) / len(b) - sum(p for _, p in b) / len(b)) for b in bins.values())
    return {"n": n, "base_rate": round(base, 4), "auc": round(auc(ys, ps), 4),
            "lift_top_decile": round((sum(ys[i] for i in top) / len(top)) / base, 3),
            "brier": round(sum((p - y) ** 2 for y, p in zip(ys, ps, strict=True)) / n, 4), "ece": round(ece, 4),
            "calibration": [{"bin": f"{b / 10:.1f}-{(b + 1) / 10:.1f}", "n": len(v), "predicted": round(sum(p for _, p in v) / len(v), 3),
                             "actual": round(sum(y for y, _ in v) / len(v), 3)} for b, v in sorted(bins.items())]}


def segment_audit(rows: list[dict], ps: list[float], policy: dict) -> list[dict]:
    """Calibración por segmento (región, tamaño): el modelo no debe sobre o subestimar un segmento."""
    out = []
    for dim, key in (("region", lambda r: r.get("region") or "otra"), ("tamano", lambda r: size_band(r.get("employees")))):
        groups = defaultdict(list)
        for r, p in zip(rows, ps, strict=True):
            groups[key(r)].append((int(r["converted"]), p))
        for seg, v in sorted(groups.items()):
            pred, act = sum(p for _, p in v) / len(v), sum(y for y, _ in v) / len(v)
            gap = pred - act
            flag = ""
            if len(v) >= policy["min_segment_n"] and abs(gap) > policy["max_segment_gap"]:
                flag = f"{'sobrestima' if gap > 0 else 'subestima'} {abs(gap):.1%} (n={len(v)})"
            out.append({"dimension": dim, "segment": seg, "n": len(v), "predicted": round(pred, 4), "actual": round(act, 4),
                        "gap": round(gap, 4), "flag": flag})
    return out


# ------------------------------------------------------------------ deriva
def drift_baseline(rows: list[dict], m: dict) -> dict:
    nums = [numeric(r, m["employees_median"]) for r in rows]
    base = {}
    for f in ("log_employees", "pages_viewed", "email_engagement"):
        vals = sorted(n[f] for n in nums)
        edges = sorted({vals[int(len(vals) * q / 10)] for q in range(1, 10)})
        base[f] = {"edges": edges, "dist": _hist([n[f] for n in nums], edges)}
    for c in CATEGORICAL + ["demo_requested", "budget_mentioned"]:
        cnt = Counter(str(r.get(c) or "desconocido") for r in rows)
        base[c] = {"dist": {k: v / len(rows) for k, v in cnt.items()}}
    return base


def _hist(vals: list[float], edges: list[float]) -> list[float]:
    counts = [0] * (len(edges) + 1)
    for v in vals:
        counts[sum(v >= e for e in edges)] += 1
    return [c / len(vals) for c in counts]


def psi(expected: list[float] | dict, actual: list[float] | dict) -> float:
    if isinstance(expected, dict):
        keys = set(expected) | set(actual)
        expected, actual = [expected.get(k, 0) for k in keys], [actual.get(k, 0) for k in keys]
    eps = 1e-4
    return sum((a - e) * math.log((a + eps) / (e + eps)) for e, a in zip(expected, actual, strict=True))


def drift(m: dict, rows: list[dict]) -> dict:
    nums = [numeric(r, m["employees_median"]) for r in rows]
    out = {}
    for f, b in m["baseline"].items():
        if "edges" in b:
            out[f] = round(psi(b["dist"], _hist([n[f] for n in nums], b["edges"])), 4)
        else:
            cnt = Counter(str(r.get(f) or "desconocido") for r in rows)
            out[f] = round(psi(b["dist"], {k: v / len(rows) for k, v in cnt.items()}), 4)
    return out
