"""Definición del caso 23 para los runtimes.

Flujo por video (estado en video/state/<id>.json):
  recibido -> derechos y autorizaciones verificados -> audio extraído -> transcribiendo -> transcrito
  -> borrador (artículo, citas verificadas, capítulos, fotogramas candidatos, derivados) o revisar (hallazgos)
  -> validacion_invitados (si un invitado citado lo exige) -> APROBADO POR EL EDITOR (scripts/editor.py, su identidad)
  -> publicado como borrador o pendiente en el CMS (el editor, con su credencial)

El agente no aprueba, no publica y no registra respuestas de invitados: esas funciones no están en ACTIONS ni en TOOLS.

Almacenamiento:
  video/config/settings.yaml   guía de estilo, límites del artículo, SEO, canales, costos y presupuesto
  video/config/links.csv       catálogo de enlaces internos permitidos
  video/inbox/<id>.json        metadatos: derechos, participantes y autorizaciones (quote_consent, image_consent, quote_review)
  video/inbox/<archivo>        el video (mp4, mov, mkv o webm)
  video/audio/<id>.flac        audio para transcribir
  video/raw/<proveedor>/       salida del servicio de transcripción
  video/transcripts/<id>.json  transcripción normalizada con diarización
  video/drafts/<id>.json       capítulos, artículo, citas, fotogramas, derivados, hallazgos y versiones
  video/frames/<id>/           fotogramas candidatos (jpg)
  video/guest-review/<id>/     paquetes de validación de citas para invitados
  video/out/<id>/              paquete aprobado: artículo (md y html), YouTube, newsletter y redes
  video/audit/<fecha>/         quién procesó, aprobó, publicó o retiró
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

from agentkit import prompts
from agentkit.config import get_settings
from agentkit.documents import Document
from agentkit.guardrails import wrap_untrusted
from agentkit.providers import get_provider
from agentkit.search import BM25Index
from agentkit.storage import BlobStore, get_store

from . import article, chapters, derivatives, media, render, speakers, transcripts
from .schemas import Transcript

AGENT_NAME = "video-agent"
DESCRIPTION = "Videos a artículos de blog con citas verificadas literalmente, capítulos, fotogramas y piezas derivadas."
APPROVAL_REQUIRED: set[str] = set()  # aprobar, registrar invitados y publicar los hace el editor con scripts/editor.py
INSTRUCTIONS = prompts.load(__file__, "chat")
JSON = "application/json"
VIDEO_EXT = (".mp4", ".mov", ".mkv", ".webm", ".m4v")
_ID = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
_session: dict = {"user": "desconocido"}


def _now() -> datetime:
    return datetime.now(UTC)


def _id(v: str) -> str:
    if not _ID.match(v or ""):
        raise ValueError("identificador de video inválido: minúsculas, números y guiones")
    return v


def _get(store: BlobStore, key: str, default=None):
    try:
        return json.loads(store.get(key))
    except Exception:
        return default


def _put(store: BlobStore, key: str, obj) -> str:
    return store.put(key, json.dumps(obj, ensure_ascii=False, indent=2, default=str).encode(), JSON)


def _cfg(store: BlobStore) -> dict:
    return yaml.safe_load(store.get("video/config/settings.yaml"))


def _catalog(store: BlobStore) -> dict[str, str]:
    try:
        return {r["url"]: r["title"] for r in csv.DictReader(io.StringIO(store.get("video/config/links.csv").decode("utf-8")))}
    except Exception:
        return {}


def _audit(store: BlobStore, event: str, video_id: str, by: str, **extra) -> None:
    now = _now()
    _put(store, f"video/audit/{now:%Y-%m-%d}/{now:%H%M%S%f}-{event}-{video_id}.json", {"event": event, "video_id": video_id, "by": by, "at": now.isoformat(), **extra})


def _state(store: BlobStore, vid: str) -> dict:
    return _get(store, f"video/state/{vid}.json") or {"video_id": vid, "status": "recibido", "history": []}


def _save(store: BlobStore, st: dict, status: str | None = None, **event) -> dict:
    if status and status != st["status"]:
        st["history"].append({"at": _now().isoformat(), "from": st["status"], "to": status, **event})
        st["status"] = status
    _put(store, f"video/state/{st['video_id']}.json", st)
    return st


class Meter:
    """Cuenta caracteres enviados y recibidos por el modelo para estimar el costo por minuto de video."""

    def __init__(self, llm):
        self.llm, self.chars, self.calls = llm, 0, 0

    def generate_json(self, system, user, schema, model_id=None, max_tokens=4096):
        out = self.llm.generate_json(system, user, schema, model_id=model_id, max_tokens=max_tokens)
        self.chars += len(system) + len(user) + len(out.model_dump_json())
        self.calls += 1
        return out


# ------------------------------------------------------------------ metadatos y derechos
def validate_meta(meta: dict) -> list[str]:
    issues = []
    r = meta.get("rights") or {}
    if not r.get("confirmed") or not r.get("owner") or not r.get("confirmed_by"):
        issues.append("derechos sin confirmar: rights.owner, rights.confirmed y rights.confirmed_by son obligatorios")
    names = [s.get("name") for s in meta.get("speakers", [])]
    if not names or len(set(names)) != len(names):
        issues.append("speakers vacío o con nombres repetidos")
    for s in meta.get("speakers", []):
        missing = [k for k in ("quote_consent", "image_consent", "quote_review") if not isinstance(s.get(k), bool)]
        if missing:
            issues.append(f"{s.get('name')}: faltan autorizaciones explícitas ({', '.join(missing)})")
    if not str(meta.get("published_url", "")).startswith("https://"):
        issues.append("published_url debe ser https")
    if not str(meta.get("video_file", "")).lower().endswith(VIDEO_EXT):
        issues.append(f"video_file debe ser {', '.join(VIDEO_EXT)}")
    return issues


def _minutes_this_month(store: BlobStore) -> float:
    month = f"{_now():%Y-%m}"
    total = 0.0
    for k in store.list("video/state/"):
        st = _get(store, k) or {}
        if str(st.get("transcription_started_at", "")).startswith(month):
            total += st.get("duration_s", 0) / 60
    return total


# ------------------------------------------------------------------ etapas
def _start(store: BlobStore, st: dict, meta: dict, cfg: dict) -> dict:
    vid = st["video_id"]
    issues = validate_meta(meta)
    if issues:
        return _save(store, {**st, "issues": issues}, "bloqueado_derechos", reason="; ".join(issues))
    key = f"video/inbox/{meta['video_file']}"
    with tempfile.TemporaryDirectory() as tmp:
        local = store.download_to(key, Path(tmp) / Path(key).name)
        dur = media.duration_s(local)
        if dur / 60 > cfg["budget"]["max_video_minutes"]:
            return _save(store, {**st, "duration_s": dur}, "rechazado", reason=f"video de {dur / 60:.0f} minutos (máximo {cfg['budget']['max_video_minutes']})")
        if _minutes_this_month(store) + dur / 60 > cfg["budget"]["monthly_minutes"]:
            return _save(store, {**st, "duration_s": dur}, "en_espera_presupuesto", reason="presupuesto mensual de minutos agotado")
        if not media.has_audio(local):
            return _save(store, {**st, "duration_s": dur}, "rechazado", reason="el video no tiene audio")
        audio = media.extract_audio(local, Path(tmp) / f"{vid}.flac")
        store.put(f"video/audio/{vid}.flac", audio.read_bytes(), "audio/flac")
    provider = os.environ.get("TRANSCRIBE_PROVIDER", "sample" if get_settings().cloud == "local" else get_settings().cloud)
    terms = list(dict.fromkeys([*meta.get("vocabulary", []), *(s["name"] for s in meta["speakers"]), *cfg.get("vocabulary", [])]))
    if provider == "sample":
        job = "sample"
    else:
        audio_uri, out_uri = _uris(provider, vid)
        job = transcripts.start_job(provider, audio_uri, vid, out_uri, len(meta["speakers"]), meta.get("language", "es-US"), terms)
    st.update(duration_s=dur, provider=provider, job=job, transcription_started_at=_now().isoformat())
    _audit(store, "transcripcion_iniciada", vid, _session["user"], provider=provider, minutes=round(dur / 60, 1))
    return _save(store, st, "transcribiendo")


def _uris(provider: str, vid: str) -> tuple[str, str]:
    s = get_settings()
    if provider == "aws":
        return f"s3://{s.bucket}/video/audio/{vid}.flac", f"s3://{s.bucket}/video/raw/aws/{vid}.json"
    if provider == "gcp":
        return f"gs://{s.bucket}/video/audio/{vid}.flac", f"gs://{s.bucket}/video/raw/gcp/{vid}/"
    return f"{s.azure_storage_url.rstrip('/')}/{s.bucket}/video/audio/{vid}.flac", ""


def _collect(store: BlobStore, st: dict, meta: dict, cfg: dict) -> dict:
    vid, provider = st["video_id"], st["provider"]
    raw = None
    if provider in ("sample", "aws"):
        if provider == "aws":
            status = transcripts.aws_status(st["job"])
            if status == "FAILED":
                return _save(store, st, "error", reason="Amazon Transcribe informó FAILED")
            if status != "COMPLETED":
                return st
        raw = _get(store, f"video/raw/aws/{vid}.json")
    elif provider == "gcp":
        keys = [k for k in store.list(f"video/raw/gcp/{vid}/") if k.endswith(".json")]
        raw = _get(store, keys[0]) if keys else None
    elif provider == "azure":
        raw = _get(store, f"video/raw/azure/{vid}.json")
        if raw is None:
            raw = transcripts.azure_result(st["job"])
            if raw is not None:
                _put(store, f"video/raw/azure/{vid}.json", raw)
    if raw is None:
        return st
    terms = list(dict.fromkeys([*meta.get("vocabulary", []), *(s["name"] for s in meta["speakers"]), *cfg.get("vocabulary", [])]))
    t = transcripts.NORMALIZERS[provider](raw, vid, meta.get("language", "es-US"), terms)
    _put(store, f"video/transcripts/{vid}.json", t.model_dump())
    st["transcribed_at"] = _now().isoformat()
    return _save(store, st, "transcrito")


def _frames(store: BlobStore, vid: str, meta: dict, chs: list[dict], a: dict, cfg: dict) -> list[dict]:
    """Candidatos: inicio de cada capítulo (más 3 s) y momentos de las citas. Los aprueba el editor."""
    picks = [(c["start_s"] + 3, f"Capítulo: {c['title']}") for c in chs]
    picks += [(q["start_s"] + 1, f"{q['speaker']} en el minuto {media.ts(q['start_s'])}") for q in a["quotes"]]
    picks = sorted(picks)[: cfg["frames"]["max_candidates"]]
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        local = store.download_to(f"video/inbox/{meta['video_file']}", Path(tmp) / meta["video_file"])
        for n, (at, alt) in enumerate(picks):
            f = media.frame(local, at, Path(tmp) / f"{n}.jpg", cfg["frames"]["width"])
            key = f"video/frames/{vid}/{int(at):05d}.jpg"
            store.put(key, f.read_bytes(), "image/jpeg")
            section = min(n, max(len(a["sections"]) - 1, 0))
            out.append({"key": key, "file": Path(key).name, "at_s": round(at, 1), "alt": alt, "after_section": section, "approved": False})
    return out


def _draft(store: BlobStore, st: dict, meta: dict, cfg: dict, llm, note: str = "") -> dict:
    vid = st["video_id"]
    s = get_settings()
    t = Transcript.model_validate(_get(store, f"video/transcripts/{vid}.json"))
    meter = Meter(llm)
    people = {p["name"]: p for p in meta["speakers"]}
    mapping, map_issues, map_source = speakers.resolve(t, meta, meter, s.fast_model_id)
    names = {lab: speakers.display(lab, mapping) for lab in {x.speaker for x in t.segments}}
    chs, ch_issues = chapters.generate(t, names, cfg["chapters"], meter, s.fast_model_id)
    res = article.write(t, meta, mapping, people, chs, cfg, _catalog(store), meter, s.model_id, os.environ.get("AGENT_REVIEW_MODEL_ID") or s.fast_model_id, note)
    a = res["article"]
    frames = _frames(store, vid, meta, chs, a, cfg)
    der = derivatives.generate(a, meta, cfg, meter, s.fast_model_id) if not res["issues"] else {"derivatives": None, "issues": {}, "attempts": 0}
    prev = _get(store, f"video/drafts/{vid}.json") or {}
    draft = {
        "video_id": vid, "version": prev.get("version", 0) + 1, "created_at": _now().isoformat(), "editor_note": note,
        "speakers": {"mapping": mapping, "source": map_source, "issues": map_issues,
                     "unnamed": sorted(lab for lab in names if lab not in mapping)},
        "chapters": chs, "chapter_issues": ch_issues, "article": a, "issues": res["issues"], "notes": res["notes"], "autofix": res["autofix"],
        "words": res["words"], "frames": frames, "image_consent_all": all(p["image_consent"] for p in meta["speakers"]),
        "derivatives": der["derivatives"], "derivative_issues": der["issues"],
        "youtube": render.youtube_description(der["derivatives"]["youtube_description"], chs) if der["derivatives"] else chapters.youtube(chs),
    }
    _put(store, f"video/drafts/{vid}.json", draft)
    minutes = max(t.duration_s / 60, 0.01)
    prices = cfg["costs"]
    cost = {"minutes": round(minutes, 2), "llm_calls": meter.calls, "llm_chars": meter.chars,
            "transcription_usd": round(minutes * prices["transcription_usd_per_min"].get(st.get("provider", "sample"), 0), 4),
            "llm_usd": round(meter.chars / 1000 * prices["llm_usd_per_1k_chars"], 4)}
    cost["usd_per_minute"] = round((cost["transcription_usd"] + cost["llm_usd"]) / minutes, 4)
    st.update(drafted_at=_now().isoformat(), cost=cost, draft_version=draft["version"])
    pending_guests = sorted({q["speaker"] for q in a["quotes"] if q["review"] == "pendiente"})
    if draft["issues"] or len(chs) < cfg["chapters"]["min_count"]:
        status = "revisar"
    elif pending_guests:
        _guest_packets(store, vid, meta, a, t, mapping, pending_guests)
        status = "validacion_invitados"
    else:
        status = "borrador"
    _audit(store, "borrador", vid, _session["user"], version=draft["version"], issues=len(draft["issues"]))
    return _save(store, st, status, version=draft["version"])


def _guest_packets(store: BlobStore, vid: str, meta: dict, a: dict, t: Transcript, mapping: dict, guests: list[str]) -> None:
    segs = [{"idx": s.idx, "who": speakers.display(s.speaker, mapping), "text": s.text} for s in t.segments]
    for g in guests:
        qs = [q for q in a["quotes"] if q["speaker"] == g]
        slug = re.sub(r"[^a-z0-9]+", "-", transcripts._fold(g)).strip("-")
        store.put(f"video/guest-review/{vid}/{slug}.md", render.guest_packet(meta, g, qs, segs).encode(), "text/markdown")


# ------------------------------------------------------------------ acciones del agente
def run_process(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Programado: inicia lo nuevo, recoge transcripciones terminadas y redacta borradores. Idempotente."""
    store = store or get_store()
    cfg = _cfg(store)
    llm = llm or get_provider()
    only = _id(payload["video_id"]) if payload.get("video_id") else None
    done: dict[str, list[str]] = {"started": [], "collected": [], "drafted": [], "blocked": [], "waiting": []}
    for k in sorted(store.list("video/inbox/")):
        if not k.endswith(".json"):
            continue
        vid = Path(k).stem
        if only and vid != only or not _ID.match(vid):
            continue
        meta = _get(store, k)
        st = _state(store, vid)
        if st["status"] in ("recibido", "en_espera_presupuesto"):
            st = _start(store, st, meta, cfg)
            (done["started"] if st["status"] == "transcribiendo" else done["blocked"]).append(vid)
        if st["status"] == "transcribiendo":
            st = _collect(store, st, meta, cfg)
            (done["collected"] if st["status"] == "transcrito" else done["waiting"]).append(vid)
        if st["status"] == "transcrito" or st["status"] == "rehacer":
            st = _draft(store, st, meta, cfg, llm, note=st.pop("redo_note", ""))
            done["drafted"].append(f"{vid}: {st['status']}")
    return done


