"""Acceso a Snowflake con dos identidades, y una cuenta simulada para local y pruebas.

  CortexClient     REST de Cortex Agents con el token de Entra ID de cada persona (External OAuth). Snowflake abre la
                   sesión con su usuario y su rol predeterminado; las políticas de acceso por fila y enmascaramiento
                   deciden qué ve. Lo usa el gateway.
  ServiceSession   conector de Python con federación de identidades de la carga de trabajo (WIF): el runtime del agente
                   entra como SVC_ASISTENTE_VENTAS con su identidad de nube, sin secretos. Resumen semanal, uso y
                   consultas de BI.
  FakeSnowflake    SQLite con los datos de sample_data/snow, que emula el acceso por territorio, el enmascaramiento y
                   la forma de las respuestas de Cortex Agents (tool_result con sql y result_set, table, text con citas).
"""

from __future__ import annotations

import csv
import json
import re
import sqlite3
import time
import unicodedata
import uuid
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlparse

AGENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]*\.[A-Za-z_][A-Za-z0-9_$]*\.[A-Za-z_][A-Za-z0-9_$]*$")


class SnowflakeError(RuntimeError):
    pass


class AuthRejected(SnowflakeError):
    """Snowflake rechazó el token: vencido, audiencia distinta o usuario sin mapeo (401)."""


class AccessDenied(SnowflakeError):
    """El rol de la persona no puede usar el agente o sus herramientas (403)."""


class Busy(SnowflakeError):
    """Límite de concurrencia o warehouse suspendido por el monitor de créditos (429 o 503)."""


def _check_agent(name: str) -> list[str]:
    if not AGENT_RE.match(name or ""):
        raise ValueError("agente inválido: use BASE.ESQUEMA.AGENTE")
    return name.split(".")


def _body(question: str) -> dict:
    return {"messages": [{"role": "user", "content": [{"type": "text", "text": question}]}], "stream": False}


class CortexClient:
    """agent:run sin streaming con el token de la persona. El token no se registra en ningún log."""

    def __init__(self, account_url: str, token: str, token_type: str = "OAUTH", client=None, timeout: float = 120):
        if urlparse(account_url).scheme != "https":
            raise ValueError("SNOWFLAKE_ACCOUNT_URL debe ser https://<cuenta>.snowflakecomputing.com")
        self.base, self.token, self.token_type, self.timeout = account_url.rstrip("/"), token, token_type, timeout
        self.client = client

    def agent_run(self, agent: str, question: str) -> dict:
        import httpx

        db, schema, name = _check_agent(agent)
        url = f"{self.base}/api/v2/databases/{db}/schemas/{schema}/agents/{name}:run"
        headers = {"Authorization": f"Bearer {self.token}", "X-Snowflake-Authorization-Token-Type": self.token_type,
                   "Content-Type": "application/json", "Accept": "application/json"}
        client = self.client or httpx.Client(timeout=self.timeout)
        for attempt in range(2):
            r = client.post(url, headers=headers, json=_body(question))
            if r.status_code in (429, 503) and attempt == 0:
                time.sleep(2)
                continue
            break
        if r.status_code == 401:
            raise AuthRejected("Snowflake rechazó el token: inicie sesión de nuevo o pida que su usuario esté mapeado (LOGIN_NAME = UPN)")
        if r.status_code == 403:
            raise AccessDenied("su rol de Snowflake no puede usar el asistente; pida acceso al equipo de BI")
        if r.status_code in (429, 503):
            raise Busy("Snowflake está ocupado o el warehouse del asistente está suspendido; intente en unos minutos")
        if r.status_code >= 400:
            raise SnowflakeError(f"Snowflake respondió {r.status_code} (X-Snowflake-Request-ID {r.headers.get('X-Snowflake-Request-ID', '')})")
        data = r.json()
        return data.get("response", data) if isinstance(data, dict) else {}


