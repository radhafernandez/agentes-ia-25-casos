"""Definición del caso 16 para los runtimes.

Almacenamiento:
  qa/scorecard.yaml                          ficha de calidad (criterios verificables)
  qa/inbox/chat/*.json                       chats y WhatsApp exportados del CCaaS
  qa/inbox/voice/<id>.json (+ audio)         metadatos de llamadas (agente, equipo, canal, inicio) y grabación estéreo
  qa/raw/<aws|gcp|azure>/<id>.json           salida del servicio de transcripción
  qa/transcripts/<id>.json                   transcripción normalizada (sin redactar: acceso restringido)
  qa/evaluations/<fecha>/<id>.json           evaluación con citas, marcas de tiempo y segmentos redactados
  qa/analytics/date=<fecha>/<id>.json        fila plana para BI (BigQuery, Athena/QuickSight, Fabric/Power BI)
  qa/alerts/<fecha>/<id>.json                incumplimientos críticos y riesgos (regulador, queja formal, dato sensible)
  qa/calibration/*.jsonl                     etiquetas de QA humano
  qa/reports/<semana>/                       equipo.xlsx, coaching/<agente>.docx, aprobacion.json, calibracion.xlsx
"""

from __future__ import annotations

import json
import re
from datetime import date, timedelta

from agentkit import prompts
from agentkit.hitl import ApprovalRequest
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import calibration, coaching
from . import scorecard as sc_mod
from .evaluate import evaluate
from .render import calibration_xlsx, coaching_docx, team_xlsx
from .schemas import Transcript
from .transcripts import NORMALIZERS, from_chat, start_job

AGENT_NAME = "qa-agent"
DESCRIPTION = "Evalúa interacciones del contact center contra la ficha de calidad con citas verificables y prepara coaching semanal."
APPROVAL_REQUIRED: set[str] = set()
INSTRUCTIONS = prompts.load(__file__, "chat")
_ID = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _id(v: str, what: str = "identificador") -> str:
    if not _ID.match(v or ""):
        raise ValueError(f"{what} inválido")
    return v


def _stem(key: str) -> str:
    return key.rsplit("/", 1)[-1].rsplit(".", 1)[0]


def _raw_id(key: str) -> str:
    """ID de interacción desde el nombre del archivo de salida de cada servicio (qa-<id>.json, <id>_transcript_<uuid>.json, ...)."""
    stem = _stem(key).removeprefix("qa-")
    return re.sub(r"\.(wav|mp3|flac|ogg|m4a|opus)$", "", re.split(r"_transcript|_\d+$", stem)[0], flags=re.I)


def _json(store: BlobStore, key: str):
    return json.loads(store.get(key))


def _put(store: BlobStore, key: str, obj) -> str:
    return store.put(key, json.dumps(obj, ensure_ascii=False, indent=2).encode(), "application/json")


def _scorecard(store: BlobStore) -> dict:
    return sc_mod.load(store.get("qa/scorecard.yaml"))


