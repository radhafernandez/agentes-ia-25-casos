"""Definición del caso 15 para los runtimes.

Almacenamiento:
  reports/fhir/bundles/*.json            datos FHIR sintéticos (solo FHIR_SOURCE=local)
  reports/inbox/labs/*                   informes de laboratorio externos (pdf, txt)
  reports/<paciente>/<reporte>/          borrador.docx, borrador.json, aprobacion.json, firmado.json
  reports/<paciente>/labs/<ts>/          propuesta.json (resultados extraídos pendientes de confirmación)
  reports/outbox/portal/<paciente>/      versiones para paciente firmadas, listas para el portal
  reports/audit/<fecha>/                 quién generó, consultó, firmó o confirmó cada documento
"""

from __future__ import annotations

import base64
import json
import re
from datetime import UTC, datetime, timedelta

from agentkit import prompts
from agentkit.documents import load_any
from agentkit.hitl import ApprovalRequest
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import context, pipeline
from .fhir import FhirClient, get_client, today
from .render import plain_text, report_docx
from .schemas import ReportDraft

AGENT_NAME = "report-agent"
DESCRIPTION = "Genera borradores de reportes clínicos desde FHIR con trazabilidad por afirmación y verificación de medicación y alergias."
APPROVAL_REQUIRED: set[str] = set()  # firma y confirmación son acciones del médico fuera del chat, nunca herramientas del modelo
INSTRUCTIONS = prompts.load(__file__, "chat")
_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
_session: dict = {"user": "desconocido"}


def _id(v: str, what: str = "identificador") -> str:
    if not _ID.match(v or ""):
        raise ValueError(f"{what} inválido")
    return v


def _ts() -> str:
    return f"{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}"


def _audit(store: BlobStore, event: str, **data) -> None:
    ts = _ts()
    rec = {"event": event, "ts": ts, "user": data.pop("user", _session["user"]), **data}
    store.put(f"reports/audit/{ts[:8]}/{ts}-{event}.json", json.dumps(rec, ensure_ascii=False).encode(), "application/json")


def run_generate(payload: dict, store: BlobStore | None = None, llm=None, client: FhirClient | None = None) -> dict:
    store = store or get_store()
    client = client or get_client(store)
    pid, rtype = _id(payload["patient_id"], "paciente"), payload.get("report_type", "pre_visit")
    R = pipeline.rules()
    cfg = R["report_types"].get(rtype)
    if not cfg:
        raise ValueError(f"tipo de reporte no soportado: {rtype}")
    ctx = context.build(client, pid, today(), int(payload.get("window_days", 365)))
    draft, findings = pipeline.draft_report(ctx, rtype, llm or get_provider(), str(payload.get("physician_input", ""))[:2000])
    rid = f"{rtype}-{_ts()}"
    base = f"reports/{pid}/{rid}"
    footer = R["patient"]["footer"] if cfg["audience"] == "paciente" else ""
    critical = [f for f in findings if f.severity == "critico"]
    status = "requiere_correccion" if critical else "pendiente_firma"
    docx = store.put(f"{base}/borrador.docx", report_docx(ctx, draft, findings, cfg, rid, footer), DOCX)
    store.put(f"{base}/borrador.json", json.dumps({"report_id": rid, "patient_id": pid, "report_type": rtype, "status": status,
                                                   "draft": draft.model_dump(), "findings": [f.model_dump() for f in findings]},
                                                  ensure_ascii=False, indent=2).encode(), "application/json")
    approval = ApprovalRequest(case="15-patient-reports", artifact_uri=docx, approver_role="medico_tratante",
                               summary=f"{cfg['title']} de {pid}: {len(critical)} hallazgos críticos",
                               risk_flags=[f"[{f.severity}] {f.message}" for f in findings if f.severity != "menor"])
    store.put(f"{base}/aprobacion.json", approval.model_dump_json(indent=2).encode(), "application/json")
    _audit(store, "generar", patient_id=pid, report_id=rid, report_type=rtype, status=status)
    _session["last"] = {"patient_id": pid, "report_id": rid}
    return {"status": status, "report_id": rid, "draft": docx, "critical": [f.message for f in critical],
            "findings": [f.model_dump() for f in findings if f.severity != "menor"],
            "data_alerts": ctx.data_alerts}


