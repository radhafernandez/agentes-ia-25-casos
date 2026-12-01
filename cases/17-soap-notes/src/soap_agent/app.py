"""Definición del caso 17 para los runtimes.

Almacenamiento:
  soap/encounters/<id>.json          metadatos de la app de captura: paciente, profesional, especialidad, fecha, consentimiento,
                                     archivo de audio y etiqueta del hablante médico
  soap/audio/<id>.<ext>              grabación (se borra al firmar o al vencer audio_retention_days)
  soap/raw/<aws|gcp|azure>/          salida del servicio de transcripción
  soap/transcripts/<id>.json         consulta normalizada (segmentos médico/paciente)
  soap/notes/<id>/                   borrador.docx, borrador.json, aprobacion.json, firmado.json
  soap/audit/<fecha>/, soap/feedback/
"""

from __future__ import annotations

import base64
import difflib
import json
import os
import re
from datetime import UTC, date, datetime, timedelta

from agentkit import prompts
from agentkit.hitl import ApprovalRequest
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import history, pipeline
from .fhir import FhirClient, get_client
from .render import note_docx, plain_text
from .schemas import Consent, Encounter, SoapNote
from .transcripts import NORMALIZERS, start_job

AGENT_NAME = "soap-agent"
DESCRIPTION = "Genera borradores de notas SOAP desde el audio de la consulta con evidencia por afirmación, verificador y firma del médico."
APPROVAL_REQUIRED: set[str] = set()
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


def _json(store, key):
    return json.loads(store.get(key))


def _put(store, key, obj):
    return store.put(key, json.dumps(obj, ensure_ascii=False, indent=2).encode(), "application/json")


def _audit(store: BlobStore, event: str, **data) -> None:
    ts = _ts()
    _put(store, f"soap/audit/{ts[:8]}/{ts}-{event}.json", {"event": event, "ts": ts, "user": data.pop("user", _session["user"]), **data})


def _meta(store: BlobStore, eid: str) -> dict:
    meta = _json(store, f"soap/encounters/{eid}.json")
    c = Consent.model_validate(meta.get("consent") or {"obtained": False, "method": "escrito", "recorded_by": "", "at": ""})
    if not c.obtained:
        raise PermissionError("sin consentimiento del paciente para grabar: no se procesa el audio")
    return meta


def _raw_id(key: str) -> str:
    stem = key.rsplit("/", 1)[-1].rsplit(".", 1)[0].removeprefix("soap-")
    return re.sub(r"\.(wav|mp3|m4a|ogg|webm|flac)$", "", re.split(r"_transcript|_\d+$", stem)[0], flags=re.I)