def run_ingest(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Normaliza chats y salidas de transcripción nuevas a qa/transcripts/."""
    store = store or get_store()
    done = {_stem(k) for k in store.list("qa/transcripts/")}
    new = []
    for k in store.list("qa/inbox/chat/"):
        if k.endswith(".json") and _stem(k) not in done:
            t = from_chat(_json(store, k))
            _put(store, f"qa/transcripts/{t.interaction_id}.json", t.model_dump())
            new.append(t.interaction_id)
    for provider, fn in NORMALIZERS.items():
        for k in store.list(f"qa/raw/{provider}/"):
            iid = _raw_id(k)
            if not k.endswith(".json") or iid in done:
                continue
            meta = _json(store, f"qa/inbox/voice/{iid}.json")
            t = fn(_json(store, k), {**meta, "interaction_id": iid})
            _put(store, f"qa/transcripts/{iid}.json", t.model_dump())
            new.append(iid)
    return {"ingested": sorted(new)}


def run_transcribe(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Inicia la transcripción por lotes de una grabación (la salida se normaliza luego con ingest)."""
    import os

    provider = os.environ.get("QA_TRANSCRIBE", "none")
    if provider == "none":
        raise ValueError("QA_TRANSCRIBE=none: cargue transcripciones ya normalizadas o configure aws, gcp o azure")
    iid = _id(payload["interaction_id"])
    job = start_job(provider, payload["audio_uri"], f"qa-{iid}", payload["output_uri"])
    return {"status": "en_proceso", "job": job, "provider": provider}


def run_nightly(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Programado: inicia transcripciones pendientes, normaliza lo que ya terminó y evalúa lo nuevo."""
    import os

    store = store or get_store()
    started = []
    provider = os.environ.get("QA_TRANSCRIBE", "none")
    if provider != "none":
        audio_prefix, raw_prefix = os.environ["QA_AUDIO_URI_PREFIX"].rstrip("/"), os.environ["QA_RAW_URI_PREFIX"].rstrip("/")
        done = {_raw_id(k) for k in store.list("qa/raw/")} | {_stem(k) for k in store.list("qa/jobs/")} | {_stem(k) for k in store.list("qa/transcripts/")}
        for k in store.list("qa/inbox/voice/"):
            iid = _stem(k)
            if k.endswith(".json") and iid not in done:
                meta = _json(store, k)
                job = start_job(provider, f"{audio_prefix}/qa/inbox/voice/{meta['audio']}", f"qa-{iid}", f"{raw_prefix}/qa/raw/{provider}/")
                _put(store, f"qa/jobs/{iid}.json", {"job": job, "provider": provider})
                started.append(iid)
    ingested = run_ingest({}, store)["ingested"]
    evaluated = run_evaluate({}, store, llm)["evaluated"]
    return {"transcriptions_started": started, "ingested": ingested, "evaluated": len(evaluated),
            "alerts": [e["interaction_id"] for e in evaluated if e["alert"]]}


def run_evaluate(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Evalúa una interacción (interaction_id) o todas las transcripciones sin evaluación (pending = true)."""
    store = store or get_store()
    llm = llm or get_provider()
    sc = _scorecard(store)
    evaluated = {_stem(k) for k in store.list("qa/evaluations/")}
    ids = [_id(payload["interaction_id"])] if payload.get("interaction_id") else [
        _stem(k) for k in store.list("qa/transcripts/") if k.endswith(".json") and _stem(k) not in evaluated]
    out = []
    for iid in sorted(ids):
        t = Transcript.model_validate(_json(store, f"qa/transcripts/{iid}.json"))
        rec = evaluate(t, sc, llm)
        day = (t.started_at or date.today().isoformat())[:10]
        _put(store, f"qa/evaluations/{day}/{iid}.json", rec)
        row = {k: rec[k] for k in ("interaction_id", "agent_id", "team", "channel", "started_at", "duration_s", "status", "score",
                                   "contact_reason", "resolution", "sentiment_end", "alert")}
        row.update({f"c_{x['criterion_id']}": x["answer"] for x in rec["results"]}, critical_fail=",".join(rec["critical_fail"]),
                   risks=",".join(sorted({r["type"] for r in rec["risks"]})))
        store.put(f"qa/analytics/date={day}/{iid}.json", (json.dumps(row, ensure_ascii=False) + "\n").encode(), "application/json")
        if rec["alert"]:
            _put(store, f"qa/alerts/{day}/{iid}.json", {k: rec[k] for k in ("interaction_id", "agent_id", "team", "started_at", "critical_fail",
                                                                             "critical_needs_human", "risks")})
        out.append({"interaction_id": iid, "score": rec["score"], "status": rec["status"], "critical_fail": rec["critical_fail"],
                    "alert": rec["alert"], "risks": [r["type"] for r in rec["risks"]]})
    return {"evaluated": out}


def _week_records(store: BlobStore, week_start: str, team: str = "") -> list[dict]:
    start = date.fromisoformat(week_start)
    days = {(start + timedelta(days=i)).isoformat() for i in range(7)}
    recs = [_json(store, k) for k in store.list("qa/evaluations/") if k.endswith(".json") and k.split("/")[-2] in days]
    return [r for r in recs if not team or r["team"] == team]


def run_weekly_report(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    store = store or get_store()
    llm = llm or get_provider()
    today = date.today()
    week = payload.get("week_start") or (today - timedelta(days=today.weekday() + 7)).isoformat()  # lunes de la semana anterior
    team = payload.get("team", "")
    recs = _week_records(store, week, team)
    if not recs:
        raise ValueError(f"sin evaluaciones en la semana {week}")
    sc = _scorecard(store)
    base = f"qa/reports/{week}{'-' + _id(team) if team else ''}"
    stats, issues, docs = {}, {}, {}
    by_agent: dict[str, list[dict]] = {}
    for r in recs:
        by_agent.setdefault(r["agent_id"], []).append(r)
    for agent, rs in sorted(by_agent.items()):
        c, iss, st = coaching.build(agent, rs, llm)
        stats[agent], issues[agent] = st, iss
        docs[agent] = store.put(f"{base}/coaching/{_id(agent)}.docx", coaching_docx(agent, week, c, st), DOCX)
    xlsx = store.put(f"{base}/equipo.xlsx", team_xlsx(stats, recs, sc["criteria"]), XLSX)
    approval = ApprovalRequest(case="16-call-center-qa", artifact_uri=f"{base}/coaching/", approver_role="supervisor",
                               summary=f"Coaching de {len(by_agent)} agentes, semana {week}",
                               risk_flags=[f"{a}: {len(i)} ajustes del verificador" for a, i in issues.items() if i])
    store.put(f"{base}/aprobacion.json", approval.model_dump_json(indent=2).encode(), "application/json")
    return {"status": "pending_approval", "report": xlsx, "coaching": docs, "issues": issues,
            "agents": {a: {k: s[k] for k in ("interactions", "avg_score", "critical_fails", "alerts")} for a, s in stats.items()}}


def run_calibrate(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Compara las evaluaciones del agente con las de los analistas de calidad y genera el reporte de calibración."""
    store = store or get_store()
    evals = {_stem(k): _json(store, k) for k in store.list("qa/evaluations/") if k.endswith(".json")}
    human = [json.loads(line) for k in store.list("qa/calibration/") if k.endswith(".jsonl")
             for line in store.get(k).decode().splitlines() if line.strip()]
    rep = calibration.compare(evals, human, _scorecard(store))
    key = store.put(f"qa/reports/calibracion-{date.today().isoformat()}.xlsx", calibration_xlsx(rep), XLSX)
    return {**rep, "report": key}


# ------------------------------------------------------------------ herramientas
def evaluate_interaction(interaction_id: str) -> str:
    """Evalúa una interacción contra la ficha de calidad y devuelve puntaje, criterios con cita y marca de tiempo, y riesgos.

    Args:
        interaction_id: identificador de la interacción en qa/transcripts/.
    """
    return json.dumps(run_evaluate({"interaction_id": interaction_id}), ensure_ascii=False)


def agent_summary(agent_id: str, week_start: str) -> str:
    """Resumen de un agente en una semana: interacciones, puntaje, cumplimiento por criterio y alertas.

    Args:
        agent_id: identificador del agente.
        week_start: lunes de la semana, AAAA-MM-DD.
    """
    recs = [r for r in _week_records(get_store(), week_start) if r["agent_id"] == _id(agent_id)]
    if not recs:
        return "Sin evaluaciones para ese agente en la semana."
    st = coaching.agent_stats(recs)
    return json.dumps({k: st[k] for k in ("interactions", "avg_score", "critical_fails", "alerts", "compliance")}, ensure_ascii=False)


def calibration_report() -> str:
    """Concordancia por criterio entre la evaluación automática y el QA humano, con los desacuerdos."""
    rep = run_calibrate({})
    return json.dumps({k: rep[k] for k in ("per_criterion", "objective_agreement", "subjective_agreement", "pending_review")}, ensure_ascii=False)


def process_pending() -> str:
    """Procesa la cola: inicia transcripciones pendientes, normaliza las terminadas y evalúa las interacciones nuevas."""
    return json.dumps(run_nightly({}), ensure_ascii=False)


def weekly_report(week_start: str = "") -> str:
    """Genera el reporte semanal y los borradores de coaching (requieren revisión del supervisor).

    Args:
        week_start: lunes de la semana AAAA-MM-DD; vacío = semana anterior.
    """
    out = run_weekly_report({"week_start": week_start} if week_start else {})
    return json.dumps({k: out[k] for k in ("status", "report", "agents")}, ensure_ascii=False)


TOOLS = [evaluate_interaction, agent_summary, calibration_report, process_pending, weekly_report]
ADK_TOOLS = TOOLS
ACTIONS = {"nightly": run_nightly, "ingest": run_ingest, "transcribe": run_transcribe, "evaluate": run_evaluate, "weekly_report": run_weekly_report,
           "calibrate": run_calibrate}


def prepare_session(payload: dict) -> None:
    return None