def run_sign(payload: dict, store: BlobStore | None = None, llm=None, client: FhirClient | None = None) -> dict:
    """Firma del médico: solo aquí el documento entra a la historia (DocumentReference) o sale al portal del paciente.

    La llama scripts/clinician.py: physician_id sale del mapa de profesionales según la identidad de la nube de quien
    firma (signed_by), nunca de un dato declarado.
    """
    store = store or get_store()
    client = client or get_client(store)
    pid, rid = _id(payload["patient_id"], "paciente"), _id(payload["report_id"], "reporte")
    physician = _id(payload["physician_id"], "médico")
    base = f"reports/{pid}/{rid}"
    rec = json.loads(store.get(f"{base}/borrador.json"))
    if rec["status"] in ("firmado", "rechazado"):
        raise ValueError(f"el reporte ya está {rec['status']}")
    if payload.get("decision", "firmar") == "rechazar":
        rec["status"] = "rechazado"
        store.put(f"{base}/borrador.json", json.dumps(rec, ensure_ascii=False, indent=2).encode(), "application/json")
        _audit(store, "rechazar", user=physician, principal=payload.get("signed_by", ""), patient_id=pid, report_id=rid, reason=payload.get("reason", ""))
        return {"status": "rechazado"}
    critical = [f for f in rec["findings"] if f["severity"] == "critico"]
    if critical and not payload.get("final_text"):
        raise ValueError("hay hallazgos críticos: corrija el texto (final_text) antes de firmar")
    if critical and not payload.get("acknowledged_critical"):
        raise ValueError("confirme que revisó los hallazgos críticos (acknowledged_critical = true)")
    R = pipeline.rules()
    cfg = R["report_types"][rec["report_type"]]
    footer = R["patient"]["footer"] if cfg["audience"] == "paciente" else ""
    text = payload.get("final_text") or plain_text(ReportDraft.model_validate(rec["draft"]), footer)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    doc_ref = {
        "resourceType": "DocumentReference", "status": "current", "docStatus": "final",
        "type": {"coding": [{"system": "http://loinc.org", "code": cfg["loinc"], "display": cfg["title"]}], "text": cfg["title"]},
        "subject": {"reference": f"Patient/{pid}"}, "date": now,
        "author": [{"reference": f"Practitioner/{physician}"}], "authenticator": {"reference": f"Practitioner/{physician}"},
        "description": f"{cfg['title']} generado con asistencia de IA y firmado por el médico ({rid})",
        "content": [{"attachment": {"contentType": "text/plain; charset=utf-8", "data": base64.b64encode(text.encode()).decode(),
                                    "title": cfg["title"], "creation": now}}],
    }
    created = client.create(doc_ref)
    out = {"status": "firmado", "document_reference": f"DocumentReference/{created.get('id', '')}", "edited": bool(payload.get("final_text"))}
    if cfg["audience"] == "paciente":
        out["portal"] = store.put(f"reports/outbox/portal/{pid}/{rid}.json",
                                  json.dumps({"patient_id": pid, "title": cfg["title"], "text": text, "signed_by": physician, "signed_at": now},
                                             ensure_ascii=False).encode(), "application/json")
    rec["status"] = "firmado"
    store.put(f"{base}/borrador.json", json.dumps(rec, ensure_ascii=False, indent=2).encode(), "application/json")
    store.put(f"{base}/firmado.json", json.dumps({**out, "physician_id": physician, "signed_by": payload.get("signed_by", ""), "signed_at": now, "text": text,
                                                  "acknowledged_critical": bool(payload.get("acknowledged_critical"))},
                                                 ensure_ascii=False, indent=2).encode(), "application/json")
    _audit(store, "firmar", user=physician, principal=payload.get("signed_by", ""), patient_id=pid, report_id=rid, edited=out["edited"], critical=len(critical))
    return out


def run_previsit_batch(payload: dict, store: BlobStore | None = None, llm=None, client: FhirClient | None = None) -> dict:
    """Lote nocturno: resumen previo a consulta para la agenda de uno o varios profesionales (por defecto, mañana)."""
    store = store or get_store()
    client = client or get_client(store)
    llm = llm or get_provider()
    day = payload.get("date") or (today() + timedelta(days=1)).isoformat()
    practitioners = payload.get("practitioner_ids") or [payload["practitioner_id"]]
    results = []
    for practitioner in practitioners:
        _id(practitioner, "profesional")
        for a in sorted(client.search("Appointment", {"date": day, "actor": f"Practitioner/{practitioner}"}), key=lambda x: x["start"]):
            pid = next(p["actor"]["reference"].split("/")[-1] for p in a["participant"] if p["actor"]["reference"].startswith("Patient/"))
            row = {"practitioner_id": practitioner, "patient_id": pid, "time": a["start"][11:16]}
            try:
                r = run_generate({"patient_id": pid, "report_type": "pre_visit"}, store, llm, client)
                row.update(report_id=r["report_id"], status=r["status"], critical=len(r["critical"]))
            except Exception as e:  # un paciente con datos defectuosos no detiene el lote
                row.update(status="error", error=str(e)[:200])
            results.append(row)
    _audit(store, "lote_previo_consulta", practitioners=practitioners, date=day, count=len(results))
    return {"date": day, "reports": results}