class ServiceSession:
    """Usuario de servicio con WIF. Variables: SNOWFLAKE_ACCOUNT, SNOWFLAKE_WIF_PROVIDER (AWS, GCP o AZURE),
    SNOWFLAKE_USER (opcional), SNOWFLAKE_WAREHOUSE, SNOWFLAKE_ROLE. En Azure con identidad asignada por el usuario,
    MANAGED_IDENTITY_CLIENT_ID."""

    def __init__(self, env: dict):
        import snowflake.connector

        args = {"account": env["SNOWFLAKE_ACCOUNT"], "authenticator": "WORKLOAD_IDENTITY",
                "workload_identity_provider": env.get("SNOWFLAKE_WIF_PROVIDER", "").upper(),
                "warehouse": env.get("SNOWFLAKE_WAREHOUSE", "WH_ASISTENTE_VENTAS"), "role": env.get("SNOWFLAKE_ROLE", "VENTAS_SERVICIO"),
                "application": "agentes-ia-caso-25", "client_session_keep_alive": False}
        if args["workload_identity_provider"] not in ("AWS", "GCP", "AZURE"):
            raise ValueError("SNOWFLAKE_WIF_PROVIDER debe ser AWS, GCP o AZURE")
        if env.get("SNOWFLAKE_USER"):
            args["user"] = env["SNOWFLAKE_USER"]
        self.conn = snowflake.connector.connect(**args)
        self.user = "SVC_ASISTENTE_VENTAS"

    def query(self, sql: str, params: dict | None = None) -> list[dict]:
        cur = self.conn.cursor(snowflake_dict_cursor())
        try:
            cur.execute(sql, params or {})
            return [{k.lower(): v for k, v in row.items()} for row in cur.fetchall()]
        finally:
            cur.close()

    def agent_run(self, agent: str, question: str) -> dict:
        _check_agent(agent)
        rows = self.query("SELECT SNOWFLAKE.CORTEX.DATA_AGENT_RUN(%(agent)s, %(body)s) AS r", {"agent": agent, "body": json.dumps(_body(question) | {"stream": False})})
        return json.loads(rows[0]["r"]) if rows else {}


def snowflake_dict_cursor():
    from snowflake.connector import DictCursor

    return DictCursor


# ---------------------------------------------------------------------------------------------------------------
# Cuenta simulada


TABLES = {"territorios": "datos/territorios.csv", "clientes": "datos/clientes.csv", "productos": "datos/productos.csv",
          "ventas": "datos/ventas.csv", "cuotas": "datos/cuotas.csv", "sell_out": "datos/sell_out.csv",
          "acceso_territorio": "seguridad/acceso_territorio.csv", "acceso_total": "seguridad/acceso_total.csv", "usuarios": "usuarios.csv"}
NUMERIC = {"precio_caja", "costo_caja", "cajas", "venta_neta", "costo", "cuota_cajas", "cajas_sell_out", "puntos_venta_activos"}
SERVICE_USER = ("SVC_ASISTENTE_VENTAS", "VENTAS_SERVICIO")


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()


