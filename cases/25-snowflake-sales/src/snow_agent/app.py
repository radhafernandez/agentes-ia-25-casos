"""Definición del caso 25.

Dos identidades hacia Snowflake:
  - Cada persona, con su token de Entra ID (gateway, serve.py): preguntas al Cortex Agent, comentarios para BI y
    compartir una respuesta verificada en un canal de Teams con confirmación. Snowflake aplica su usuario, su rol, el
    acceso por territorio y el enmascaramiento.
  - El usuario de servicio SVC_ASISTENTE_VENTAS (runtime del agente, WIF sin secretos): resumen semanal por
    supervisor, reporte de uso y consultas de BI. Ve todos los territorios; por eso el runtime solo se asigna a BI y
    operaciones comerciales, y cada supervisor recibe solo el resumen de su zona.

Almacenamiento:
  snow/config/asistente.yaml          agente, vista semántica, reglas del resumen, canales para compartir
  snow/audit/<fecha>/<id>.json        cada pregunta: usuario, SQL, filas, verificación (sin el token)
  snow/feedback/<fecha>/<id>.json     respuestas marcadas como incorrectas o correctas (insumo de consultas verificadas)
  snow/actions/<id>.json              propuestas para compartir en Teams y su resultado
  snow/weekly/<fecha>/<sha>.json      resumen por supervisor (sha256 del login) y resumen.json
  snow/reports/<mes>.json             uso, créditos, exactitud reportada
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import yaml

from agentkit import prompts
from agentkit.config import get_settings
from agentkit.guardrails import wrap_untrusted
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import answers, cards
from .schemas import WeeklyNote
from .snowflake import FakeSnowflake, ServiceSession

AGENT_NAME = "snowflake-sales"
DESCRIPTION = "Resumen semanal de cuentas con caída de volumen, uso del asistente y consultas de BI sobre Snowflake."
APPROVAL_REQUIRED: set[str] = set()  # compartir en Teams lo confirma la persona desde el gateway, con su identidad
INSTRUCTIONS = prompts.load(__file__, "chat")
JSON = "application/json"
SAMPLE = Path(__file__).resolve().parents[2] / "sample_data"
_session: dict = {"user": "desconocido"}


def _now() -> datetime:
    return datetime.now(UTC)


def _get(store: BlobStore, key: str, default=None):
    try:
        return json.loads(store.get(key))
    except Exception:
        return default


def _put(store: BlobStore, key: str, obj) -> None:
    store.put(key, json.dumps(obj, ensure_ascii=False, indent=1, default=str).encode(), JSON)


def _cfg(store: BlobStore) -> dict:
    try:
        return yaml.safe_load(store.get("snow/config/asistente.yaml"))
    except Exception as e:
        raise RuntimeError("falta snow/config/asistente.yaml (make upload-<nube>)") from e


def _audit(store: BlobStore, event: str, user: str, **data) -> None:
    now = _now()
    _put(store, f"snow/audit/{now:%Y-%m-%d}/{now:%H%M%S}-{uuid.uuid4().hex[:8]}-{event}.json", {"event": event, "user": user, "at": now.isoformat(), **data})


def _sha(login: str) -> str:
    return hashlib.sha256(login.strip().lower().encode()).hexdigest()[:32]


def snowflake_live() -> bool:
    """True con SNOWFLAKE_ACCOUNT_URL o SNOWFLAKE_ACCOUNT. La cuenta simulada solo existe en local: en una nube falla cerrado."""
    if os.environ.get("SNOWFLAKE_ACCOUNT_URL") or os.environ.get("SNOWFLAKE_ACCOUNT"):
        return True
    if os.environ.get("AGENT_CLOUD", "local") != "local":
        raise RuntimeError("SNOWFLAKE_ACCOUNT_URL y SNOWFLAKE_ACCOUNT son obligatorios fuera de local (la cuenta simulada no se usa en la nube)")
    return False


def _as_of(payload: dict) -> date:
    raw = payload.get("as_of") or os.environ.get("SNOW_AS_OF")
    return date.fromisoformat(str(raw)) if raw else _now().date()


def service_session(payload: dict | None = None):
    if snowflake_live():
        return ServiceSession(dict(os.environ))
    return FakeSnowflake(Path(os.environ.get("SNOW_SAMPLE_ROOT", SAMPLE)), None, _as_of(payload or {}))


# ---------------------------------------------------------------------------------------------------------------
# Gateway: con la identidad de cada persona


def ask(question: str, client, ident: dict, store: BlobStore | None = None) -> dict:
    """Pregunta al Cortex Agent con el cliente de la persona; devuelve respuesta, SQL, tablas, citas y verificación."""
    store = store or get_store()
    cfg = _cfg(store)
    question = (question or "").strip()
    if not question:
        raise ValueError("question vacío")
    if len(question) > int(cfg["preguntas"].get("max_chars", 1000)):
        raise ValueError("pregunta demasiado larga")
    resp = client.agent_run(cfg["snowflake"]["agent"], question)
    parsed = answers.parse(resp)
    check = answers.verify(parsed, question) if cfg["preguntas"].get("verificar_cifras", True) else {"verified": True, "unverified_numbers": []}
    rid = uuid.uuid4().hex
    record = {"request_id": rid, "user": ident["user"], "oid": ident["oid"], "at": _now().isoformat(), "question": question,
              "answer": parsed["text"], "sql": parsed["sql"], "tools": parsed["tools"], "row_counts": [t["row_count"] for t in parsed["tables"]],
              "citations": [c["doc_id"] for c in parsed["citations"]], **check, "warnings": parsed["warnings"]}
    _put(store, f"snow/requests/{rid}.json", record)
    _audit(store, "pregunta", ident["user"], request_id=rid, verified=check["verified"], tools=parsed["tools"], sql=parsed["sql"])
    out = {"request_id": rid, "answer": parsed["text"], **check, "sql": parsed["sql"], "tables": parsed["tables"], "citations": parsed["citations"],
           "chart_spec": parsed["chart_spec"], "warnings": parsed["warnings"]}
    out["card"] = cards.answer_card(out, question, cfg["acciones"].get("canales", []))
    return out


def _request(store: BlobStore, rid: str, ident: dict) -> dict:
    if not re.fullmatch(r"[0-9a-f]{32}", rid or ""):
        raise ValueError("request_id inválido")
    rec = _get(store, f"snow/requests/{rid}.json")
    if not rec:
        raise KeyError("pregunta no encontrada")
    if rec["oid"] != ident["oid"]:
        raise PermissionError("la pregunta es de otro usuario")
    return rec


def feedback(rid: str, correct: bool, comment: str, expected: str, ident: dict, store: BlobStore | None = None) -> dict:
    """La persona marca una respuesta; BI revisa las incorrectas y las convierte en consultas verificadas."""
    store = store or get_store()
    rec = _request(store, rid, ident)
    fb = {"request_id": rid, "user": ident["user"], "at": _now().isoformat(), "correct": bool(correct), "comment": comment[:1000],
          "expected": expected[:1000], "question": rec["question"], "answer": rec["answer"], "sql": rec["sql"], "verified": rec["verified"]}
    _put(store, f"snow/feedback/{_now():%Y-%m-%d}/{rid}.json", fb)
    _audit(store, "comentario", ident["user"], request_id=rid, correct=bool(correct))
    return {"ok": True}


def propose_share(rid: str, channel: str, ident: dict, store: BlobStore | None = None) -> dict:
    store = store or get_store()
    cfg = _cfg(store)
    rec = _request(store, rid, ident)
    if channel not in cfg["acciones"].get("canales", []):
        raise ValueError("canal no permitido")
    if not rec["verified"]:
        raise PermissionError("la respuesta tiene cifras sin respaldo en los resultados; no se puede compartir")
    pid = uuid.uuid4().hex
    p = {"id": pid, "status": "pendiente", "request_id": rid, "channel": channel, "oid": ident["oid"], "user": ident["user"],
         "created_at": _now().isoformat(), "expires_at": (_now() + timedelta(hours=int(cfg["acciones"].get("ttl_horas", 24)))).isoformat(),
         "message": {"question": rec["question"], "answer": rec["answer"], "sql": rec["sql"], "shared_by": ident["user"]}}
    _put(store, f"snow/actions/{pid}.json", p)
    _audit(store, "compartir_propuesto", ident["user"], proposal_id=pid, channel=channel, request_id=rid)
    return {"proposal": p, "card": cards.share_card(p)}


def _proposal(store: BlobStore, pid: str, ident: dict) -> dict:
    if not re.fullmatch(r"[0-9a-f]{32}", pid or ""):
        raise ValueError("proposal_id inválido")
    p = _get(store, f"snow/actions/{pid}.json")
    if not p:
        raise KeyError("propuesta no encontrada")
    if p["oid"] != ident["oid"]:
        raise PermissionError("la propuesta es de otro usuario")
    if p["status"] != "pendiente":
        raise ValueError(f"la propuesta ya está {p['status']}")
    if datetime.fromisoformat(p["expires_at"]) < _now():
        p["status"] = "vencida"
        _put(store, f"snow/actions/{pid}.json", p)
        raise ValueError("la propuesta venció")
    return p


def confirm_share(pid: str, ident: dict, store: BlobStore | None = None, post=None) -> dict:
    """Publica en el canal con el flujo de Teams (Workflows). La URL vive en el secreto TEAMS_WEBHOOKS del gateway."""
    store = store or get_store()
    p = _proposal(store, pid, ident)
    post = post or _post_teams
    post(p["channel"], cards.teams_message(p))
    p.update(status="publicada", confirmed_at=_now().isoformat())
    _put(store, f"snow/actions/{pid}.json", p)
    _audit(store, "compartir_publicado", ident["user"], proposal_id=pid, channel=p["channel"])
    return {"status": "publicada", "channel": p["channel"]}


def cancel_share(pid: str, ident: dict, store: BlobStore | None = None) -> dict:
    store = store or get_store()
    p = _proposal(store, pid, ident)
    p.update(status="descartada")
    _put(store, f"snow/actions/{pid}.json", p)
    _audit(store, "compartir_descartado", ident["user"], proposal_id=pid)
    return {"status": "descartada"}


def _post_teams(channel: str, payload: dict) -> None:
    import httpx

    from agentkit.secrets import get_secret

    url = get_secret("TEAMS_WEBHOOKS", key=channel)
    if not str(url).startswith("https://"):
        raise ValueError("URL de flujo de Teams inválida")
    r = httpx.post(url, json=payload, timeout=20)
    if r.status_code >= 300:
        raise RuntimeError(f"Teams respondió {r.status_code}")


def weekly_for(login: str, store: BlobStore | None = None) -> dict | None:
    store = store or get_store()
    days = sorted({k.split("/")[2] for k in store.list("snow/weekly/")}, reverse=True)
    for d in days:
        rep = _get(store, f"snow/weekly/{d}/{_sha(login)}.json")
        if rep:
            return rep
    return None


# ---------------------------------------------------------------------------------------------------------------
# Runtime: usuario de servicio (WIF)


WEEKLY_SQL = """
SELECT v.cliente_id, c.nombre AS cliente, c.canal, t.territorio_id, t.nombre AS territorio, t.zona, t.supervisor_login,
       SUM(IFF(v.fecha > %(corte)s, v.cajas, 0)) AS actual, SUM(IFF(v.fecha <= %(corte)s, v.cajas, 0)) AS anterior,
       SUM(IFF(v.fecha > %(corte)s, v.venta_neta, 0)) AS venta_actual
