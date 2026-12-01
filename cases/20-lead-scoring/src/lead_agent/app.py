"""Definición del caso 20 para los runtimes.

Almacenamiento:
  leads/config/routing.yaml, crm.yaml        reglas de asignación y mapeo del CRM (versionados, los aprueba ventas)
  leads/history/*.csv                        historial exportado del CRM con resultado (entrenamiento)
  leads/inbox/<id>.json                      leads del CRM local de ejemplo (con CRM real se leen por API)
  leads/firmographics.json                   fuente firmográfica local (ENRICHMENT_PROVIDER=local)
  leads/models/current.json                  modelo vigente (JSON, sin pickle); history/<versión>.json
  leads/models/candidates/<versión>/         model.json, ficha.xlsx, aprobacion.json
  leads/scored/<id>.json                     variables en el momento de puntuar, puntuación, factores, ruta, borrador
  leads/outcomes/<id>.json                   resultado y observaciones del vendedor (reentrenamiento)
  leads/reports/<fecha>/                     monitoreo: deriva, calibración, A/B y rendimiento por fuente
  leads/state/                               cursor del CRM y carga por vendedor
  leads/audit/<fecha>/                       quién puntuó, entrenó, publicó, registró u olvidó
El modelo de lenguaje extrae señales y redacta; la probabilidad, el decil y la asignación los calcula el código.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
from datetime import UTC, datetime, timedelta

import yaml

from agentkit import prompts
from agentkit.config import get_settings
from agentkit.hitl import ApprovalRequest
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import enrich, features, model, narrate, routing, signals
from .crm import get_crm
from .render import model_card, performance

AGENT_NAME = "lead-agent"
DESCRIPTION = "Puntúa leads con un modelo predictivo calibrado, explica la puntuación, propone el dueño y un primer mensaje."
APPROVAL_REQUIRED: set[str] = set()  # publicar un modelo no es una herramienta del agente: scripts/promote_model.py
INSTRUCTIONS = prompts.load(__file__, "chat")
OUTCOMES = {"convertido": 1, "no_convertido": 0, "descalificado": 0}
_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_VER = re.compile(r"^\d{8}T\d{6}$")
_session: dict = {"user": "desconocido"}
JSON = "application/json"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _id(v: str, what: str = "lead") -> str:
    if not _ID.match(str(v or "")):
        raise ValueError(f"identificador de {what} inválido")
    return str(v)


def _now() -> datetime:
    return datetime.now(UTC)


def _put(store, key, obj):
    return store.put(key, json.dumps(obj, ensure_ascii=False, indent=2, default=str).encode(), JSON)


def _get(store, key, default=None):
    try:
        return json.loads(store.get(key))
    except Exception:
        return default


def _audit(store, event, user=None, **data):
    ts = f"{_now():%Y%m%dT%H%M%S%fZ}"
    _put(store, f"leads/audit/{ts[:8]}/{ts}-{event}.json", {"event": event, "ts": ts, "user": user or _session["user"], **data})


def _crm_cfg(store) -> dict:
    return yaml.safe_load(store.get("leads/config/crm.yaml"))


def _model(store) -> dict:
    m = _get(store, "leads/models/current.json")
    if not m:
        raise ValueError("no hay modelo vigente: ejecute la acción train y que el dueño del modelo publique el candidato con scripts/promote_model.py")
    return m


def _alert(text: str, data: dict) -> bool:
    url = os.environ.get("ALERT_WEBHOOK_URL")
    if not url:
        return False
    try:
        import httpx

        httpx.post(url, json={"text": text, "data": data}, timeout=10).raise_for_status()
        return True
    except Exception:
        return False


# ------------------------------------------------------------------ puntuar
def run_score_lead(payload: dict, store: BlobStore | None = None, llm=None, crm_client=None) -> dict:
    store = store or get_store()
    cfg = _crm_cfg(store)
    crm = get_crm(cfg, store, crm_client)
    lead = payload.get("lead") or crm.get_lead(_id(payload["lead_id"]))
    lead_id = _id(lead["lead_id"])
    user = payload.get("user") or _session["user"]
    if lead.get("opt_out"):
        _put(store, f"leads/scored/{lead_id}.json", {"lead_id": lead_id, "status": "excluido_opt_out", "scored_at": _now().isoformat()})
        _audit(store, "puntuar", user, lead_id=lead_id, result="opt_out")
        return {"lead_id": lead_id, "status": "excluido_opt_out", "reason": "el prospecto pidió no ser contactado: no se procesa"}
    m = _model(store)
    rules = routing.load_rules(store)
    llm = llm or get_provider()
    fast = get_settings().fast_model_id
    firmo, enrich_note = enrich.enrich(lead, store, set(rules.get("free_email_domains", [])))
    sig, issues = signals.extract(lead, llm, fast)
    row = features.from_lead(lead, firmo, sig)
    sc = model.score(m, row)
    factors = model.top_factors(sc["contributions"], row)
    control = routing.in_control_group(lead_id, int(rules.get("control_group_pct", 0)))
    route = routing.assign(rules, row, None if control else sc["decile"], store, commit=True)
    consent_contact = bool((lead.get("consent") or {}).get("contact"))
    allow_msg = consent_contact and not control and route["rep"] is not None
    expl, msg, n_issues = narrate.write(lead, firmo, sig, sc, factors, route["rep"], allow_msg, llm, fast)
    issues += n_issues
    if not consent_contact:
        issues.append("sin consentimiento de contacto: sin borrador de mensaje")
    rec = {"lead_id": lead_id, "status": "grupo_control" if control else "puntuado", "scored_at": _now().isoformat(),
           "model_version": m["version"], "features": row, "probability": round(sc["probability"], 4), "score": sc["score"],
           "decile": sc["decile"], "factors": factors, "signals": sig, "control_group": control, "route": route,
           "enrichment": enrich_note, "company": (firmo or {}).get("company", ""), "explanation": expl, "first_message": msg,
           "issues": issues, "routing_version": rules.get("version")}
    _put(store, f"leads/scored/{lead_id}.json", rec)
    if cfg.get("write_back", True):
        if control:  # el vendedor trabaja como siempre: no ve puntuación ni borrador
            values = {"control_group": True, "model_version": m["version"]}
        else:
            values = {"score": sc["score"], "decile": sc["decile"], "explanation": expl, "first_message": msg,
                      "suggested_owner": (route["rep"] or {}).get("name", "sin capacidad"), "model_version": m["version"], "control_group": False}
        owner = route.get("crm_user_id") if cfg.get("assign_owner") and route["rep"] else None
        crm.update(lead_id, values, owner)
    _audit(store, "puntuar", user, lead_id=lead_id, model=m["version"], decile=sc["decile"], control=control)
    if route["rep"] is None:
        _alert(f"Lead {lead_id} sin vendedor con capacidad en {route['team']}", {"lead_id": lead_id, "team": route["team"]})
    out = {k: rec[k] for k in ("lead_id", "status", "score", "decile", "factors", "explanation", "first_message", "issues", "model_version")}
    out["route"] = {"team": route["team"], "rule": route["rule"], "rep": (route["rep"] or {}).get("name")}
    if control:
        out.update(score=None, decile=None, explanation="grupo de control: atención estándar sin puntuación visible")
    return out


def run_score_pending(payload: dict, store: BlobStore | None = None, llm=None, crm_client=None) -> dict:
    """Lee del CRM los leads creados desde el último cursor y puntúa los que falten (idempotente)."""
    store = store or get_store()
    crm = get_crm(_crm_cfg(store), store, crm_client)
    state = _get(store, "leads/state/cursor.json", {})
    started = _now()
    since = state.get("since") or (started - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    done, errors, skipped = [], {}, 0
    for lead_id in crm.list_new(since):
        if _get(store, f"leads/scored/{lead_id}.json"):
            skipped += 1
            continue
        try:
            done.append(run_score_lead({"lead_id": lead_id, "user": "programado"}, store, llm, crm_client)["lead_id"])
        except Exception as e:
            errors[lead_id] = f"{type(e).__name__}: {e}"[:300]
    # 5 minutos de solape por relojes desfasados; los ya puntuados se omiten
    _put(store, "leads/state/cursor.json", {"since": (started - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")})
    if errors:
        _alert(f"{len(errors)} leads sin puntuar", errors)
    return {"scored": done, "skipped": skipped, "errors": errors}


# ------------------------------------------------------------------ modelo
def _training_rows(store) -> list[dict]:
    rows = []
    for k in sorted(store.list("leads/history/")):
        if k.endswith(".csv"):
            rows += list(csv.DictReader(io.StringIO(store.get(k).decode("utf-8-sig"))))
    for k in store.list("leads/outcomes/"):  # leads puntuados con resultado: variables del momento de puntuar (sin fuga)
        o = _get(store, k)
        s = _get(store, f"leads/scored/{o['lead_id']}.json") if o else None
        if s and s.get("features") and o.get("outcome") in OUTCOMES:
            rows.append({**s["features"], "lead_id": o["lead_id"], "created_at": s["scored_at"], "converted": OUTCOMES[o["outcome"]]})
    return sorted(rows, key=lambda r: r["created_at"])


def run_train(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Entrena un modelo candidato, lo valida contra la compuerta (AUC, lift y calibración) y deja su ficha para el dueño del modelo."""
    store = store or get_store()
    current = _get(store, "leads/models/current.json")
    m = model.train(_training_rows(store), int(payload.get("valid_months", 3)), float(payload.get("C", 1.0)), current, payload.get("policy"))
    base = f"leads/models/candidates/{m['version']}"
    _put(store, f"{base}/model.json", m)
    card = store.put(f"{base}/ficha.xlsx", model_card(m), XLSX)
    flags = m["gate"]["reasons"] + m["gate"]["segment_flags"]
    summary = (f"Modelo {m['version']}: AUC {m['validation']['auc']}, lift {m['validation']['lift_top_decile']}, ECE {m['validation']['ece']}. "
               + ("Compuerta aprobada." if m["gate"]["passed"] else "Compuerta rechazada."))
    store.put(f"{base}/aprobacion.json", ApprovalRequest(case="20-lead-scoring", artifact_uri=card, approver_role="duenio_del_modelo",
                                                         summary=summary, risk_flags=flags).model_dump_json(indent=2).encode(), JSON)
    _audit(store, "entrenar", payload.get("user"), version=m["version"], gate=m["gate"])
    if not m["gate"]["passed"]:
        _alert(f"Modelo candidato {m['version']} no pasó la compuerta", m["gate"])
    return {"version": m["version"], "validation": {k: m["validation"][k] for k in ("auc", "lift_top_decile", "brier", "ece", "n")},
            "gate": m["gate"], "model_card": card, "current": (current or {}).get("version")}


