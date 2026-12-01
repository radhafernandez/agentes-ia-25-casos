"""Definición del caso 18 para los runtimes.

Almacenamiento por estudio (acceso restringido por estudio):
  protocols/<estudio>/study.yaml                 versión vigente, aprobación de ética para precalificar, roles
  protocols/<estudio>/<versión>/                 protocolo y enmiendas (pdf, docx, txt) y meta.json
  protocols/<estudio>/<versión>/salidas/         spec.json, sinopsis.docx, elegibilidad.xlsx, calendario.xlsx, cambios.docx
  protocols/<estudio>/precalificacion/<ts>/      precalificacion.xlsx, resultado.json
  protocols/<estudio>/auditoria/<fecha>/         preguntas, precalificaciones y procesamiento de versiones
"""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, date, datetime

import yaml

from agentkit import prompts
from agentkit.documents import load_any
from agentkit.hitl import ApprovalRequest
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import diff, extract, prescreen, qa
from .fhir import FhirClient, get_client
from .render import amendment_docx, calendar_xlsx, checklist_xlsx, prescreen_xlsx, synopsis_docx
from .schemas import ProtocolSpec

AGENT_NAME = "protocol-agent"
DESCRIPTION = "Resume y operacionaliza protocolos de ensayos clínicos: elegibilidad, calendario de visitas, enmiendas, preguntas y precalificación."
APPROVAL_REQUIRED: set[str] = set()
INSTRUCTIONS = prompts.load(__file__, "chat")
_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_session: dict = {"user": "desconocido"}


def _id(v: str, what: str = "identificador") -> str:
    if not _ID.match(v or ""):
        raise ValueError(f"{what} inválido")
    return v


def _ts() -> str:
    return f"{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}"


def _put(store, key, obj):
    return store.put(key, json.dumps(obj, ensure_ascii=False, indent=2).encode(), "application/json")


def _study(store: BlobStore, sid: str) -> dict:
    return yaml.safe_load(store.get(f"protocols/{_id(sid, 'estudio')}/study.yaml"))


def _audit(store, sid, event, **data):
    ts = _ts()
    _put(store, f"protocols/{sid}/auditoria/{ts[:8]}/{ts}-{event}.json", {"event": event, "ts": ts, "user": data.pop("user", _session["user"]), **data})


def _docs(store: BlobStore, sid: str, version: str):
    prefix = f"protocols/{sid}/{_id(version, 'versión')}/"
    keys = [k for k in store.list(prefix) if "/salidas/" not in k and not k.endswith("meta.json")]
    if not keys:
        raise ValueError(f"sin documentos en {prefix}")
    return [load_any(k, store.get(k)) for k in sorted(keys)]


def _spec(store, sid, version) -> ProtocolSpec:
    return ProtocolSpec.model_validate(json.loads(store.get(f"protocols/{sid}/{version}/salidas/spec.json"))["spec"])


def _notify(text: str) -> bool:
    url = os.environ.get("NOTIFY_WEBHOOK_URL")
    if not url:
        return False
    try:
        import httpx

        httpx.post(url, json={"text": text}, timeout=10).raise_for_status()
        return True
    except Exception:
        return False