def run_status(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Estado de un video en el flujo: historial reciente, costo, observaciones y versión del borrador."""
    store = store or get_store()
    vid = _id(payload["video_id"])
    st = _state(store, vid)
    d = _get(store, f"video/drafts/{vid}.json") or {}
    return {"video_id": vid, "status": st["status"], "history": st["history"][-5:], "cost": st.get("cost"),
            "issues": d.get("issues", []), "quotes": len((d.get("article") or {}).get("quotes", [])), "version": d.get("version")}


def run_report(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """KPIs: videos, minutos, artículos aprobados, horas hasta la aprobación, exactitud de citas y costo por minuto."""
    store = store or get_store()
    # Sin mes, el que acaba de cerrar: la tarea programada corre el día 1
    month = payload.get("month") or f"{_now().replace(day=1) - timedelta(days=1):%Y-%m}"
    rows = [s for k in store.list("video/state/") if (s := _get(store, k)) and str(s.get("drafted_at", "")).startswith(month)]
    approved = [s for s in rows if s.get("approved_at")]
    hours = [(datetime.fromisoformat(s["approved_at"]) - datetime.fromisoformat(s["drafted_at"])).total_seconds() / 3600 for s in approved]
    minutes = sum(s.get("cost", {}).get("minutes", 0) for s in rows)
    usd = sum(s.get("cost", {}).get("transcription_usd", 0) + s.get("cost", {}).get("llm_usd", 0) for s in rows)
    rep = {"month": month, "videos": len(rows), "minutes": round(minutes, 1), "approved": len(approved), "published": sum(1 for s in rows if s.get("published_at")),
           "median_hours_to_approval": round(sorted(hours)[len(hours) // 2], 2) if hours else None,
           "estimated_usd": round(usd, 2), "usd_per_minute": round(usd / minutes, 4) if minutes else None,
           "quotes_rejected_by_guests": sum(s.get("guest_rejections", 0) for s in rows)}
    _put(store, f"video/reports/{month}.json", rep)
    return rep


# ------------------------------------------------------------------ funciones del editor (scripts/editor.py; fuera de ACTIONS y TOOLS)
def _need(approver: str) -> str:
    if not approver:
        raise PermissionError("las decisiones editoriales requieren la identidad de quien decide (scripts/editor.py)")
    return approver


def run_approve(payload: dict, store: BlobStore | None = None) -> dict:
    store = store or get_store()
    who, vid = _need(payload.get("approver", "")), _id(payload["video_id"])
    st, d = _state(store, vid), _get(store, f"video/drafts/{vid}.json")
    meta = _get(store, f"video/inbox/{vid}.json")
    if st["status"] != "borrador":
        raise ValueError(f"solo se aprueban borradores sin hallazgos ni validaciones pendientes (estado: {st['status']})")
    chosen = set(payload.get("frames", []))
    unknown = chosen - {f["file"] for f in d["frames"]}
    if unknown:
        raise ValueError(f"fotogramas inexistentes: {sorted(unknown)}")
    if chosen and not d["image_consent_all"] and not payload.get("confirm_no_people"):
        raise PermissionError("hay participantes sin autorización de imagen: confirme que los fotogramas elegidos no los muestran (--confirm-no-people)")
    for f in d["frames"]:
        f["approved"] = f["file"] in chosen
    a = d["article"]
    approved_frames = [{**f, "file": f"frames/{f['file']}"} for f in d["frames"] if f["approved"]]
    out = f"video/out/{vid}/"
    store.put(out + "article.md", render.markdown(a, meta["published_url"], approved_frames).encode(), "text/markdown")
    store.put(out + "article.html", render.to_html(a, meta["published_url"], approved_frames, _catalog(store)).encode(), "text/html; charset=utf-8")
    store.put(out + "youtube.txt", d["youtube"].encode(), "text/plain; charset=utf-8")
    if d["derivatives"]:
        store.put(out + "newsletter.md", render.newsletter(d["derivatives"]).encode(), "text/markdown")
        store.put(out + "social.json", render.social(d["derivatives"]).encode(), JSON)
    for f in d["frames"]:
        if f["approved"]:
            store.put(f"{out}frames/{f['file']}", store.get(f["key"]), "image/jpeg")
    d["approved_by"], d["approved_at"] = who, _now().isoformat()
    _put(store, f"video/drafts/{vid}.json", d)
    st["approved_at"] = d["approved_at"]
    _audit(store, "aprobado", vid, who, version=d["version"], frames=sorted(chosen))
    _save(store, st, "aprobado", by=who)
    return {"video_id": vid, "status": "aprobado", "package": out}


def run_redo(payload: dict, store: BlobStore | None = None) -> dict:
    """El editor pide una nueva versión con una indicación; el siguiente ciclo la redacta."""
    store = store or get_store()
    who, vid = _need(payload.get("approver", "")), _id(payload["video_id"])
    st = _state(store, vid)
    if st["status"] not in ("borrador", "revisar", "validacion_invitados"):
        raise ValueError(f"no se puede rehacer en estado {st['status']}")
    st["redo_note"] = str(payload.get("note", ""))[:1000]
    _audit(store, "rehacer", vid, who, note=st["redo_note"])
    return {"video_id": vid, "status": _save(store, st, "rehacer", by=who)["status"]}


def run_guest(payload: dict, store: BlobStore | None = None) -> dict:
    """Registra la respuesta de un invitado: aprueba sus citas o rechaza algunas (se quitan del artículo)."""
    store = store or get_store()
    who, vid = _need(payload.get("approver", "")), _id(payload["video_id"])
    st, d = _state(store, vid), _get(store, f"video/drafts/{vid}.json")
    if st["status"] != "validacion_invitados":
        raise ValueError(f"el video no espera validación de invitados (estado: {st['status']})")
    speaker, rejected = payload["speaker"], set(payload.get("rejected", []))
    mine = [q for q in d["article"]["quotes"] if q["speaker"] == speaker and q["review"] == "pendiente"]
    if not mine:
        raise ValueError(f"no hay citas pendientes de {speaker}")
    if unknown := rejected - {q["id"] for q in mine}:
        raise ValueError(f"citas que no son de {speaker}: {sorted(unknown)}")
    for q in mine:
        q["review"] = "rechazada" if q["id"] in rejected else "aprobada"
    d["article"]["quotes"] = [q for q in d["article"]["quotes"] if q["review"] != "rechazada"]
    st["guest_rejections"] = st.get("guest_rejections", 0) + len(rejected)
    _put(store, f"video/drafts/{vid}.json", d)
    _audit(store, "validacion_invitado", vid, who, speaker=speaker, rejected=sorted(rejected), evidence=payload.get("evidence", ""))
    pending = [q for q in d["article"]["quotes"] if q["review"] == "pendiente"]
    return {"video_id": vid, "pending": len(pending), "status": _save(store, st, "validacion_invitados" if pending else "borrador", by=who)["status"]}


def run_publish(payload: dict, store: BlobStore | None = None, client=None) -> dict:
    """Crea la entrada en WordPress (draft o pending) con los fotogramas aprobados. La credencial la lee el editor."""
    from agentkit.cms import wordpress, wordpress_media

    store = store or get_store()
    who, vid = _need(payload.get("approver", "")), _id(payload["video_id"])
    st, d = _state(store, vid), _get(store, f"video/drafts/{vid}.json")
    meta = _get(store, f"video/inbox/{vid}.json")
    if st["status"] != "aprobado":
        raise ValueError(f"solo se publica lo aprobado (estado: {st['status']})")
    status = payload.get("status", "draft")
    if status not in ("draft", "pending"):
        raise ValueError("estado inválido: draft o pending (la publicación final la hace el editor en el CMS)")
    urls, featured = {}, None
    for f in d["frames"]:
        if f["approved"]:
            m = wordpress_media(f"{vid}-{f['file']}", store.get(f["key"]), "image/jpeg", f["alt"], client=client)
            urls[f"frames/{f['file']}"] = m["url"]
            featured = featured or m["id"]
    frames = [{**f, "file": f"frames/{f['file']}"} for f in d["frames"] if f["approved"]]
    a = d["article"]
    res = wordpress(a["title"], render.to_html(a, meta["published_url"], frames, _catalog(store), urls), status=status, client=client,
                    excerpt=a["meta_description"], slug=a["slug"], featured_media=featured)
    st["published_at"], st["cms"] = _now().isoformat(), res
    _audit(store, "publicado_cms", vid, who, cms=res)
    _save(store, st, "publicado", by=who)
    return res


def run_withdraw(payload: dict, store: BlobStore | None = None) -> dict:
    """Retiro de autorización: quita las citas de un invitado o todo el material derivado del video."""
    store = store or get_store()
    who, vid = _need(payload.get("approver", "")), _id(payload["video_id"])
    st = _state(store, vid)
    speaker = payload.get("speaker")
    if speaker:
        d = _get(store, f"video/drafts/{vid}.json")
        before = len(d["article"]["quotes"])
        d["article"]["quotes"] = [q for q in d["article"]["quotes"] if q["speaker"] != speaker]
        _put(store, f"video/drafts/{vid}.json", d)
        _audit(store, "retiro_citas", vid, who, speaker=speaker, removed=before - len(d["article"]["quotes"]))
        if st["status"] in ("aprobado", "publicado"):
            _save(store, st, "rehacer", by=who, reason=f"retiro de autorización de {speaker}")
        return {"video_id": vid, "removed_quotes": before - len(d["article"]["quotes"])}
    removed = 0
    for prefix in (f"video/out/{vid}/", f"video/frames/{vid}/", f"video/guest-review/{vid}/", f"video/drafts/{vid}.json", f"video/transcripts/{vid}.json",
                   f"video/audio/{vid}.flac"):
        for k in store.list(prefix):
            store.delete(k)
            removed += 1
    _audit(store, "retiro_total", vid, who, removed=removed)
    _save(store, st, "retirado", by=who)
    return {"video_id": vid, "removed": removed}


# ------------------------------------------------------------------ herramientas de chat
def process_pending() -> str:
    """Procesa los videos nuevos o en curso: transcripción, borrador, citas verificadas y derivados."""
    return json.dumps(run_process({}), ensure_ascii=False)


def video_status(video_id: str) -> str:
    """Estado de un video, hallazgos y costo estimado."""
    try:
        return json.dumps(run_status({"video_id": video_id}), ensure_ascii=False, default=str)
    except ValueError as e:
        return str(e)


def list_videos() -> str:
    """Videos y su estado."""
    store = get_store()
    return json.dumps({Path(k).stem: (_get(store, k) or {}).get("status") for k in store.list("video/state/")}, ensure_ascii=False)


def search_archive(query: str) -> str:
    """Busca en las transcripciones del archivo y devuelve fragmentos con video, hablante y minuto."""
    store = get_store()
    docs, who = [], {}
    for k in store.list("video/transcripts/"):
        t = Transcript.model_validate(_get(store, k))
        mapping = ((_get(store, f"video/drafts/{t.video_id}.json") or {}).get("speakers") or {}).get("mapping", {})
        docs.append(Document(doc_id=t.video_id, pages={s.idx: s.text for s in t.segments}, metadata={}))
        who[t.video_id] = (t, mapping)
    if not docs:
        return "No hay transcripciones en el archivo."
    hits = BM25Index(docs).search(query, k=5)
    lines = []
    for h in hits:
        t, mapping = who[h.doc_id]
        s = t.segments[h.page]
        lines.append(f"{h.doc_id} minuto {media.ts(s.start_s)} ({speakers.display(s.speaker, mapping)}): {s.text}")
    return wrap_untrusted("\n".join(lines), "archivo_de_video")


def monthly_report(month: str = "") -> str:
    """KPIs del mes (AAAA-MM; "anterior": el que acaba de cerrar; vacío: el actual): videos, minutos, aprobados, horas hasta aprobar y costo por minuto."""
    if month == "anterior":
        return json.dumps(run_report({}), ensure_ascii=False)
    if month and not re.match(r"^\d{4}-\d{2}$", month):
        return "mes inválido: AAAA-MM o anterior"
    return json.dumps(run_report({"month": month or f"{_now():%Y-%m}"}), ensure_ascii=False)


TOOLS = [process_pending, video_status, list_videos, search_archive, monthly_report]
ADK_TOOLS = TOOLS
ACTIONS = {"process": run_process, "status": run_status, "report": run_report}
# Fuera de ACTIONS a propósito (las ejecuta el editor con scripts/editor.py): run_approve, run_redo, run_guest, run_publish, run_withdraw


def prepare_session(payload: dict) -> None:
    _session["user"] = str(payload.get("user") or "desconocido")[:120]