def run_promote_model(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Publica un candidato: exige compuerta aprobada, aprobador y, si hay alertas de segmento, una justificación.

    No está en ACTIONS ni en TOOLS: el agente (y por tanto el modelo de lenguaje) no puede publicar modelos. La ejecuta
    el dueño del modelo con su propia identidad (scripts/promote_model.py), que es la única con escritura en
    leads/models/current.json además del runtime.
    """
    store = store or get_store()
    version = payload.get("version", "")
    if not _VER.match(version):
        raise ValueError("versión inválida")
    approver = (payload.get("approver") or "").strip()
    if not approver:
        raise PermissionError("publicar un modelo requiere el nombre del aprobador")
    m = _get(store, f"leads/models/candidates/{version}/model.json")
    if not m:
        raise FileNotFoundError("candidato no encontrado")
    if not m["gate"]["passed"]:
        raise PermissionError("el candidato no pasó la compuerta: " + "; ".join(m["gate"]["reasons"]))
    justification = (payload.get("justification") or "").strip()
    if m["gate"]["needs_justification"] and len(justification) < 20:
        raise PermissionError("hay segmentos con diferencias de calibración: escriba la justificación comercial (20 caracteres o más)")
    m["approval"] = {"approver": approver, "at": _now().isoformat(), "justification": justification}
    _put(store, f"leads/models/history/{version}.json", m)
    previous = (_get(store, "leads/models/current.json") or {}).get("version")
    _put(store, "leads/models/current.json", m)
    _audit(store, "publicar_modelo", approver, version=version, previous=previous, justification=justification)
    return {"published": version, "previous": previous}


def run_record_outcome(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    store = store or get_store()
    lead_id = _id(payload["lead_id"])
    outcome = payload.get("outcome")
    flag = payload.get("rep_flag")
    if outcome is not None and outcome not in OUTCOMES:
        raise ValueError(f"resultado inválido: use {', '.join(OUTCOMES)}")
    if flag not in (None, "", "puntuacion_alta", "puntuacion_baja"):
        raise ValueError("observación inválida: puntuacion_alta o puntuacion_baja")
    s = _get(store, f"leads/scored/{lead_id}.json")
    if not s:
        raise FileNotFoundError("lead no puntuado")
    rec = _get(store, f"leads/outcomes/{lead_id}.json", {"lead_id": lead_id})
    if outcome:
        rec.update(outcome=outcome, closed_at=_now().isoformat())
        if (s.get("route") or {}).get("rep"):
            routing.release(store, s["route"]["rep"]["id"])
    if flag:
        rec.setdefault("rep_flags", []).append({"flag": flag, "comment": str(payload.get("comment", ""))[:500], "at": _now().isoformat(),
                                                "user": payload.get("user") or _session["user"]})
    _put(store, f"leads/outcomes/{lead_id}.json", rec)
    _audit(store, "registrar_resultado", payload.get("user"), lead_id=lead_id, outcome=outcome, flag=flag)
    return {"lead_id": lead_id, "outcome": rec.get("outcome"), "flags": len(rec.get("rep_flags", []))}


def run_monitor(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Deriva de variables, calibración reciente, prueba A/B y rendimiento por fuente y decil."""
    store = store or get_store()
    m = _model(store)
    days = int(payload.get("days", 30))
    since = (_now() - timedelta(days=days)).isoformat()
    scored = [s for s in (_get(store, k) for k in store.list("leads/scored/")) if s and s.get("features")]
    recent = [s for s in scored if s["scored_at"] >= since]
    outcomes = {o["lead_id"]: o for o in (_get(store, k) for k in store.list("leads/outcomes/")) if o and o.get("outcome")}
    closed = [s for s in scored if s["lead_id"] in outcomes]
    y = {s["lead_id"]: OUTCOMES[outcomes[s["lead_id"]]["outcome"]] for s in closed}
    drift = model.drift(m, [s["features"] for s in recent]) if len(recent) >= 30 else {}

    def rate(group):
        g = [y[s["lead_id"]] for s in group if s["lead_id"] in y]
        return (round(sum(g) / len(g), 4) if g else None), len(g)

    by_source = []
    for src in sorted({s["features"]["source"] for s in scored}):
        g = [s for s in scored if s["features"]["source"] == src]
        conv, n_closed = rate(g)
        top, _ = rate([s for s in g if s["decile"] >= 9])
        by_source.append({"source": src, "n": len(g), "closed": n_closed, "conversion": conv,
                          "avg_score": round(sum(s["score"] for s in g) / len(g), 1), "top_conversion": top})
    by_decile = []
    for d in range(10, 0, -1):
        g = [s for s in scored if s["decile"] == d]
        if g:
            conv, n_closed = rate(g)
            by_decile.append({"decile": d, "n": len(g), "closed": n_closed, "conversion": conv,
                              "avg_probability": round(sum(s["probability"] for s in g) / len(g), 4)})
    t_conv, t_n = rate([s for s in scored if not s["control_group"]])
    c_conv, c_n = rate([s for s in scored if s["control_group"]])
    calib = None
    if len(closed) >= 100:
        calib = round(sum(s["probability"] for s in closed) / len(closed) - sum(y.values()) / len(closed), 4)
    alerts = [f"deriva en {k} (PSI {v})" for k, v in drift.items() if v > 0.2]
    if calib is not None and abs(calib) > 0.05:
        alerts.append(f"calibración reciente desviada {calib:+.1%}: reentrene")
    report = {"generated_at": _now().isoformat(), "model_version": m["version"], "window_days": days, "scored_recent": len(recent),
              "with_outcome": len(closed), "drift": drift, "calibration_gap": calib, "alerts": alerts, "by_source": by_source,
              "by_decile": by_decile, "ab_test": {"treated_n": t_n, "treated_conversion": t_conv, "control_n": c_n, "control_conversion": c_conv}}
    base = f"leads/reports/{_now():%Y-%m-%d}"
    _put(store, f"{base}/monitoreo.json", report)
    xlsx = store.put(f"{base}/rendimiento.xlsx", performance(report), XLSX)
    notified = _alert("Monitoreo del modelo de leads: " + "; ".join(alerts), report) if alerts else False
    return {"alerts": alerts, "notified": notified, "report": xlsx, "ab_test": report["ab_test"], "drift": drift}


def run_forget_lead(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Derecho de supresión: borra datos personales del lead; conserva variables y resultado sin identificadores directos."""
    store = store or get_store()
    lead_id = _id(payload["lead_id"])
    for key in (f"leads/inbox/{lead_id}.json", f"leads/crm/{lead_id}.json"):
        try:
            store.delete(key)
        except Exception:
            pass
    s = _get(store, f"leads/scored/{lead_id}.json")
    if s:
        for f in ("explanation", "first_message", "company"):
            s[f] = ""
        s["signals"] = {k: v for k, v in (s.get("signals") or {}).items() if not k.endswith("_quote") and k != "use_case"}
        s["forgotten_at"] = _now().isoformat()
        _put(store, f"leads/scored/{lead_id}.json", s)
    _audit(store, "olvidar", payload.get("user"), lead_id=lead_id)
    return {"lead_id": lead_id, "status": "datos personales eliminados"}


# ------------------------------------------------------------------ herramientas
def score_lead(lead_id: str) -> str:
    """Puntúa (o repuntúa) un lead del CRM: probabilidad, decil, explicación, dueño sugerido y borrador de mensaje.

    Args:
        lead_id: identificador del lead en el CRM.
    """
    return json.dumps(run_score_lead({"lead_id": lead_id}), ensure_ascii=False)


def lead_details(lead_id: str) -> str:
    """Puntuación guardada de un lead con sus factores, señales verificadas y ruta.

    Args:
        lead_id: identificador del lead.
    """
    store = get_store()
    s = _get(store, f"leads/scored/{_id(lead_id)}.json")
    if not s:
        return json.dumps({"error": "lead no puntuado"}, ensure_ascii=False)
    _audit(store, "consultar", lead_id=lead_id)
    keys = ("lead_id", "status", "score", "decile", "factors", "explanation", "route", "signals", "model_version", "issues")
    return json.dumps({k: s.get(k) for k in keys}, ensure_ascii=False, default=str)


def model_status() -> str:
    """Modelo vigente: versión, ventana de datos, métricas de validación y segmentos auditados."""
    m = _model(get_store())
    return json.dumps({"version": m["version"], "window": m["window"], "validation": {k: m["validation"][k] for k in ("auc", "lift_top_decile", "ece")},
                       "segments_flagged": m["gate"]["segment_flags"], "approval": m.get("approval")}, ensure_ascii=False)


def record_outcome(lead_id: str, outcome: str = "", rep_flag: str = "", comment: str = "") -> str:
    """Registra el resultado de un lead o la observación del vendedor sobre su puntuación.

    Args:
        lead_id: identificador del lead.
        outcome: convertido, no_convertido o descalificado (vacío si solo es una observación).
        rep_flag: puntuacion_alta o puntuacion_baja si el vendedor cree que la puntuación está mal.
        comment: motivo breve.
    """
    return json.dumps(run_record_outcome({"lead_id": lead_id, "outcome": outcome or None, "rep_flag": rep_flag or None,
                                          "comment": comment}), ensure_ascii=False)


def process_pending_leads() -> str:
    """Puntúa los leads nuevos del CRM desde la última ejecución (tarea programada; idempotente)."""
    return json.dumps(run_score_pending({}), ensure_ascii=False)


def train_model() -> str:
    """Entrena un modelo candidato con el historial y los resultados registrados. No lo publica."""
    return json.dumps(run_train({"user": _session["user"]}), ensure_ascii=False, default=str)


def run_monitoring() -> str:
    """Monitoreo: deriva de variables, calibración reciente, prueba A/B y rendimiento por fuente."""
    return json.dumps(run_monitor({}), ensure_ascii=False, default=str)


TOOLS = [score_lead, lead_details, model_status, record_outcome, process_pending_leads, train_model, run_monitoring]
ADK_TOOLS = TOOLS
ACTIONS = {"score_lead": run_score_lead, "score_pending": run_score_pending, "train": run_train, "record_outcome": run_record_outcome,
           "monitor": run_monitor, "forget_lead": run_forget_lead}


def prepare_session(payload: dict) -> None:
    _session["user"] = str(payload.get("user") or payload.get("user_id") or "desconocido")
