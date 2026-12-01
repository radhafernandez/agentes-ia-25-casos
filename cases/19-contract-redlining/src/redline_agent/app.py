"""Definición del caso 19 para los runtimes.

Almacenamiento:
  contracts/playbooks/<tipo>.yaml           playbook versionado (lo aprueba el área legal)
  contracts/inbox/<id>.docx + <id>.json     contrato de la contraparte y metadatos (contraparte, monto, equipo, solicitante)
  contracts/reviews/<id>/                   redline.docx, resumen.xlsx, review.json, aprobacion.json
  contracts/escalations/<ts>-<id>.json      tareas para el abogado senior (y webhook opcional)
  contracts/counterparties/<slug>.json      decisiones por cláusula: base para aprender qué acepta cada contraparte
  contracts/audit/<fecha>/                  quién revisó, consultó o registró decisiones
El agente nunca envía documentos a la contraparte: el abogado revisa, ajusta y envía.
"""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime

from agentkit import prompts
from agentkit.hitl import ApprovalRequest
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import analyze, redline, rules
from .render import summary_xlsx

AGENT_NAME = "redline-agent"
DESCRIPTION = "Revisa contratos contra el playbook y devuelve el .docx con cambios controlados y comentarios para el abogado."
APPROVAL_REQUIRED: set[str] = set()
INSTRUCTIONS = prompts.load(__file__, "chat")
_ID = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_BYTES = 10 * 1024 * 1024
_session: dict = {"user": "desconocido", "team": None}


def _id(v: str, what: str = "identificador") -> str:
    if not _ID.match(v or ""):
        raise ValueError(f"{what} inválido")
    return v


def _ts() -> str:
    return f"{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}"


def _put(store, key, obj):
    return store.put(key, json.dumps(obj, ensure_ascii=False, indent=2).encode(), "application/json")


def _audit(store, event, **data):
    ts = _ts()
    _put(store, f"contracts/audit/{ts[:8]}/{ts}-{event}.json", {"event": event, "ts": ts, "user": data.pop("user", _session["user"]), **data})


def _actor(payload: dict) -> str:
    """Usuario para la auditoría: el gateway lo pasa en el payload (seguro con varios hilos); los runtimes, en la sesión."""
    return str(payload.get("user") or _session["user"])


def _authorize(meta: dict, payload: dict) -> None:
    """Acceso por equipo: si el contrato pertenece a un equipo, solo ese equipo lo revisa (el gateway fija el equipo desde el token)."""
    team = payload.get("team") or _session.get("team")
    if meta.get("team") and team and team != meta["team"]:
        raise PermissionError("el contrato pertenece a otro equipo")


def _playbooks(store: BlobStore) -> dict[str, rules.Playbook]:
    out = {}
    for k in store.list("contracts/playbooks/"):
        if k.endswith(".yaml"):
            pb = rules.load_playbook(store.get(k))
            out[pb.data["contract_type"]] = pb
    return out


def _notify(task: dict) -> bool:
    url = os.environ.get("ESCALATION_WEBHOOK_URL")
    if not url:
        return False
    try:
        import httpx

        httpx.post(url, json={"text": f"Contrato {task['contract_id']} ({task['counterparty']}) requiere abogado senior: {'; '.join(task['reasons'])}",
                              "task": task}, timeout=10).raise_for_status()
        return True
    except Exception:
        return False