FROM {db}.DATOS.VENTAS v
JOIN {db}.DATOS.CLIENTES c ON v.cliente_id = c.cliente_id
JOIN {db}.DATOS.TERRITORIOS t ON v.territorio_id = t.territorio_id
WHERE v.fecha > %(desde)s AND v.fecha <= %(hasta)s
GROUP BY v.cliente_id, c.nombre, c.canal, t.territorio_id, t.nombre, t.zona, t.supervisor_login
"""


def _db(cfg: dict) -> str:
    db = cfg["snowflake"]["database"]
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", db):
        raise ValueError("database inválido")
    return db


def _note(rows: list[dict], zone: str, llm) -> tuple[dict, bool]:
    """Narrativa del supervisor; cada cifra debe estar en las filas. Un reintento; si persiste, texto determinista."""
    s = get_settings()
    allowed = {"tables": [{"rows": [[r["anterior"], r["actual"], r["variacion_pct"], r["venta_actual"]] for r in rows], "title": ""}], "citations": []}
    user = (f"Zona: {zone}. Semanas comparadas: últimas 4 contra las 4 anteriores.\n"
            + wrap_untrusted(json.dumps(rows, ensure_ascii=False, default=str), "clientes_con_caida"))
    for _attempt in range(2):
        note = llm.generate_json(prompts.load(__file__, "weekly"), user, WeeklyNote, model_id=s.fast_model_id, max_tokens=1200).model_dump()
        text = note["resumen"] + " " + " ".join(p["accion"] for p in note["prioridades"])
        bad = answers.verify({**allowed, "text": text}, "")["unverified_numbers"]
        names = {r["cliente"] for r in rows}
        if not bad and all(p["cliente"] in names for p in note["prioridades"]):
            return note, True
        user += f"\n\nCorrige: estas cifras no están en las filas: {', '.join(bad) or 'ninguna'}; usa solo clientes de la lista."
    top = rows[:3]
    return {"resumen": f"{len(rows)} clientes con caída de volumen en la zona {zone}. Mayor caída: "
                       + "; ".join(f"{r['cliente']} ({r['variacion_pct']} %)" for r in top) + ".",
            "prioridades": [{"cliente": r["cliente"], "accion": "Visitar esta semana y revisar quiebres de inventario, precio y competencia."} for r in top]}, False


def run_weekly(payload: dict, store: BlobStore | None = None, llm=None, session=None) -> dict:
    """Clientes con caída de volumen por supervisor. Las cifras las calcula SQL; el modelo solo redacta."""
    store, llm = store or get_store(), llm or get_provider()
    cfg = _cfg(store)
    rules = cfg["resumen_semanal"]
    as_of = _as_of(payload)
    weeks = int(rules.get("semanas", 4))
    last = as_of - timedelta(days=as_of.weekday() + 7)  # lunes de la última semana completa
    cut, start = last - timedelta(weeks=weeks), last - timedelta(weeks=2 * weeks)
    session = session or service_session(payload)
    rows = session.query(WEEKLY_SQL.format(db=_db(cfg)), {"corte": cut.isoformat(), "desde": start.isoformat(), "hasta": last.isoformat()})
    drops = []
    for r in rows:
        prev, cur = float(r["anterior"] or 0), float(r["actual"] or 0)
        if prev >= float(rules.get("min_cajas_anterior", 50)) and prev > 0:
            pct = round(100 * (cur - prev) / prev, 1)
            if pct <= -float(rules.get("caida_pct", 20)):
                drops.append({"cliente": r["cliente"], "canal": r["canal"], "territorio": r["territorio"], "zona": r["zona"],
                              "supervisor": str(r["supervisor_login"]).lower(), "anterior": int(prev), "actual": int(cur), "variacion_pct": pct,
                              "venta_actual": round(float(r["venta_actual"] or 0), 2)})
    drops.sort(key=lambda d: d["variacion_pct"])
    day = as_of.isoformat()
    by_sup: dict[str, list] = {}
    for d in drops:
        by_sup.setdefault(d["supervisor"], []).append(d)
    for sup in sorted({str(r["supervisor_login"]).lower() for r in rows}):
        items = by_sup.get(sup, [])
        zone = ", ".join(sorted({d["zona"] for d in items})) or "sin caídas"
        note, verified = _note(items, zone, llm) if items else ({"resumen": "Sin clientes con caída de volumen sobre el umbral esta semana.", "prioridades": []}, True)
        rep = {"supervisor": sup, "date": day, "periodo": {"anterior": [start.isoformat(), cut.isoformat()], "actual": [cut.isoformat(), last.isoformat()]},
               "reglas": rules, "clientes": items, "nota": note, "nota_verificada": verified}
        rep["card"] = cards.weekly_card(rep)
        _put(store, f"snow/weekly/{day}/{_sha(sup)}.json", rep)
    summary = {"date": day, "clientes_con_caida": len(drops), "supervisores": len({str(r['supervisor_login']).lower() for r in rows}),
               "por_zona": {z: sum(1 for d in drops if d["zona"] == z) for z in sorted({d["zona"] for d in drops})}}
    _put(store, f"snow/weekly/{day}/resumen.json", summary)
    return summary


USAGE_SQL = """
SELECT USER_NAME AS usuario, COUNT(*) AS solicitudes, SUM(TOKEN_CREDITS) AS creditos
FROM {db}.MONITOREO.USO_AGENTE WHERE START_TIME >= %(desde)s AND START_TIME < %(hasta)s GROUP BY USER_NAME
"""
WH_SQL = "SELECT SUM(CREDITS_USED) AS creditos FROM {db}.MONITOREO.CREDITOS_WAREHOUSE WHERE START_TIME >= %(desde)s AND START_TIME < %(hasta)s"


def run_usage(payload: dict, store: BlobStore | None = None, llm=None, session=None) -> dict:
    """Uso del mes: preguntas, verificación, comentarios, acciones (almacenamiento del caso) y créditos (Snowflake)."""
    store = store or get_store()
    cfg = _cfg(store)
    today = _now().date()
    month = payload.get("month") or f"{today.replace(day=1) - timedelta(days=1):%Y-%m}"  # sin mes: el que acaba de cerrar
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        raise ValueError("mes inválido: AAAA-MM")
    start = date.fromisoformat(month + "-01")
    end = (start + timedelta(days=32)).replace(day=1)
    reqs = [r for r in (_get(store, k) for k in store.list("snow/requests/")) if r and r["at"][:7] == month]
    fbs = [f for k in store.list("snow/feedback/") if k.split("/")[2][:7] == month for f in [_get(store, k)] if f]
    acts = [a for a in (_get(store, k) for k in store.list("snow/actions/")) if a and a["created_at"][:7] == month]
    rep = {"month": month, "preguntas": len(reqs), "usuarios": len({r["user"] for r in reqs}),
           "verificadas_pct": round(100 * sum(r["verified"] for r in reqs) / len(reqs), 1) if reqs else None,
           "con_analyst_pct": round(100 * sum("VentasAnalyst" in r["tools"] for r in reqs) / len(reqs), 1) if reqs else None,
           "comentarios": len(fbs), "exactitud_reportada_pct": round(100 * sum(f["correct"] for f in fbs) / len(fbs), 1) if fbs else None,
           "incorrectas_para_bi": [{"request_id": f["request_id"], "question": f["question"]} for f in fbs if not f["correct"]][:50],
           "compartidas": sum(a["status"] == "publicada" for a in acts)}
    if snowflake_live() or session is not None:
        s = session or service_session(payload)
        params = {"desde": start.isoformat(), "hasta": end.isoformat()}
        rows = s.query(USAGE_SQL.format(db=_db(cfg)), params)
        wh = s.query(WH_SQL.format(db=_db(cfg)), params)
        rep["creditos_agente"] = round(sum(float(r["creditos"] or 0) for r in rows), 4)
        rep["creditos_warehouse"] = round(float((wh[0]["creditos"] if wh else 0) or 0), 4)
        rep["solicitudes_snowflake"] = sum(int(r["solicitudes"]) for r in rows)
        rep["creditos_por_pregunta"] = round((rep["creditos_agente"] + rep["creditos_warehouse"]) / rep["solicitudes_snowflake"], 4) if rep["solicitudes_snowflake"] else None
    _put(store, f"snow/reports/{month}.json", rep)
    return rep


# ---------------------------------------------------------------------------------------------------------------
# Herramientas del agente del runtime (BI y operaciones comerciales)


def weekly_summary(zona: str = "") -> str:
    """Último resumen semanal de clientes con caída de volumen. zona: Metro, Norte, Este o vacío para todas."""
    store = get_store()
    days = sorted({k.split("/")[2] for k in store.list("snow/weekly/")}, reverse=True)
    if not days:
        return "aún no hay resúmenes semanales"
    reps = [r for k in store.list(f"snow/weekly/{days[0]}/") if not k.endswith("resumen.json") for r in [_get(store, k)] if r]
    items = [c for r in reps for c in r["clientes"] if not zona or c["zona"].lower() == zona.lower()]
    return json.dumps({"date": days[0], "clientes": items}, ensure_ascii=False)


def usage_report(month: str = "") -> str:
    """Reporte de uso del asistente (AAAA-MM; "anterior": el que acaba de cerrar; vacío: el actual)."""
    if month == "anterior":
        return json.dumps(run_usage({}), ensure_ascii=False)
    if month and not re.fullmatch(r"\d{4}-\d{2}", month):
        return "mes inválido: AAAA-MM o anterior"
    return json.dumps(run_usage({"month": month or f"{_now():%Y-%m}"}), ensure_ascii=False)


def semantic_guide() -> str:
    """Métricas oficiales, sinónimos y consultas verificadas de la vista semántica de ventas."""
    path = prompts.prompts_dir(__file__).parent / "snowflake/semantica/ventas.yaml"  # junto a prompts/ en el repo, la imagen y el paquete
    spec = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    return json.dumps({"metricas": [{"tabla": t["name"], "metrica": m["name"], "descripcion": m.get("description", ""), "sinonimos": m.get("synonyms", [])}
                                    for t in spec.get("tables", []) for m in t.get("metrics", [])],
                       "consultas_verificadas": [q["question"] for q in spec.get("verified_queries", [])]}, ensure_ascii=False)


def bi_query(pregunta: str) -> str:
    """Pregunta al Cortex Agent como usuario de servicio (todos los territorios) y verifica las cifras. Solo BI."""
    store = get_store()
    cfg = _cfg(store)
    parsed = answers.parse(service_session().agent_run(cfg["snowflake"]["agent"], pregunta[:1000]))
    check = answers.verify(parsed, pregunta)
    _audit(store, "consulta_bi", _session["user"], question=pregunta[:1000], sql=parsed["sql"], **check)
    return json.dumps({"respuesta": parsed["text"], **check, "sql": parsed["sql"], "tablas": parsed["tables"][:3]}, ensure_ascii=False, default=str)


def weekly_run(as_of: str = "") -> str:
    """Genera el resumen semanal ahora (as_of AAAA-MM-DD; vacío: hoy)."""
    return json.dumps(run_weekly({"as_of": as_of} if as_of else {}), ensure_ascii=False)


TOOLS = [bi_query, semantic_guide, usage_report, weekly_run, weekly_summary]
ADK_TOOLS = TOOLS
ACTIONS = {"weekly": run_weekly, "usage": run_usage}
# Fuera de ACTIONS y TOOLS a propósito: ask, feedback y compartir corren en el gateway con el token de cada persona.


def prepare_session(payload: dict) -> None:
    _session["user"] = str(payload.get("user") or "desconocido")[:120]