def run_process_version(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Procesa una versión del protocolo: extrae la especificación y genera sinopsis, lista de elegibilidad, calendario y, si hay versión anterior, el resumen de cambios."""
    store = store or get_store()
    llm = llm or get_provider()
    sid, version = _id(payload["study_id"], "estudio"), _id(payload["version"], "versión")
    meta = json.loads(store.get(f"protocols/{sid}/{version}/meta.json"))
    spec, issues = extract.extract(_docs(store, sid, version), llm)
    out = f"protocols/{sid}/{version}/salidas"
    _put(store, f"{out}/spec.json", {"study_id": sid, "version": version, "spec": spec.model_dump(), "issues": issues})
    files = {"sinopsis": store.put(f"{out}/sinopsis.docx", synopsis_docx(spec, sid, version, issues), DOCX),
             "elegibilidad": store.put(f"{out}/elegibilidad.xlsx", checklist_xlsx(spec, sid, version), XLSX),
             "calendario": store.put(f"{out}/calendario.xlsx", calendar_xlsx(spec, sid, version), XLSX)}
    result = {"study_id": sid, "version": version, "criteria": len(spec.criteria), "visits": len(spec.visits), "issues": issues, "files": files}
    prev = meta.get("previous")
    if prev and store.list(f"protocols/{sid}/{prev}/salidas/spec.json"):
        changes = diff.compare(_spec(store, sid, prev), spec)
        imp, d_issues = diff.explain(changes, llm)
        files["cambios"] = store.put(f"{out}/cambios.docx", amendment_docx(sid, prev, version, changes, imp, d_issues), DOCX)
        _put(store, f"{out}/cambios.json", {"from": prev, "to": version, "changes": changes, "impact": imp.model_dump(), "issues": d_issues})
        result.update(changes=changes, impact_issues=d_issues)
        result["notified"] = _notify(f"{sid}: {meta.get('label', version)} procesada ({len(changes)} cambios). Revise {out}/cambios.docx y "
                                     "actualice los materiales indicados antes de la próxima visita.")
    store.put(f"{out}/aprobacion.json", ApprovalRequest(case="18-protocol-summarizer", artifact_uri=out, approver_role="coordinador_e_investigador",
                                                        summary=f"Salidas de {sid} versión {version}: validar contra el protocolo antes de usar",
                                                        risk_flags=issues).model_dump_json(indent=2).encode(), "application/json")
    _audit(store, sid, "procesar_version", version=version, issues=len(issues))
    return result


def run_check_new_versions(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Programado (diario): procesa versiones cargadas que aún no tienen salidas (en orden, para que exista el diferencial)."""
    store = store or get_store()
    done = []
    studies = sorted({k.split("/")[1] for k in store.list("protocols/") if k.endswith("/study.yaml")})
    for sid in studies:
        versions = sorted({k.split("/")[2] for k in store.list(f"protocols/{sid}/") if k.endswith("/meta.json")},
                          key=lambda v: [int(x) if x.isdigit() else x for x in re.split(r"[.v]", v) if x])
        for v in versions:
            if not store.list(f"protocols/{sid}/{v}/salidas/spec.json"):
                r = run_process_version({"study_id": sid, "version": v}, store, llm)
                done.append({"study_id": sid, "version": v, "changes": len(r.get("changes", [])), "issues": len(r["issues"])})
    return {"processed": done}


def run_ask(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Responde una pregunta sobre la versión vigente del protocolo con citas, o dice que no está en el documento."""
    store = store or get_store()
    sid = _id(payload["study_id"], "estudio")
    version = payload.get("version") or _study(store, sid)["current_version"]
    q = str(payload.get("question", "")).strip()[:1000]
    if not q:
        raise ValueError("pregunta vacía")
    out = qa.ask(q, _docs(store, sid, version), version, llm or get_provider())
    _audit(store, sid, "pregunta", question=q, answerable=out["answerable"], version=version)
    return out


def run_prescreen(payload: dict, store: BlobStore | None = None, llm=None, client: FhirClient | None = None) -> dict:
    """Precalifica pacientes del sitio contra los criterios de elegibilidad, solo con aprobación del comité de ética y una lista explícita de pacientes."""
    store = store or get_store()
    sid = _id(payload["study_id"], "estudio")
    cfg = _study(store, sid)
    if not cfg.get("prescreen_approved"):
        raise PermissionError("la precalificación con datos de la HCE requiere aprobación del comité de ética (prescreen_approved)")
    ids = [_id(p, "paciente") for p in payload.get("patient_ids", [])]
    if not ids:
        raise ValueError("indique la lista de pacientes del sitio (patient_ids); no se hacen búsquedas abiertas")
    version = cfg["current_version"]
    spec = _spec(store, sid, version)
    today = date.fromisoformat(payload["today"]) if payload.get("today") else date.today()
    rows = prescreen.prescreen(client or get_client(store), ids, spec.criteria, today, int(cfg.get("lab_lookback_days", 90)))
    base = f"protocols/{sid}/precalificacion/{_ts()}"
    key = store.put(f"{base}/precalificacion.xlsx", prescreen_xlsx(rows, sid, version, [c.id for c in spec.criteria]), XLSX)
    _put(store, f"{base}/resultado.json", {"version": version, "ethics": cfg.get("ethics_approval_ref"), "rows": rows})
    _audit(store, sid, "precalificar", patients=len(ids), candidates=sum(r["status"] == "posible_candidato" for r in rows), version=version)
    return {"version": version, "report": key, "candidates": [r["patient_id"] for r in rows if r["status"] == "posible_candidato"],
            "rows": [{k: r[k] for k in ("patient_id", "status", "reasons", "to_verify")} for r in rows]}


# ------------------------------------------------------------------ herramientas
def ask_protocol(study_id: str, question: str) -> str:
    """Responde una pregunta sobre el protocolo vigente del estudio con cita exacta, o indica escalar si no está.

    Args:
        study_id: identificador del estudio.
        question: duda del equipo del sitio.
    """
    return json.dumps(run_ask({"study_id": study_id, "question": question}), ensure_ascii=False)


def amendment_changes(study_id: str, version: str) -> str:
    """Cambios de una versión respecto de la anterior, con impacto por rol y materiales a actualizar.

    Args:
        study_id: identificador del estudio.
        version: versión, por ejemplo v2.0.
    """
    store = get_store()
    return store.get(f"protocols/{_id(study_id)}/{_id(version)}/salidas/cambios.json").decode()


def visit_schedule(study_id: str) -> str:
    """Calendario de visitas de la versión vigente: día objetivo, ventana y procedimientos.

    Args:
        study_id: identificador del estudio.
    """
    store = get_store()
    v = _study(store, study_id)["current_version"]
    return json.dumps({"version": v, "visits": [x.model_dump(exclude={"citation"}) for x in _spec(store, study_id, v).visits]}, ensure_ascii=False)


def check_new_versions() -> str:
    """Procesa las versiones nuevas de protocolos cargadas (lo usa la tarea programada)."""
    return json.dumps(run_check_new_versions({}), ensure_ascii=False)


TOOLS = [ask_protocol, amendment_changes, visit_schedule, check_new_versions]
ADK_TOOLS = TOOLS
ACTIONS = {"process_version": run_process_version, "check_new_versions": run_check_new_versions, "ask": run_ask, "prescreen": run_prescreen}


def prepare_session(payload: dict) -> None:
    _session["user"] = str(payload.get("user") or payload.get("user_id") or "desconocido")
