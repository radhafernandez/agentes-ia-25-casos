"""Lectura de la respuesta de Cortex Agents y verificación de cifras.

parse()  junta el texto, las consultas SQL, los resultados (tool_result de Cortex Analyst y contenido table), las
         citas de Cortex Search y el gráfico (Vega-Lite) de una respuesta de agent:run sin streaming.
verify() exige que cada cifra del texto esté en los resultados, en las citas o en la pregunta, con la precisión con
         que aparece (USD 49,855.03 contra 49855.03; 46.3 % contra -46.3 o contra 0.463). Lo que no aparece se marca:
         la respuesta se muestra con la advertencia y la tabla, y no se puede compartir.
"""

from __future__ import annotations

import re

NUM = re.compile(r"(?<![\w.])-?\d[\d,]*(?:\.\d+)?\s*%?")
MAX_ROWS = 50


def _item(c: dict, kind: str) -> dict:
    inner = c.get(kind)
    return inner if isinstance(inner, dict) else c


def _table(rs: dict, title: str = "", sql: str = "", query_id: str = "") -> dict:
    meta = rs.get("resultSetMetaData") or {}
    cols = [str(t.get("name", f"c{i}")).lower() for i, t in enumerate(meta.get("rowType") or [])]
    data = rs.get("data") or []
    if not cols and data:
        cols = [f"c{i}" for i in range(len(data[0]))]
    return {"title": title, "sql": sql, "query_id": query_id, "columns": cols, "rows": data[:MAX_ROWS], "row_count": meta.get("numRows", len(data)),
            "truncated": bool(rs.get("result_set_truncated")) or len(data) > MAX_ROWS}


def parse(resp: dict) -> dict:
    text, sql, tables, citations, chart, tools = [], [], {}, [], None, []
    for c in resp.get("content") or []:
        kind = c.get("type")
        if kind == "text":
            text.append(str(c.get("text", "")))
            for a in c.get("annotations") or []:
                if a.get("type") == "cortex_search_citation":
                    citations.append({"doc_id": a.get("doc_id", ""), "title": a.get("doc_title", ""), "text": str(a.get("text", ""))[:1200],
                                      "path": a.get("relative_path") or a.get("stage_path", "")})
        elif kind == "tool_use":
            tools.append(_item(c, "tool_use").get("name", ""))
        elif kind == "tool_result":
            tr = _item(c, "tool_result")
            for part in tr.get("content") or []:
                js = part.get("json") if isinstance(part, dict) else None
                if not isinstance(js, dict):
                    continue
                if js.get("sql"):
                    sql.append(js["sql"])
                if isinstance(js.get("result_set"), dict):
                    qid = js.get("query_id") or f"r{len(tables)}"
                    tables.setdefault(qid, _table(js["result_set"], tr.get("name", ""), js.get("sql", ""), qid))
                for s in js.get("searchResults") or js.get("search_results") or []:
                    citations.append({"doc_id": s.get("doc_id", ""), "title": s.get("doc_title", ""), "text": str(s.get("text", ""))[:1200], "path": s.get("source_id", "")})
        elif kind == "table":
            t = _item(c, "table")
            qid = t.get("query_id") or f"r{len(tables)}"
            if qid in tables:
                tables[qid]["title"] = t.get("title") or tables[qid]["title"]
            elif isinstance(t.get("result_set"), dict):
                tables[qid] = _table(t["result_set"], t.get("title", ""), "", qid)
        elif kind == "chart":
            chart = _item(c, "chart").get("chart_spec")
    return {"text": "\n".join(t for t in text if t).strip(), "sql": list(dict.fromkeys(sql)), "tables": list(tables.values()),
            "citations": citations, "chart_spec": chart, "tools": tools, "status": resp.get("status", "completed"),
            "warnings": [w.get("message", "") for w in resp.get("warnings") or []]}


def _value(raw: str) -> tuple[float, int, bool] | None:
    s = raw.strip()
    pct = s.endswith("%")
    s = s.rstrip("%").strip().replace(",", "")
    try:
        v = float(s)
    except ValueError:
        return None
    dec = len(s.split(".")[1]) if "." in s else 0
    return v, dec, pct


def _numbers(text: str) -> list[tuple[str, float, int, bool]]:
    out = []
    for m in NUM.finditer(text or ""):
        raw = m.group(0).strip()
        parsed = _value(raw)
        if parsed and len(re.sub(r"\D", "", raw.split(".")[0])) >= 2:
            out.append((raw, *parsed))
    return out


def _cells(tables: list[dict]) -> tuple[list[float], set[str]]:
    nums, tokens = [], set()
    for t in tables:
        for row in t["rows"]:
            for cell in row:
                if cell is None:
                    continue
                s = str(cell)
                try:
                    nums.append(float(s))
                except ValueError:
                    tokens.update(re.findall(r"\d+", s))  # fechas y códigos: 2026-11-01 -> 2026, 11, 01
    return nums, tokens


def verify(parsed: dict, question: str = "") -> dict:
    nums, tokens = _cells(parsed["tables"])
    context = " ".join([question] + [c["text"] for c in parsed["citations"]] + [t.get("title", "") for t in parsed["tables"]])
    ctx_values = {(round(v, d), d) for _, v, d, _ in _numbers(context)}
    unverified = []
    for raw, v, dec, pct in _numbers(parsed["text"]):
        if (round(v, dec), dec) in ctx_values or (dec == 0 and str(int(abs(v))) in tokens):
            continue
        targets = {round(v, dec), round(abs(v), dec)}
        cands = nums + ([c * 100 for c in nums] if pct else [])
        ok = any(round(c, dec) in targets or round(abs(c), dec) in targets for c in cands)
        if not ok:
            unverified.append(raw)
    has_data = bool(parsed["tables"] or parsed["citations"])
    return {"verified": not unverified and (has_data or not _numbers(parsed["text"])), "unverified_numbers": unverified}