def run_ingest_labs(payload: dict, store: BlobStore | None = None, llm=None, client: FhirClient | None = None) -> dict:
    """Extrae resultados de un informe de laboratorio de la bandeja y los deja como Observation preliminares para que el médico los confirme."""
    store = store or get_store()
    pid, key = _id(payload["patient_id"], "paciente"), payload["key"]
    if not key.startswith("reports/inbox/labs/") or ".." in key:
        raise ValueError("el informe debe estar en reports/inbox/labs/")
    ex, issues = pipeline.extract_labs([load_any(key, store.get(key))], llm or get_provider())
    observations = []
    for r in ex.results:
        o = {"resourceType": "Observation", "status": "preliminary", "subject": {"reference": f"Patient/{pid}"},
             "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/observation-category", "code": "laboratory"}]}],
             "code": {"text": r.test}, "effectiveDateTime": ex.collected_date,
             "valueQuantity": {"value": r.value, "unit": r.unit}, "note": [{"text": f"Extraído de {key} ({ex.lab_name}): «{r.citation.quote}»"}]}
        rr = {k: {"value": v, "unit": r.unit} for k, v in (("low", r.ref_low), ("high", r.ref_high)) if v is not None}
        if rr:
            o["referenceRange"] = [rr]
        if r.flag in ("H", "L"):
            o["interpretation"] = [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v3-ObservationInterpretation", "code": r.flag}]}]
        observations.append(o)
    out_key = store.put(f"reports/{pid}/labs/{_ts()}/propuesta.json",
                        json.dumps({"patient_id": pid, "source": key, "lab": ex.lab_name, "collected_date": ex.collected_date,
                                    "observations": observations, "issues": issues}, ensure_ascii=False, indent=2).encode(), "application/json")
    _audit(store, "extraer_laboratorio", patient_id=pid, source=key, results=len(observations))
    return {"status": "pendiente_confirmacion", "proposal": out_key, "results": len(observations), "issues": issues}


def run_confirm_labs(payload: dict, store: BlobStore | None = None, llm=None, client: FhirClient | None = None) -> dict:
    store = store or get_store()
    client = client or get_client(store)
    pid, key, reviewer = _id(payload["patient_id"], "paciente"), payload["proposal"], _id(payload["reviewer_id"], "revisor")
    if f"/reports/{pid}/labs/" not in "/" + key.replace("\\", "/"):
        raise ValueError("propuesta de otro paciente")
    prop = json.loads(store.get(key))
    obs = [{**o, "status": "final", "performer": [{"reference": f"Practitioner/{reviewer}"}]} for o in prop["observations"]]
    resp = client.transaction({"resourceType": "Bundle", "type": "transaction",
                               "entry": [{"resource": o, "request": {"method": "POST", "url": "Observation"}} for o in obs]})
    _audit(store, "confirmar_laboratorio", user=reviewer, principal=payload.get("signed_by", ""), patient_id=pid, proposal=key, results=len(obs))
    return {"status": "confirmado", "created": [e.get("response", {}).get("location") for e in resp.get("entry", [])]}


# ------------------------------------------------------------------ herramientas
def generate_report(patient_id: str, report_type: str = "pre_visit", physician_input: str = "") -> str:
    """Genera un borrador de reporte clínico para revisión y firma del médico.

    Args:
        patient_id: id FHIR del paciente.
        report_type: pre_visit, discharge, referral o patient_results.
        physician_input: motivo de referencia o pregunta al especialista (solo referral).
    """
    return json.dumps(run_generate({"patient_id": patient_id, "report_type": report_type, "physician_input": physician_input}), ensure_ascii=False)


def explain_findings(patient_id: str, report_id: str) -> str:
    """Hallazgos del verificador de un borrador, con la evidencia FHIR de cada afirmación.

    Args:
        patient_id: id FHIR del paciente.
        report_id: identificador del borrador.
    """
    store = get_store()
    rec = json.loads(store.get(f"reports/{_id(patient_id)}/{_id(report_id)}/borrador.json"))
    _audit(store, "consultar", patient_id=patient_id, report_id=report_id)
    return json.dumps({"status": rec["status"], "findings": rec["findings"]}, ensure_ascii=False)


def previsit_batch(practitioner_id: str, date: str = "") -> str:
    """Genera los resúmenes previos a consulta de la agenda de un profesional.

    Args:
        practitioner_id: id FHIR del profesional.
        date: fecha AAAA-MM-DD (vacío = mañana).
    """
    return json.dumps(run_previsit_batch({"practitioner_id": practitioner_id, "date": date or None}), ensure_ascii=False)


TOOLS = [generate_report, explain_findings, previsit_batch]
ADK_TOOLS = TOOLS
ACTIONS = {"generate_report": run_generate, "previsit_batch": run_previsit_batch, "ingest_labs": run_ingest_labs}
# Fuera de ACTIONS y TOOLS a propósito (las ejecuta el médico con scripts/clinician.py y su identidad): run_sign, run_confirm_labs


def prepare_session(payload: dict) -> None:
    _session["user"] = str(payload.get("user") or payload.get("user_id") or "desconocido")