def run_review(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Revisa un contrato de la bandeja contra el playbook de su tipo: genera el redline (Word) y el resumen (Excel) para el abogado, o escala si no hay playbook."""
    store = store or get_store()
    cid = _id(payload["contract_id"], "contrato")
    data = store.get(f"contracts/inbox/{cid}.docx")
    if len(data) > MAX_BYTES:
        raise ValueError("el documento supera 10 MB")
    try:
        meta = json.loads(store.get(f"contracts/inbox/{cid}.json"))
    except Exception:
        meta = {}
    _authorize(meta, payload)
    segs = rules.segment(data)
    pbs = _playbooks(store)
    ctype = payload.get("contract_type") or rules.detect_type(segs, pbs)
    base = f"contracts/reviews/{cid}"
    if ctype not in pbs:
        task = {"contract_id": cid, "counterparty": meta.get("counterparty", ""), "reasons": ["tipo de contrato sin playbook"], "assignee_role": "abogado_senior"}
        _put(store, f"contracts/escalations/{_ts()}-{cid}.json", task)
        _audit(store, "revisar", user=_actor(payload), contract_id=cid, result="sin_playbook")
        return {"status": "escalado", "reason": "tipo de contrato sin playbook: lo revisa un abogado", "notified": _notify(task)}
    pb = pbs[ctype]
    res = analyze.review(segs, pb, meta, llm or get_provider())
    res["contract_type"] = ctype
    author = os.environ.get("REDLINE_AUTHOR", "Asistente de contratos (IA)")
    red_key = store.put(f"{base}/redline.docx", redline.apply(data, res["edits"], res["insertions"], author), DOCX)
    sum_key = store.put(f"{base}/resumen.xlsx", summary_xlsx(cid, meta, res), XLSX)
    record = {k: v for k, v in res.items() if k not in ("edits", "insertions")}
    record.update(contract_id=cid, counterparty=meta.get("counterparty", ""), reviewed_at=_ts(), status="pendiente_abogado")
    _put(store, f"{base}/review.json", record)
    notified = False
    if res["escalate"]:
        task = {"contract_id": cid, "counterparty": meta.get("counterparty", ""), "reasons": res["escalate"], "assignee_role": "abogado_senior",
                "redline": red_key, "summary": sum_key}
        _put(store, f"contracts/escalations/{_ts()}-{cid}.json", task)
        notified = _notify(task)
    store.put(f"{base}/aprobacion.json", ApprovalRequest(case="19-contract-redlining", artifact_uri=red_key,
                                                         approver_role="abogado_senior" if res["escalate"] else "abogado",
                                                         summary=res["summary"], risk_flags=res["escalate"] + res["issues"]).model_dump_json(indent=2).encode(),
              "application/json")
    _audit(store, "revisar", user=_actor(payload), contract_id=cid, contract_type=ctype, playbook=pb.version, red_lines=sum(c["rating"] == "linea_roja" for c in res["clauses"]))
    return {"status": "escalado" if res["escalate"] else "pendiente_abogado", "contract_type": ctype, "playbook_version": pb.version,
            "redline": red_key, "summary_xlsx": sum_key, "escalate": res["escalate"], "notified": notified, "issues": res["issues"],
            "clauses": [{k: c[k] for k in ("clause_id", "rating", "method")} for c in res["clauses"]], "missing": res["missing"],
            "changes": len(res["edits"]) + len(res["insertions"])}


def run_record_outcome(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """El abogado registra qué hizo con cada cambio (aceptado, ajustado, rechazado) y, después, qué aceptó la contraparte."""
    store = store or get_store()
    cid = _id(payload["contract_id"], "contrato")
    rec = json.loads(store.get(f"contracts/reviews/{cid}/review.json"))
    try:
        _authorize(json.loads(store.get(f"contracts/inbox/{cid}.json")), payload)
    except FileNotFoundError:
        pass
    valid = {"aceptado", "ajustado", "rechazado"}
    decisions = payload.get("decisions", {})
    bad = {k: v for k, v in decisions.items() if v not in valid}
    if bad:
        raise ValueError(f"decisiones inválidas: {bad}")
    by_change = {e["change_id"]: c["clause_id"] for c in rec["clauses"] for e in c["edits"] if e.get("change_id")}
    unknown = sorted(set(decisions) - set(by_change))
    if unknown:
        raise ValueError(f"cambios desconocidos: {unknown}")
    rec["lawyer_decisions"] = decisions
    rec["counterparty_response"] = payload.get("counterparty_response", rec.get("counterparty_response", {}))
    rec["status"] = payload.get("status", "enviado_por_abogado" if decisions else rec["status"])
    _put(store, f"contracts/reviews/{cid}/review.json", rec)
    slug = re.sub(r"[^a-z0-9]+", "-", rec.get("counterparty", "desconocida").lower()).strip("-") or "desconocida"
    key = f"contracts/counterparties/{slug}.json"
    try:
        hist = json.loads(store.get(key))
    except Exception:
        hist = {"counterparty": rec.get("counterparty", ""), "entries": []}
    for ch, decision in decisions.items():
        hist["entries"].append({"contract_id": cid, "clause_id": by_change[ch], "change_id": ch, "lawyer": decision,
                                "counterparty": rec["counterparty_response"].get(ch), "playbook": rec["playbook_version"]})
    _put(store, key, hist)
    _audit(store, "registrar_decision", user=_actor(payload), contract_id=cid, decisions=decisions)
    accepted = sum(v == "aceptado" for v in decisions.values())
    return {"status": rec["status"], "acceptance_rate": round(accepted / len(decisions), 2) if decisions else None, "counterparty_history": key}


# ------------------------------------------------------------------ herramientas
def review_contract(contract_id: str, contract_type: str = "") -> str:
    """Revisa un contrato de contracts/inbox/ contra el playbook y genera el redline con cambios controlados para el abogado.

    Args:
        contract_id: nombre del archivo sin extensión.
        contract_type: dpa, nda u otro tipo con playbook; vacío = detección automática.
    """
    return json.dumps(run_review({"contract_id": contract_id, "contract_type": contract_type or None}), ensure_ascii=False)


def contract_summary(contract_id: str) -> str:
    """Resumen de riesgos de un contrato ya revisado: calificación por cláusula, motivos y escalamiento.

    Args:
        contract_id: identificador del contrato.
    """
    store = get_store()
    rec = json.loads(store.get(f"contracts/reviews/{_id(contract_id)}/review.json"))
    _audit(store, "consultar", contract_id=contract_id)
    return json.dumps({k: rec[k] for k in ("summary", "escalate", "playbook_version", "status", "clauses")}, ensure_ascii=False)


def record_outcome(contract_id: str, decisions_json: str) -> str:
    """Registra las decisiones del abogado por cambio.

    Args:
        contract_id: identificador del contrato.
        decisions_json: JSON como {"C1": "aceptado", "C2": "ajustado", "C3": "rechazado"}.
    """
    return json.dumps(run_record_outcome({"contract_id": contract_id, "decisions": json.loads(decisions_json)}), ensure_ascii=False)


TOOLS = [review_contract, contract_summary, record_outcome]
ADK_TOOLS = TOOLS
ACTIONS = {"review": run_review, "record_outcome": run_record_outcome}


def prepare_session(payload: dict) -> None:
    _session["user"] = str(payload.get("user") or payload.get("user_id") or "desconocido")
    _session["team"] = payload.get("team")