def run_transcribe(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Inicia la transcripción del audio de la consulta con el servicio de voz de la nube configurado."""
    store = store or get_store()
    eid = _id(payload["encounter_id"])
    meta = _meta(store, eid)
    provider = os.environ.get("SOAP_TRANSCRIBE", "none")
    if provider == "none":
        raise ValueError("SOAP_TRANSCRIBE=none: cargue la transcripción normalizada o configure aws, gcp o azure")
    prefix = os.environ["SOAP_URI_PREFIX"].rstrip("/")
    job = start_job(provider, f"{prefix}/soap/audio/{meta['audio']}", f"soap-{eid}", f"{prefix}/soap/raw/{provider}/")
    _audit(store, "transcribir", encounter_id=eid, provider=provider)
    return {"status": "en_proceso", "job": job}


def run_ingest(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Normaliza las transcripciones nuevas de cada proveedor de voz al formato común del caso."""
    store = store or get_store()
    done = {k.rsplit("/", 1)[-1][:-5] for k in store.list("soap/transcripts/")}
    new, skipped = [], []
    for provider, fn in NORMALIZERS.items():
        for k in store.list(f"soap/raw/{provider}/"):
            eid = _raw_id(k)
            if not k.endswith(".json") or eid in done:
                continue
            try:
                meta = _meta(store, eid)
            except PermissionError as e:
                skipped.append({"encounter_id": eid, "reason": str(e)})
                continue
            segs, assumed = fn(_json(store, k), meta.get("doctor_speaker"))
            enc = Encounter(encounter_id=eid, patient_id=meta["patient_id"], practitioner_id=meta["practitioner_id"], specialty=meta["specialty"],
                            date=meta["date"], consent=meta["consent"], segments=segs)
            _put(store, f"soap/transcripts/{eid}.json", {**enc.model_dump(), "doctor_assumed": assumed})
            new.append(eid)
    if skipped:
        _audit(store, "omitir_sin_consentimiento", user="sistema", skipped=skipped)
    return {"ingested": sorted(new), "skipped": skipped}


def run_generate(payload: dict, store: BlobStore | None = None, llm=None, client: FhirClient | None = None) -> dict:
    store = store or get_store()
    client = client or get_client(store)
    eid = _id(payload["encounter_id"])
    _meta(store, eid)
    raw = _json(store, f"soap/transcripts/{eid}.json")
    assumed = bool(raw.pop("doctor_assumed", False))
    enc = Encounter.model_validate(raw)
    hist = history.load(client, enc.patient_id, enc.date)
    note, findings = pipeline.generate(enc, hist, llm or get_provider(), assumed)
    title = pipeline.rules()["specialties"][enc.specialty]["title"]
    critical = [f for f in findings if f.severity == "critico"]
    status = "requiere_correccion" if critical else "pendiente_firma"
    base = f"soap/notes/{eid}"
    docx = store.put(f"{base}/borrador.docx", note_docx(enc, hist, note, findings, title), DOCX)
    _put(store, f"{base}/borrador.json", {"encounter_id": eid, "patient_id": enc.patient_id, "practitioner_id": enc.practitioner_id,
                                          "status": status, "note": note.model_dump(), "findings": [f.model_dump() for f in findings],
                                          "draft_text": plain_text(note)})
    store.put(f"{base}/aprobacion.json", ApprovalRequest(case="17-soap-notes", artifact_uri=docx, approver_role="medico_tratante",
                                                         summary=f"{title}: {len(critical)} hallazgos críticos",
                                                         risk_flags=[f"[{f.severity}] {f.message}" for f in findings if f.severity != "menor"]
                                                         ).model_dump_json(indent=2).encode(), "application/json")
    _audit(store, "generar", encounter_id=eid, patient_id=enc.patient_id, status=status)
    return {"status": status, "draft": docx, "critical": [f.message for f in critical],
            "findings": [f.model_dump() for f in findings]}


def run_process(payload: dict, store: BlobStore | None = None, llm=None, client: FhirClient | None = None) -> dict:
    """Programado (cada 15 minutos): normaliza transcripciones terminadas y genera sus borradores."""
    store = store or get_store()
    ing = run_ingest({}, store)
    notes = []
    for eid in ing["ingested"]:
        try:
            r = run_generate({"encounter_id": eid}, store, llm, client)
            notes.append({"encounter_id": eid, "status": r["status"], "critical": len(r["critical"])})
        except Exception as e:  # una consulta defectuosa no detiene el resto
            notes.append({"encounter_id": eid, "status": "error", "error": str(e)[:200]})
    return {"notes": notes, "skipped": ing["skipped"]}


def _delete_audio(store: BlobStore, eid: str) -> list[str]:
    gone = []
    for k in store.list(f"soap/audio/{eid}."):
        store.delete(k)
        gone.append(k)
    return gone


def run_sign(payload: dict, store: BlobStore | None = None, llm=None, client: FhirClient | None = None) -> dict:
    """Firma: la nota entra a la historia (DocumentReference), las órdenes quedan como borradores para la HCE y el audio se borra.

    La llama scripts/clinician.py: physician_id sale del mapa de profesionales según la identidad de la nube de quien
    firma (signed_by), nunca de un dato declarado.
    """
    store = store or get_store()
    client = client or get_client(store)
    eid, physician = _id(payload["encounter_id"]), _id(payload["physician_id"], "médico")
    base = f"soap/notes/{eid}"
    rec = _json(store, f"{base}/borrador.json")
    if rec["status"] in ("firmado", "rechazado"):
        raise ValueError(f"la nota ya está {rec['status']}")
    if physician != rec["practitioner_id"]:
        raise PermissionError("solo el profesional de la consulta puede firmar la nota")
    if payload.get("decision", "firmar") == "rechazar":
        rec["status"] = "rechazado"
        _put(store, f"{base}/borrador.json", rec)
        _audit(store, "rechazar", user=physician, principal=payload.get("signed_by", ""), encounter_id=eid, reason=payload.get("reason", ""))
        return {"status": "rechazado"}
    critical = [f for f in rec["findings"] if f["severity"] == "critico"]
    if critical and not payload.get("final_text"):
        raise ValueError("hay hallazgos críticos: corrija la nota (final_text) antes de firmar")
    if critical and not payload.get("acknowledged_critical"):
        raise ValueError("confirme que revisó los hallazgos críticos (acknowledged_critical = true)")
    text = payload.get("final_text") or rec["draft_text"]
    edited = round(1 - difflib.SequenceMatcher(None, rec["draft_text"], text).ratio(), 3)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    pid = rec["patient_id"]
    doc = client.create({
        "resourceType": "DocumentReference", "status": "current", "docStatus": "final",
        "type": {"coding": [{"system": "http://loinc.org", "code": "11506-3", "display": "Progress note"}], "text": "Nota de evolución SOAP"},
        "subject": {"reference": f"Patient/{pid}"}, "date": now, "author": [{"reference": f"Practitioner/{physician}"}],
        "authenticator": {"reference": f"Practitioner/{physician}"},
        "description": f"Nota SOAP de la consulta {eid}, borrador generado con IA desde el audio y firmado por el médico",
        "content": [{"attachment": {"contentType": "text/plain; charset=utf-8", "data": base64.b64encode(text.encode()).decode(), "creation": now}}]})
    note = SoapNote.model_validate(rec["note"])
    drafts = []
    if not payload.get("final_text"):  # si el médico editó el texto, las órdenes se registran en la HCE a mano
        for m in note.medications:
            drafts.append(client.create({"resourceType": "MedicationRequest", "status": "draft", "intent": "proposal", "subject": {"reference": f"Patient/{pid}"},
                                         "medicationCodeableConcept": {"text": m.name}, "requester": {"reference": f"Practitioner/{physician}"},
                                         "dosageInstruction": [{"text": " ".join(x for x in (m.dose, m.route, m.frequency, m.duration) if x)}]}).get("id"))
        for o in note.orders:
            drafts.append(client.create({"resourceType": "ServiceRequest", "status": "draft", "intent": "proposal", "subject": {"reference": f"Patient/{pid}"},
                                         "code": {"text": o.description}, "category": [{"text": o.kind}],
                                         "requester": {"reference": f"Practitioner/{physician}"}}).get("id"))
    deleted = _delete_audio(store, eid)
    rec["status"] = "firmado"
    _put(store, f"{base}/borrador.json", rec)
    _put(store, f"{base}/firmado.json", {"physician_id": physician, "signed_by": payload.get("signed_by", ""), "signed_at": now, "text": text, "edit_ratio": edited,
                                         "document_reference": f"DocumentReference/{doc.get('id')}", "order_drafts": drafts,
                                         "acknowledged_critical": bool(payload.get("acknowledged_critical"))})
    _audit(store, "firmar", user=physician, principal=payload.get("signed_by", ""), encounter_id=eid, edit_ratio=edited, critical=len(critical), audio_deleted=len(deleted))
    return {"status": "firmado", "document_reference": f"DocumentReference/{doc.get('id')}", "order_drafts": len(drafts),
            "edit_ratio": edited, "audio_deleted": deleted}


def run_purge_audio(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Programado (diario): borra el audio de consultas con más de audio_retention_days, firmadas o no."""
    store = store or get_store()
    days = int(payload.get("retention_days") or pipeline.rules()["audio_retention_days"])
    today = date.fromisoformat(payload["today"]) if payload.get("today") else date.today()
    deleted = []
    for k in store.list("soap/encounters/"):
        eid = k.rsplit("/", 1)[-1][:-5]
        meta = _json(store, k)
        if date.fromisoformat(meta["date"][:10]) <= today - timedelta(days=days):
            deleted += _delete_audio(store, eid)
    if deleted:
        _audit(store, "purgar_audio", user="sistema", deleted=deleted)
    return {"deleted": deleted}


def run_report_error(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    store = store or get_store()
    eid = _id(payload["encounter_id"])
    key = _put(store, f"soap/feedback/{_ts()}-{eid}.json", {"encounter_id": eid, "physician_id": payload.get("physician_id", _session["user"]),
                                                             "category": payload.get("category", "otro"), "description": str(payload.get("description", ""))[:2000]})
    return {"status": "registrado", "key": key, "sla_horas": 24}


# ------------------------------------------------------------------ herramientas
def generate_note(encounter_id: str) -> str:
    """Genera el borrador de la nota SOAP de una consulta ya transcrita, con evidencia y hallazgos del verificador.

    Args:
        encounter_id: identificador de la consulta.
    """
    return json.dumps(run_generate({"encounter_id": encounter_id}), ensure_ascii=False)


def explain_findings(encounter_id: str) -> str:
    """Hallazgos del verificador de un borrador de nota.

    Args:
        encounter_id: identificador de la consulta.
    """
    store = get_store()
    rec = _json(store, f"soap/notes/{_id(encounter_id)}/borrador.json")
    _audit(store, "consultar", encounter_id=encounter_id)
    return json.dumps({"status": rec["status"], "findings": rec["findings"]}, ensure_ascii=False)


def report_error(encounter_id: str, description: str, category: str = "otro") -> str:
    """Reporta un error en una nota generada; se revisa en 24 horas.

    Args:
        encounter_id: identificador de la consulta.
        description: qué estaba mal.
        category: alucinacion, omision, transcripcion, formato u otro.
    """
    return json.dumps(run_report_error({"encounter_id": encounter_id, "description": description, "category": category}), ensure_ascii=False)


def process_pending() -> str:
    """Normaliza las transcripciones terminadas y genera sus borradores (lo usa la tarea programada)."""
    return json.dumps(run_process({}), ensure_ascii=False)


def purge_audio() -> str:
    """Borra el audio de consultas que superaron la retención (lo usa la tarea programada)."""
    return json.dumps(run_purge_audio({}), ensure_ascii=False)


TOOLS = [generate_note, explain_findings, report_error, process_pending, purge_audio]
ADK_TOOLS = TOOLS
ACTIONS = {"transcribe": run_transcribe, "ingest": run_ingest, "process": run_process, "generate_note": run_generate,
           "purge_audio": run_purge_audio, "report_error": run_report_error}
# Fuera de ACTIONS y TOOLS a propósito (la ejecuta el médico con scripts/clinician.py y su identidad): run_sign


def prepare_session(payload: dict) -> None:
    _session["user"] = str(payload.get("user") or payload.get("user_id") or "desconocido")