class FakeSnowflake:
    """Emula la cuenta: login por UPN, acceso por territorio, enmascaramiento y respuestas de Cortex Agents.

    El "modelo" de la simulación comete un error a propósito: en la venta neta total agrega una comparación con el
    mes anterior que no está en los resultados. Sirve para probar la verificación de cifras."""

    def __init__(self, data_root: str | Path, login: str | None = None, as_of: date | None = None):
        self.root = Path(data_root) / "snow"
        self.as_of = as_of or date.today()
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        for name, rel in TABLES.items():
            with (self.root / rel).open(encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
            cols = list(rows[0].keys()) if rows else ["x"]
            self.db.execute(f"CREATE TABLE {name} ({', '.join(c + (' REAL' if c in NUMERIC else ' TEXT') for c in cols)})")
            self.db.executemany(f"INSERT INTO {name} VALUES ({', '.join('?' * len(cols))})",
                                [[float(r[c]) if c in NUMERIC else r[c] for c in cols] for r in rows])
        if login is None:
            self.user, self.role = SERVICE_USER
        else:
            row = self.db.execute("SELECT user_name, default_role FROM usuarios WHERE lower(login_name) = lower(?)", (login,)).fetchone()
            if not row:
                raise AuthRejected("Snowflake rechazó el token: inicie sesión de nuevo o pida que su usuario esté mapeado (LOGIN_NAME = UPN)")
            self.user, self.role = row["user_name"], row["default_role"]
        self._policies()

    def _policies(self) -> None:
        full = self.db.execute("SELECT 1 FROM acceso_total WHERE user_name = ?", (self.user,)).fetchone()
        terr = "1=1" if full else f"territorio_id IN (SELECT territorio_id FROM acceso_territorio WHERE user_name = '{self.user}')"
        sees_cost = self.role in ("VENTAS_SUPERVISOR", "VENTAS_BI", "VENTAS_SERVICIO")
        cost = "costo" if sees_cost else "NULL AS costo"
        phone = "telefono" if self.role == "VENTAS_BI" else "'***' AS telefono"
        self.db.executescript(f"""
            CREATE TEMP VIEW v_ventas AS SELECT venta_id, fecha, cliente_id, producto_id, territorio_id, cajas, venta_neta, {cost} FROM ventas WHERE {terr};
            CREATE TEMP VIEW v_clientes AS SELECT cliente_id, nombre, canal, territorio_id, vendedor_login, {phone} FROM clientes WHERE {terr};
            CREATE TEMP VIEW v_cuotas AS SELECT * FROM cuotas WHERE {terr};
            CREATE TEMP VIEW v_sell_out AS SELECT * FROM sell_out WHERE {terr};
            CREATE TEMP VIEW v_territorios AS SELECT territorio_id, nombre, zona, region, supervisor_login FROM territorios;
            CREATE TEMP VIEW v_productos AS SELECT producto_id, sku, marca, categoria FROM productos;
        """)

    # -- consultas directas (usuario de servicio) --
    def query(self, sql: str, params: dict | None = None) -> list[dict]:
        """Acepta el estilo %(nombre)s del conector de Snowflake. Las tablas del esquema DATOS se leen con las
        políticas del usuario (como en Snowflake)."""
        q = re.sub(r"%\((\w+)\)s", r":\1", sql)
        q = re.sub(r"\b\w+\.DATOS\.(VENTAS|CLIENTES|CUOTAS|SELL_OUT|TERRITORIOS|PRODUCTOS)\b", lambda m: "v_" + m.group(1).lower(), q, flags=re.I)
        q = re.sub(r"\bIFF\(", "IIF(", q, flags=re.I)
        return [dict(r) for r in self.db.execute(q, params or {}).fetchall()]

    # -- Cortex Agent simulado --
    def _month(self, offset: int) -> tuple[str, str]:
        first = self.as_of.replace(day=1)
        for _ in range(-offset):
            first = (first - timedelta(days=1)).replace(day=1)
        nxt = (first + timedelta(days=32)).replace(day=1)
        return first.isoformat(), nxt.isoformat()

    def _analyst(self, question: str) -> tuple[str, str, dict] | None:
        q = _norm(question)
        last = "mes pasado" in q or "mes anterior" in q
        m0, m1 = self._month(-1 if last else 0)
        week = self.as_of - timedelta(days=self.as_of.weekday() + 7)
        if "canal" in q and ("venta" in q or "vend" in q):
            return ("venta_neta_canal", "SELECT c.canal, ROUND(SUM(v.venta_neta), 2) AS venta_neta_total FROM v_ventas v JOIN v_clientes c "
                    "ON v.cliente_id = c.cliente_id WHERE v.fecha >= :m0 AND v.fecha < :m1 GROUP BY c.canal ORDER BY venta_neta_total DESC", {"m0": m0, "m1": m1})
        if "cuota" in q or "cumplimiento" in q:
            return ("cumplimiento", "WITH v AS (SELECT territorio_id, SUM(cajas) AS cajas FROM v_ventas WHERE fecha >= :m0 AND fecha < :m1 GROUP BY territorio_id), "
                    "q AS (SELECT territorio_id, SUM(cuota_cajas) AS cuota FROM v_cuotas WHERE mes = :m0 GROUP BY territorio_id) "
                    "SELECT t.nombre AS territorio, q.cuota AS cuota_cajas, COALESCE(v.cajas, 0) AS cajas_vendidas, "
                    "ROUND(100.0 * COALESCE(v.cajas, 0) / q.cuota, 1) AS cumplimiento_pct FROM q JOIN v_territorios t ON q.territorio_id = t.territorio_id "
                    "LEFT JOIN v ON v.territorio_id = q.territorio_id ORDER BY cumplimiento_pct", {"m0": m0, "m1": m1})
        if ("bajaron" in q or "caida" in q or "cayeron" in q) and ("cliente" in q or "volumen" in q):
            return ("caida", "WITH a AS (SELECT cliente_id, SUM(IIF(fecha > :c, cajas, 0)) AS actual, SUM(IIF(fecha <= :c, cajas, 0)) AS anterior "
                    "FROM v_ventas WHERE fecha > :p AND fecha <= :u GROUP BY cliente_id) SELECT c.nombre AS cliente, c.canal, a.anterior AS cajas_4_semanas_previas, "
                    "a.actual AS cajas_ultimas_4_semanas, ROUND(100.0 * (a.actual - a.anterior) / a.anterior, 1) AS variacion_pct FROM a "
                    "JOIN v_clientes c ON a.cliente_id = c.cliente_id WHERE a.anterior > 0 ORDER BY variacion_pct LIMIT 5",
                    {"u": week.isoformat(), "c": (week - timedelta(weeks=4)).isoformat(), "p": (week - timedelta(weeks=8)).isoformat()})
        if "marca" in q:
            return ("marcas", "SELECT p.marca, ROUND(SUM(v.venta_neta), 2) AS venta_neta_total, SUM(v.cajas) AS cajas_total FROM v_ventas v "
                    "JOIN v_productos p ON v.producto_id = p.producto_id WHERE v.fecha >= :m0 AND v.fecha < :m1 GROUP BY p.marca ORDER BY venta_neta_total DESC",
                    {"m0": m0, "m1": m1})
        if "sell" in q:
            return ("sell_out", "SELECT c.nombre AS distribuidor, SUM(s.cajas_sell_out) AS sell_out_cajas FROM v_sell_out s JOIN v_clientes c "
                    "ON s.distribuidor_id = c.cliente_id WHERE s.semana >= :m0 AND s.semana < :m1 GROUP BY c.nombre ORDER BY sell_out_cajas DESC", {"m0": m0, "m1": m1})
        if "margen" in q:
            return ("margen", "SELECT t.zona, ROUND(SUM(v.venta_neta), 2) AS venta_neta_total, ROUND(SUM(v.venta_neta) - SUM(v.costo), 2) AS margen_bruto "
                    "FROM v_ventas v JOIN v_territorios t ON v.territorio_id = t.territorio_id WHERE v.fecha >= :m0 AND v.fecha < :m1 GROUP BY t.zona ORDER BY t.zona",
                    {"m0": m0, "m1": m1})
        if "venta neta" in q or "cuanto vendimos" in q or "cuanto vendi" in q:
            return ("venta_total", "SELECT ROUND(SUM(venta_neta), 2) AS venta_neta_total, SUM(cajas) AS cajas_total FROM v_ventas WHERE fecha >= :m0 AND fecha < :m1",
                    {"m0": m0, "m1": m1})
        return None

    def _search(self, question: str) -> list[dict]:
        q = set(re.findall(r"\w{5,}", _norm(question)))
        hits = []
        for path in sorted((self.root / "docs").glob("*.md")):
            text = path.read_text(encoding="utf-8")
            title = text.splitlines()[0].lstrip("# ").strip()
            for para in re.split(r"\n(?=#|- )", text):
                score = len(q & set(re.findall(r"\w{5,}", _norm(para))))
                if score >= 2:
                    hits.append((score, {"doc_id": path.stem, "doc_title": title, "text": para.strip(), "relative_path": f"docs/{path.name}"}))
        return [h for _, h in sorted(hits, key=lambda x: -x[0])[:3]]

    @staticmethod
    def _fmt(v) -> str:
        if isinstance(v, float):
            return f"{v:,.1f}" if abs(v - round(v)) > 1e-9 and abs(v) < 1000 and round(v, 1) == round(v, 2) else (f"{v:,.2f}" if abs(v - round(v)) > 1e-9 else f"{int(round(v)):,}")
        return str(v)

    def _text(self, intent: str, rows: list[dict]) -> str:
        if not rows or all(v is None for v in rows[0].values()):
            return "No hay datos para su acceso en ese periodo."
        if intent == "venta_total":
            r = rows[0]
            if r["venta_neta_total"] is None:
                return "No hay ventas registradas para su acceso en ese periodo."
            # Error del modelo simulado: una comparación que no está en los resultados
            return f"La venta neta fue USD {self._fmt(r['venta_neta_total'])} ({self._fmt(r['cajas_total'])} cajas), un 12.3 % más que el mes anterior."
        if intent == "margen" and all(r["margen_bruto"] is None for r in rows):
            return "La venta neta por zona está en la tabla; el margen no está disponible para su rol."
        cols = list(rows[0].keys())
        lines = [", ".join(f"{c.replace('_', ' ')}: {self._fmt(r[c])}" for c in cols) for r in rows[:6]]
        return "Resultados:\n- " + "\n- ".join(lines)

    def agent_run(self, agent: str, question: str) -> dict:
        _check_agent(agent)
        content: list[dict] = []
        hit = self._analyst(question)
        text, annotations = "", []
        if hit:
            intent, sql, params = hit
            rows = [dict(r) for r in self.db.execute(sql, params).fetchall()]
            cols = list(rows[0].keys()) if rows else re.findall(r"AS (\w+)", sql)
            qid = str(uuid.uuid4())
            rs = {"resultSetMetaData": {"numRows": len(rows), "format": "jsonv2",
                                        "rowType": [{"name": c.upper(), "type": "fixed" if rows and isinstance(rows[0][c], float) else "text"} for c in cols]},
                  "data": [[None if r[c] is None else (repr(r[c]) if isinstance(r[c], float) else str(r[c])) for c in cols] for r in rows]}
            content += [{"type": "tool_use", "tool_use": {"tool_use_id": "t1", "type": "cortex_analyst_text_to_sql", "name": "VentasAnalyst", "input": {"query": question}}},
                        {"type": "tool_result", "tool_result": {"tool_use_id": "t1", "type": "cortex_analyst_text_to_sql", "name": "VentasAnalyst", "status": "success",
                                                                "content": [{"type": "json", "json": {"sql": sql, "query_id": qid, "result_set": rs}}]}},
                        {"type": "table", "table": {"tool_use_id": "t1", "query_id": qid, "result_set": rs, "title": intent.replace("_", " ")}}]
            text = self._text(intent, rows)
        else:
            hits = self._search(question)
            if hits:
                content.append({"type": "tool_use", "tool_use": {"tool_use_id": "t2", "type": "cortex_search", "name": "PoliticasSearch", "input": {"query": question}}})
                text = " ".join(h["text"].lstrip("- ").replace("\n", " ") for h in hits[:2])
                annotations = [{"type": "cortex_search_citation", **h} for h in hits]
            else:
                text = "No encuentro esa información en los datos de ventas ni en los documentos comerciales."
        content.append({"type": "text", "text": text, "annotations": annotations})
        return {"role": "assistant", "content": content, "warnings": [], "status": "completed",
                "metadata": {"run_id": str(uuid.uuid4()), "user": self.user, "role": self.role}}
