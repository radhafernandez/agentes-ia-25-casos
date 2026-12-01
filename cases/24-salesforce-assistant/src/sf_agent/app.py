"""Definición del caso 24.

Dos identidades hacia Salesforce:
  - Cada vendedor o gerente, con su token OAuth (gateway, serve.py): brief de cuenta, actualización tras una llamada,
    confirmación de propuestas, preguntas del pipeline. Salesforce aplica sus permisos y reglas de compartición.
  - Usuario de integración de solo lectura (runtime del agente, tareas programadas): higiene semanal del pipeline y
    reporte mensual. No escribe.

Política de escritura: el asistente propone (campo, valor actual, valor nuevo, evidencia literal) y el vendedor
confirma desde la tarjeta; la confirmación no es una herramienta del modelo. La escritura usa If-Unmodified-Since:
si el registro cambió, la propuesta se descarta.

Almacenamiento:
  sf/config/sales.yaml        metodología, campos editables y críticos, reglas de higiene, consultas permitidas
  sf/proposals/<id>.json      propuestas y su resultado
  sf/hygiene/<fecha>/         reportes por gerente
  sf/tokens/                  refresh tokens cifrados (solo el gateway los descifra)
  sf/audit/<fecha>/           propuestas, confirmaciones, rechazos y conflictos
  sf/reports/<mes>.json       indicadores
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import UTC, date, datetime, timedelta

import yaml

from agentkit import prompts
from agentkit.citations import numbers_in
from agentkit.config import get_settings
from agentkit.guardrails import injection_signals, wrap_untrusted
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import cards, methodology, salesforce
from .schemas import Answer, Brief, CallUpdate, QueryPlan

AGENT_NAME = "salesforce-assistant"
DESCRIPTION = "Higiene del pipeline de Salesforce y propuestas confirmadas por el vendedor con evidencia literal."
APPROVAL_REQUIRED: set[str] = set()  # escribir en Salesforce lo confirma el vendedor desde el gateway, con su identidad
INSTRUCTIONS = prompts.load(__file__, "chat")
JSON = "application/json"
OPP_FIELDS = ["Id", "Name", "AccountId", "Account.Name", "OwnerId", "Owner.Name", "StageName", "Amount", "CloseDate", "NextStep",
              "ForecastCategoryName", "LastActivityDate", "LastModifiedDate", "Metrics__c", "Economic_Buyer__c", "Decision_Criteria__c",
              "Decision_Process__c", "Identified_Pain__c", "Champion__c"]
_session: dict = {"user": "desconocido"}


def _now() -> datetime:
    return datetime.now(UTC)


def _get(store: BlobStore, key: str, default=None):
    try:
        return json.loads(store.get(key))
    except Exception:
        return default


def _put(store: BlobStore, key: str, obj) -> str:
    return store.put(key, json.dumps(obj, ensure_ascii=False, indent=2, default=str).encode(), JSON)


def _cfg(store: BlobStore) -> dict:
    return yaml.safe_load(store.get("sf/config/sales.yaml"))


def _today(sf) -> date:
    return getattr(sf, "today", None) or date.today()


def _audit(store: BlobStore, event: str, who: str, **extra) -> None:
    now = _now()
    _put(store, f"sf/audit/{now:%Y-%m-%d}/{now:%H%M%S%f}-{event}.json", {"event": event, "by": who, "at": now.isoformat(), **extra})


def vtt_to_text(raw: str) -> str:
    """Transcripción WebVTT (Teams, Zoom) a texto "Nombre: frase"."""
    if not raw.lstrip().startswith("WEBVTT"):
        return raw
    out = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith(("WEBVTT", "NOTE")) or "-->" in line or line.isdigit():
            continue
        m = re.match(r"^<v ([^>]+)>(.*?)(</v>)?$", line)
        out.append(f"{m.group(1).strip()}: {m.group(2).strip()}" if m else line)
    return "\n".join(out)


def _roles(sf, opp_id: str) -> list[str]:
    rows = sf.select({"object": "OpportunityContactRole", "fields": ["OpportunityId", "Role"], "where": [{"field": "OpportunityId", "op": "=", "value": opp_id}]})
    return [r["Role"] for r in rows if r.get("Role")]


# ------------------------------------------------------------------ brief de cuenta (solo lectura, como el usuario)
def brief(account_id: str, sf, store: BlobStore | None = None, llm=None) -> dict:
    store, llm = store or get_store(), llm or get_provider()
    s = get_settings()
    salesforce.valid_id(account_id)
    acc = sf.get("Account", account_id, ["Id", "Name", "Industry", "BillingCity", "BillingCountry", "OwnerId"])
    since = (_today(sf) - timedelta(days=90)).isoformat()
    bundle = {
        "cuenta": acc,
        "oportunidades_abiertas": sf.select({"object": "Opportunity", "fields": OPP_FIELDS, "where": [{"field": "AccountId", "op": "=", "value": account_id},
                                                                                                    {"field": "IsClosed", "op": "=", "value": False}], "limit": 50}),
        "contactos": sf.select({"object": "Contact", "fields": ["Id", "Name", "Title"], "where": [{"field": "AccountId", "op": "=", "value": account_id}], "limit": 50}),
        "actividad_90_dias": sf.select({"object": "Task", "fields": ["Id", "Subject", "ActivityDate", "Status", "Description", "WhatId"],
                                        "where": [{"field": "AccountId", "op": "=", "value": account_id}, {"field": "ActivityDate", "op": ">=", "value": since}],
                                        "order_by": [{"field": "ActivityDate", "dir": "DESC"}], "limit": 30}),
        "casos_abiertos": sf.select({"object": "Case", "fields": ["Id", "Subject", "Status", "Priority", "CreatedDate"],
                                     "where": [{"field": "AccountId", "op": "=", "value": account_id}, {"field": "Status", "op": "!=", "value": "Cerrado"}], "limit": 20}),
    }
    opp_ids = [o["Id"] for o in bundle["oportunidades_abiertas"]]
    bundle["roles_de_contacto"] = sf.select({"object": "OpportunityContactRole", "fields": ["OpportunityId", "ContactId", "Role"],
                                             "where": [{"field": "OpportunityId", "op": "IN", "value": opp_ids}]}) if opp_ids else []
    ids = {r["Id"] for v in bundle.values() for r in (v if isinstance(v, list) else [v]) if isinstance(r, dict) and r.get("Id")}
    backed = numbers_in(json.dumps(bundle, ensure_ascii=False))
    user = wrap_untrusted(json.dumps(bundle, ensure_ascii=False, default=str), "salesforce")
    issues: list[str] = []
    for attempt in (1, 2):
        prompt = user if attempt == 1 else user + "\n\nCORRIGE ESTOS PROBLEMAS:\n- " + "\n- ".join(issues)
        b = llm.generate_json(prompts.load(__file__, "brief"), prompt, Brief, model_id=s.model_id, max_tokens=2500).model_dump()
        issues = []
        for sec in b["sections"]:
            for it in sec["items"]:
                if not it["records"] or set(it["records"]) - ids:
                    issues.append(f"«{it['text'][:60]}»: registros inexistentes o sin registro de respaldo")
                if extra := numbers_in(it["text"]) - backed:
                    issues.append(f"«{it['text'][:60]}»: cifras que no están en Salesforce: {', '.join(sorted(extra))}")
        if extra := numbers_in(b["summary"]) - backed:
            issues.append(f"resumen: cifras que no están en Salesforce: {', '.join(sorted(extra))}")
        if not issues:
            break
    for sec in b["sections"]:  # lo que siga sin respaldo no se muestra
        sec["items"] = [it for it in sec["items"] if it["records"] and not set(it["records"]) - ids and not numbers_in(it["text"]) - backed]
    return {"account": acc["Name"], "brief": b, "dropped_issues": issues, "generated_at": _now().isoformat()}


# ------------------------------------------------------------------ actualización tras una llamada (propuesta)
def post_call(opportunity_id: str, notes: str, sf, me: dict, store: BlobStore | None = None, llm=None) -> dict:
    """me: {"oid": usuario de Entra ID, "sf_user_id": usuario de Salesforce, "name": ...}."""
    store, llm = store or get_store(), llm or get_provider()
    s, cfg = get_settings(), _cfg(store)
    salesforce.valid_id(opportunity_id)
    text = vtt_to_text(notes)[:30000]
    opp = sf.get("Opportunity", opportunity_id, OPP_FIELDS)
    roles = _roles(sf, opportunity_id)
    today = _today(sf)
    stages = [st["name"] for st in cfg["stages"]]
    user = (f"Hoy es {today.isoformat()}. Etapas: {stages}. Categorías de pronóstico: {cfg['forecast_categories']}.\n"
            f"Campos que puede proponer: {json.dumps({k: methodology.LABELS.get(k, k) for k in cfg['editable']}, ensure_ascii=False)}\n"
            f"Oportunidad actual: {json.dumps(opp, ensure_ascii=False, default=str)}\nRoles de contacto: {roles}\n\n"
            + wrap_untrusted(text, "nota_de_llamada"))
    upd = llm.generate_json(prompts.load(__file__, "post_call"), user, CallUpdate, model_id=s.fast_model_id, max_tokens=2500).model_dump()
    changes, rejected = methodology.validate(upd["changes"], opp, roles, cfg, text, today)
    signals = injection_signals(text)
    if signals:  # una nota con instrucciones para el asistente no puede cambiar campos críticos: se actualizan a mano
        rejected += [{"field": c["field"], "value": c["new"], "evidence": c["evidence"],
                      "reason": "la nota contiene instrucciones dirigidas al asistente; los campos críticos se actualizan a mano"} for c in changes if c["critical"]]
        changes = [c for c in changes if not c["critical"]]
    tasks, task_rejected = [], []
    for t in upd["tasks"]:
        try:
            due = date.fromisoformat(t["due_date"])
        except ValueError:
            due = None
        if not methodology.literal(t["evidence"], text) or not due or due < today:
            task_rejected.append({**t, "reason": "sin evidencia literal o fecha inválida"})
        else:
            tasks.append({"subject": t["subject"][:255], "due_date": due.isoformat(), "evidence": t["evidence"]})
    follow_issues = []
    if extra := numbers_in(upd["follow_up_body"] + " " + upd["follow_up_subject"]) - numbers_in(text):
        follow_issues.append(f"el borrador menciona cifras que no están en la nota: {', '.join(sorted(extra))}")
    auto = [c for c in changes if c["field"] in cfg.get("auto_apply", []) and not c["critical"]]
    pid = f"p-{_now():%Y%m%d%H%M%S}-{uuid.uuid4().hex[:6]}"
    prop = {"id": pid, "opportunity_id": opportunity_id, "opportunity": opp["Name"], "last_modified": opp["LastModifiedDate"],
            "owner_oid": me["oid"], "sf_user_id": me["sf_user_id"], "created_at": _now().isoformat(),
            "expires_at": (_now() + timedelta(hours=cfg["proposal_ttl_hours"])).isoformat(), "status": "pendiente",
            "summary": upd["summary"], "changes": [c for c in changes if c not in auto], "auto_applied": [], "rejected": rejected + task_rejected,
            "tasks": tasks, "follow_up": {"subject": upd["follow_up_subject"], "body": upd["follow_up_body"], "issues": follow_issues},
            "risks": upd["risks"], "injection_signals": signals}
    if auto:
        sf.update("Opportunity", opportunity_id, {c["field"]: c["new"] for c in auto}, if_unmodified_since=opp["LastModifiedDate"])
        prop["auto_applied"] = auto
        prop["last_modified"] = sf.get("Opportunity", opportunity_id, ["LastModifiedDate"])["LastModifiedDate"]
    _put(store, f"sf/proposals/{pid}.json", prop)
    _audit(store, "propuesta", me["oid"], proposal=pid, opportunity=opportunity_id, changes=[c["field"] for c in prop["changes"]],
           rejected=[r.get("field") or r.get("subject") for r in prop["rejected"]])
    return {"proposal": prop, "card": cards.proposal_card(prop)}


def confirm(proposal_id: str, accept_fields: list[str], accept_tasks: list[int], sf, me: dict, store: BlobStore | None = None) -> dict:
    """La ejecuta el gateway cuando el vendedor pulsa Confirmar en la tarjeta (no es herramienta del modelo)."""
    store = store or get_store()
    if not re.match(r"^p-\d{14}-[0-9a-f]{6}$", proposal_id or ""):
        raise ValueError("propuesta inválida")
    prop = _get(store, f"sf/proposals/{proposal_id}.json")
    if not prop:
        raise ValueError("propuesta inexistente")
    if prop["owner_oid"] != me["oid"] or prop["sf_user_id"] != me["sf_user_id"]:
        raise PermissionError("solo quien generó la propuesta puede confirmarla")
    if prop["status"] != "pendiente":
        raise ValueError(f"la propuesta ya está {prop['status']}")
    if datetime.fromisoformat(prop["expires_at"]) < _now():
        prop["status"] = "vencida"
        _put(store, f"sf/proposals/{proposal_id}.json", prop)
        raise ValueError("la propuesta venció: genere una nueva con la nota de la llamada")
    chosen = [c for c in prop["changes"] if c["field"] in set(accept_fields)]
    tasks = [t for i, t in enumerate(prop["tasks"]) if i in set(accept_tasks)]
    try:
        if chosen:
            sf.update("Opportunity", prop["opportunity_id"], {c["field"]: c["new"] for c in chosen}, if_unmodified_since=prop["last_modified"])
    except salesforce.Conflict:
        prop["status"] = "conflicto"
        _put(store, f"sf/proposals/{proposal_id}.json", prop)
        _audit(store, "conflicto", me["oid"], proposal=proposal_id)
        raise
    created = []
    for t in tasks:
        created.append(sf.create("Task", {"WhatId": prop["opportunity_id"], "OwnerId": me["sf_user_id"], "Subject": t["subject"], "ActivityDate": t["due_date"],
                                          "Status": "Not Started", "Description": f"Creada con el asistente a partir de la llamada. Evidencia: {t['evidence']}"[:32000]}))
    prop.update(status="confirmada", confirmed_at=_now().isoformat(), applied=[c["field"] for c in chosen], tasks_created=created,
                declined=[c["field"] for c in prop["changes"] if c not in chosen])
    _put(store, f"sf/proposals/{proposal_id}.json", prop)
    _audit(store, "confirmacion", me["oid"], proposal=proposal_id, opportunity=prop["opportunity_id"],
           before={c["field"]: c["current"] for c in chosen}, after={c["field"]: c["new"] for c in chosen}, tasks=created)
    return {"proposal": proposal_id, "applied": prop["applied"], "tasks_created": created, "declined": prop["declined"]}


def reject(proposal_id: str, reason: str, me: dict, store: BlobStore | None = None) -> dict:
    store = store or get_store()
    prop = _get(store, f"sf/proposals/{proposal_id}.json") if re.match(r"^p-\d{14}-[0-9a-f]{6}$", proposal_id or "") else None
    if not prop or prop["owner_oid"] != me["oid"]:
        raise PermissionError("propuesta inexistente o de otra persona")
    if prop["status"] != "pendiente":
        raise ValueError(f"la propuesta ya está {prop['status']}")
    prop.update(status="rechazada", rejected_reason=str(reason)[:500], closed_at=_now().isoformat())
    _put(store, f"sf/proposals/{proposal_id}.json", prop)
    _audit(store, "rechazo", me["oid"], proposal=proposal_id, reason=prop["rejected_reason"])
    return {"proposal": proposal_id, "status": "rechazada"}


# ------------------------------------------------------------------ preguntas del pipeline (como el usuario)
def ask(question: str, sf, me: dict, store: BlobStore | None = None, llm=None) -> dict:
    store, llm = store or get_store(), llm or get_provider()
    s, cfg = get_settings(), _cfg(store)
    allowed = cfg["queries"]
    base = (f"Hoy es {_today(sf).isoformat()}. Objetos y campos permitidos: {json.dumps(allowed)}. Operadores: {sorted(salesforce.OPS)}. "
            f"Literales de fecha: TODAY, THIS_QUARTER, NEXT_QUARTER, THIS_MONTH, THIS_YEAR, LAST_N_DAYS:n, NEXT_N_DAYS:n. "
            f"Use el valor \"$me\" para el usuario actual (OwnerId). Máximo {cfg['max_rows']} filas.\n\nPregunta: {question[:1000]}")
    error = ""
    for _ in (1, 2):
        plan = llm.generate_json(prompts.load(__file__, "query"), base + (f"\n\nTu plan anterior falló: {error}" if error else ""), QueryPlan,
                                 model_id=s.model_id, max_tokens=800).model_dump()
        try:
            soql = salesforce.compile_soql(plan, allowed, cfg["max_rows"], me["sf_user_id"])
            rows = sf.select(plan, allowed, cfg["max_rows"], me["sf_user_id"])
            break
        except salesforce.SpecError as e:
            error = str(e)
    else:
        return {"answer": f"No pude armar una consulta permitida para esa pregunta ({error}).", "soql": None, "rows": []}
    data = wrap_untrusted(json.dumps(rows[:100], ensure_ascii=False, default=str), "salesforce")
    ans = llm.generate_json(prompts.load(__file__, "answer"), f"Pregunta: {question[:1000]}\nFilas ({len(rows)}):\n{data}", Answer,
                            model_id=s.fast_model_id, max_tokens=800).model_dump()
    ids = {r.get("Id") for r in rows}
    issues = []
    if extra := numbers_in(ans["text"]) - numbers_in(json.dumps(rows, default=str)) - numbers_in(str(len(rows))):
        issues.append(f"cifras que no están en los resultados: {', '.join(sorted(extra))}")
    if set(ans["record_ids"]) - ids:
        issues.append("registros que no están en los resultados")
    text = ans["text"] if not issues else "No puedo responder con seguridad: la respuesta no coincide con los datos. Revise las filas."
    return {"answer": text, "soql": soql, "rows": rows[:20], "row_count": len(rows), "issues": issues}


# ------------------------------------------------------------------ higiene programada (usuario de integración, solo lectura)
def salesforce_live() -> bool:
    """True con SF_LOGIN_URL. La org de ejemplo solo existe en local: en una nube, sin SF_LOGIN_URL, falla cerrado."""
    if os.environ.get("SF_LOGIN_URL"):
        return True
    if os.environ.get("AGENT_CLOUD", "local") != "local":
        raise RuntimeError("SF_LOGIN_URL es obligatorio fuera de local (la org de ejemplo no se usa en la nube)")
    return False


def integration_client(store: BlobStore):
    if salesforce_live():
        from . import oauth

        tok = oauth.integration_token()
        return salesforce.RestClient(tok["instance_url"], tok["access_token"], _cfg(store)["api_version"], read_only=True)
    return salesforce.FakeOrg(json.loads(store.get("sf/org.json")), None)


def run_hygiene(payload: dict, store: BlobStore | None = None, llm=None, sf=None) -> dict:
    store = store or get_store()
    cfg = _cfg(store)
    sf = sf or integration_client(store)
    today = _today(sf)
    opps = sf.select({"object": "Opportunity", "fields": [*OPP_FIELDS, "Owner.ManagerId"], "where": [{"field": "IsClosed", "op": "=", "value": False}],
                      "limit": 2000}, max_rows=2000)
    roles: dict[str, list[str]] = {}
    for i in range(0, len(opps), 200):
        ids = [o["Id"] for o in opps[i:i + 200]]
        for r in sf.select({"object": "OpportunityContactRole", "fields": ["OpportunityId", "Role"], "where": [{"field": "OpportunityId", "op": "IN", "value": ids}],
                            "limit": 2000}, max_rows=2000):
            roles.setdefault(r["OpportunityId"], []).append(r["Role"])
    findings = methodology.hygiene(opps, roles, cfg, today)
    by_mgr: dict[str, list[dict]] = {}
    for o in opps:
        if o["Id"] in findings:
            mgr = o.get("Owner.ManagerId") or o["OwnerId"]
            by_mgr.setdefault(mgr, []).append({"id": o["Id"], "name": o["Name"], "owner": o.get("Owner.Name"), "stage": o["StageName"], "amount": o.get("Amount"),
                                               "close_date": o.get("CloseDate"), "findings": findings[o["Id"]]})
    total = len(opps) or 1
    completeness = {f: round(100 * sum(1 for o in opps if str(o.get(f) or "").strip()) / total, 1) for f in ("NextStep", "Amount", "CloseDate", *cfg["meddicc_fields"].values())}
    for mgr, rows in by_mgr.items():
        _put(store, f"sf/hygiene/{today.isoformat()}/{mgr}.json", {"manager_id": mgr, "date": today.isoformat(), "opportunities": rows,
                                                                    "card": cards.hygiene_card(rows, today.isoformat())})
    summary = {"date": today.isoformat(), "open": len(opps), "with_findings": len(findings), "managers": len(by_mgr), "completeness_pct": completeness,
               "by_rule": {r: sum(1 for f in findings.values() for x in f if x.split(":")[0] == r) for r in
                           ("sin_proximo_paso", "cierre_vencido", "sin_actividad", "sin_monto", "commit_en_etapa_temprana", "criterios_incompletos")}}
    _put(store, f"sf/hygiene/{today.isoformat()}/resumen.json", summary)
    return summary


def hygiene_for(manager_sf_id: str, store: BlobStore | None = None) -> dict | None:
    """Último reporte de higiene de un gerente (el gateway lo pide con el usuario de Salesforce del gerente)."""
    store = store or get_store()
    salesforce.valid_id(manager_sf_id)
    keys = sorted(k for k in store.list("sf/hygiene/") if k.endswith(f"/{manager_sf_id}.json"))
    return _get(store, keys[-1]) if keys else None


def run_report(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Genera el reporte mensual de propuestas al CRM por estado y campo (por defecto, el mes que acaba de cerrar)."""
    store = store or get_store()
    # Sin mes, el que acaba de cerrar: la tarea programada corre el día 1
    month = payload.get("month") or f"{_now().replace(day=1) - timedelta(days=1):%Y-%m}"
    props = [p for k in store.list("sf/proposals/") if (p := _get(store, k)) and p["created_at"].startswith(month)]
    by_status: dict[str, int] = {}
    for p in props:
        by_status[p["status"]] = by_status.get(p["status"], 0) + 1
    proposed: dict[str, int] = {}
    accepted: dict[str, int] = {}
    minutes = []
    for p in props:
        for c in p["changes"]:
            proposed[c["field"]] = proposed.get(c["field"], 0) + 1
        for f in p.get("applied", []):
            accepted[f] = accepted.get(f, 0) + 1
        if p.get("confirmed_at"):
            minutes.append((datetime.fromisoformat(p["confirmed_at"]) - datetime.fromisoformat(p["created_at"])).total_seconds() / 60)
    hyg = sorted(k for k in store.list("sf/hygiene/") if k.endswith("resumen.json"))
    rep = {"month": month, "proposals": len(props), "by_status": by_status, "users": len({p["owner_oid"] for p in props}),
           "acceptance_by_field": {f: round(accepted.get(f, 0) / n, 2) for f, n in proposed.items()},
           "median_minutes_to_confirm": round(sorted(minutes)[len(minutes) // 2], 1) if minutes else None,
           "hygiene_latest": _get(store, hyg[-1]) if hyg else None}
    _put(store, f"sf/reports/{month}.json", rep)
    return rep


# ------------------------------------------------------------------ chat del runtime (sin datos de clientes por usuario)
def hygiene_summary() -> str:
    """Resumen de la última revisión de higiene del pipeline: hallazgos por regla y completitud de campos."""
    store = get_store()
    keys = sorted(k for k in store.list("sf/hygiene/") if k.endswith("resumen.json"))
    return json.dumps(_get(store, keys[-1]) if keys else {"mensaje": "aún no hay revisiones"}, ensure_ascii=False)


def methodology_guide(stage: str = "") -> str:
    """Criterios de salida de las etapas según la metodología configurada."""
    cfg = _cfg(get_store())
    st = [s for s in cfg["stages"] if not stage or s["name"].lower() == stage.lower()]
    return json.dumps({"metodologia": cfg.get("methodology"), "etapas": st}, ensure_ascii=False)


def monthly_report(month: str = "") -> str:
    """Indicadores del mes (AAAA-MM; "anterior": el que acaba de cerrar; vacío: el actual): propuestas, aceptación por campo y tiempo hasta confirmar."""
    if month == "anterior":
        return json.dumps(run_report({}), ensure_ascii=False)
    if month and not re.match(r"^\d{4}-\d{2}$", month):
        return "mes inválido: AAAA-MM o anterior"
    return json.dumps(run_report({"month": month or f"{_now():%Y-%m}"}), ensure_ascii=False)


def weekly_hygiene() -> str:
    """Ejecuta la revisión de higiene del pipeline con el usuario de integración de solo lectura y guarda los reportes."""
    return json.dumps(run_hygiene({}), ensure_ascii=False)


TOOLS = [hygiene_summary, methodology_guide, monthly_report, weekly_hygiene]
ADK_TOOLS = TOOLS
ACTIONS = {"hygiene": run_hygiene, "report": run_report}
# Fuera de ACTIONS y TOOLS a propósito: brief, post_call, confirm, reject y ask corren en el gateway con el token de cada usuario.


def prepare_session(payload: dict) -> None:
    _session["user"] = str(payload.get("user") or "desconocido")[:120]
