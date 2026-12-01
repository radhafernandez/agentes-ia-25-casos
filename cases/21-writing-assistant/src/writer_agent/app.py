"""Definición del caso 21 para los runtimes.

Flujo editorial: brief -> investigación y esquema -> APROBACIÓN DEL ESQUEMA -> redacción -> verificación de hechos,
estilo, cumplimiento y similitud (con una ronda de corrección) -> revisión del editor en Word -> APROBACIÓN ->
versiones por canal -> APROBACIÓN DE CANALES -> publicación (borrador en el CMS por defecto).

Almacenamiento:
  writing/brand/style.yaml           guía de estilo verificable (la aprueba Comunicación)
  writing/brand/voice/*.md           piezas aprobadas que muestran la voz (ejemplos para el redactor)
  writing/knowledge/*                fuentes internas (fichas, casos, estudios)
  writing/briefs/<id>.yaml           brief
  writing/pieces/<id>/               state.json, passages.json, outline.json, draft.md, borrador.docx, checks.json,
                                     edits/<n>.md, canales.json, aprobacion-<alcance>.json, articulo.html, publicado.json
  writing/audit/<fecha>/             quién planificó, aprobó, editó o publicó
Aprobar el esquema, aprobar el artículo o los canales y publicar los ejecuta el editor con su identidad de la nube
(scripts/editor.py, agentkit.whoami): no son acciones del runtime ni herramientas del agente.
"""

from __future__ import annotations

import base64
import difflib
import json
import os
import re
from datetime import UTC, datetime

import yaml

from agentkit import prompts
from agentkit.config import get_settings
from agentkit.guardrails import injection_signals, wrap_untrusted
from agentkit.hitl import ApprovalRequest
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import channels, factcheck, publish, research, style
from .render import docx_with_comments, markdown_from_docx, to_html
from .schemas import Brief, ChannelSet, Draft, Outline

AGENT_NAME = "writer-agent"
DESCRIPTION = "Asistente editorial: investiga con fuentes internas, redacta en la voz de la marca, verifica hechos y estilo, y adapta a canales."
APPROVAL_REQUIRED: set[str] = set()  # aprobar y publicar no son herramientas del agente
INSTRUCTIONS = prompts.load(__file__, "chat")
_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_session: dict = {"user": "desconocido"}
JSON = "application/json"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _id(v) -> str:
    if not _ID.match(str(v or "")):
        raise ValueError("identificador inválido")
    return str(v)


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _put(store, key, obj):
    return store.put(key, json.dumps(obj, ensure_ascii=False, indent=2, default=str).encode(), JSON)


def _get(store, key, default=None):
    try:
        return json.loads(store.get(key))
    except Exception:
        return default


def _audit(store, event, user=None, **data):
    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    _put(store, f"writing/audit/{ts[:8]}/{ts}-{event}.json", {"event": event, "ts": ts, "user": user or _session["user"], **data})


def _style(store) -> dict:
    return yaml.safe_load(store.get("writing/brand/style.yaml"))


def _brief(store, brief_id: str) -> dict:
    return Brief(**yaml.safe_load(store.get(f"writing/briefs/{_id(brief_id)}.yaml"))).model_dump()


def _state(store, pid: str) -> dict:
    st = _get(store, f"writing/pieces/{_id(pid)}/state.json")
    if not st:
        raise FileNotFoundError("pieza no encontrada: ejecute plan con su brief")
    return st


def _set_state(store, pid: str, st: dict, status: str, **extra):
    st.update(status=status, updated_at=_now(), **extra)
    st.setdefault("history", []).append({"status": status, "at": st["updated_at"], "user": extra.get("by") or _session["user"]})
    _put(store, f"writing/pieces/{pid}/state.json", st)


def _models() -> tuple[str | None, str | None, str | None]:
    s = get_settings()
    return s.model_id, os.getenv("AGENT_REVIEW_MODEL_ID") or s.fast_model_id, s.fast_model_id


def _style_brief(st: dict) -> str:
    keys = ("brand", "address", "max_sentence_words", "banned_chars", "ban_emojis", "forbidden_terms", "preferred_terms", "products")
    return yaml.safe_dump({k: st.get(k) for k in keys}, allow_unicode=True, sort_keys=False)


def _all_checks(text: str, brief: dict, sty: dict, passages: dict, store, llm, review_model) -> tuple[list[dict], dict]:
    findings = style.check(text, sty, brief.get("domains"))
    facts, stats = factcheck.verify(text, passages, brief, sty, llm, review_model)
    # copia literal: de fuentes de terceros (plagio) y de piezas anteriores (contenido repetido); las fuentes propias se pueden reutilizar
    refs = {f"fuente de terceros {p['doc_id']} [{sid}]": p["text"] for sid, p in passages.items() if p.get("third_party")}
    refs.update({f"ejemplo {i + 1}": t for i, t in enumerate(research.voice_examples(store, brief, k=10))})
    findings += facts + factcheck.similarity(text, refs)
    if injection_signals(text):
        findings.append(style.Finding("cumplimiento", "alto", "texto_para_ia", "", "el texto contiene instrucciones dirigidas a la IA"))
    out = sorted((f.to_dict() for f in findings), key=lambda f: -style.SEVERITY[f["severity"]])
    stats["by_severity"] = {s: sum(f["severity"] == s for f in out) for s in style.SEVERITY}
    return out, stats


# ------------------------------------------------------------------ brief y esquema
def run_create_brief(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Registra un brief de contenido."""
    store = store or get_store()
    brief = Brief(**{**payload, "requested_by": payload.get("requested_by") or payload.get("user") or _session["user"]})
    store.put(f"writing/briefs/{brief.id}.yaml", yaml.safe_dump(brief.model_dump(), allow_unicode=True, sort_keys=False).encode(), "application/yaml")
    _audit(store, "crear_brief", payload.get("user"), brief_id=brief.id)
    return {"brief_id": brief.id}


def run_plan(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Investiga las fuentes del brief y propone el esquema del artículo con citas, para aprobación de un editor."""
    store = store or get_store()
    brief = _brief(store, payload["brief_id"])
    pid = brief["id"]
    passages = research.passages(store, brief)
    writer, _, _ = _models()
    llm = llm or get_provider()
    src = "\n".join(f"[{k}] ({v['doc_id']}) {v['text']}" for k, v in passages.items())
    out = llm.generate_json(prompts.load(__file__, "outline"),
                            "BRIEF:\n" + yaml.safe_dump(brief, allow_unicode=True) + "\nPASAJES:\n" + wrap_untrusted(src, "fuentes"),
                            Outline, model_id=writer, max_tokens=2500).model_dump()
    issues = []
    for sec in out["sections"]:
        for pt in sec["points"]:
            bad = [s for s in pt["source_ids"] if s not in passages]
            if bad:
                issues.append(f"punto «{pt['text'][:60]}»: fuentes inexistentes {bad}, se quitan")
                pt["source_ids"] = [s for s in pt["source_ids"] if s in passages]
    base = f"writing/pieces/{pid}"
    _put(store, f"{base}/passages.json", passages)
    _put(store, f"{base}/outline.json", out)
    st = _get(store, f"{base}/state.json") or {"piece_id": pid, "brief_id": pid, "created_at": _now()}
    _set_state(store, pid, st, "esquema_pendiente", outline_issues=issues)
    _audit(store, "planificar", payload.get("user"), piece_id=pid, passages=len(passages))
    return {"piece_id": pid, "status": "esquema_pendiente", "outline": out, "issues": issues, "passages": len(passages)}


def run_approve_outline(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """El editor aprueba (y puede ajustar) el esquema antes de redactar: el punto de control más barato."""
    store = store or get_store()
    pid = _id(payload["piece_id"])
    approver = (payload.get("approver") or "").strip()
    if not approver:
        raise PermissionError("aprobar el esquema requiere el nombre del editor")
    st = _state(store, pid)
    if st["status"] != "esquema_pendiente":
        raise ValueError(f"la pieza está en {st['status']}")
    if payload.get("outline"):
        passages = _get(store, f"writing/pieces/{pid}/passages.json")
        edited = Outline(**payload["outline"]).model_dump()
        for sec in edited["sections"]:
            for pt in sec["points"]:
                pt["source_ids"] = [s for s in pt["source_ids"] if s in passages]
        _put(store, f"writing/pieces/{pid}/outline.json", edited)
    _set_state(store, pid, st, "esquema_aprobado", outline_approved_by=approver, by=approver)
    _audit(store, "aprobar_esquema", approver, piece_id=pid)
    return {"piece_id": pid, "status": "esquema_aprobado"}


# ------------------------------------------------------------------ redacción y verificación
def run_draft(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Redacta el artículo desde el esquema aprobado y lo revisa contra la guía de estilo y las fuentes."""
    store = store or get_store()
    pid = _id(payload["piece_id"])
    st = _state(store, pid)
    if st["status"] not in ("esquema_aprobado", "borrador_en_revision"):
        raise PermissionError("redactar requiere el esquema aprobado por un editor")
    brief, sty = _brief(store, st["brief_id"]), _style(store)
    passages = _get(store, f"writing/pieces/{pid}/passages.json")
    outline = _get(store, f"writing/pieces/{pid}/outline.json")
    writer, reviewer, _ = _models()
    llm = llm or get_provider()
    src = "\n".join(f"[{k}] {v['text']}" for k, v in passages.items())
    voice = "\n\n---\n\n".join(research.voice_examples(store, brief))
    user = ("BRIEF:\n" + yaml.safe_dump(brief, allow_unicode=True) + "\nGUÍA DE ESTILO:\n" + _style_brief(sty)
            + "\nESQUEMA APROBADO:\n" + json.dumps(outline, ensure_ascii=False) + "\nPASAJES:\n" + wrap_untrusted(src, "fuentes")
            + "\nEJEMPLOS DE VOZ:\n" + wrap_untrusted(voice, "ejemplos"))
    d = llm.generate_json(prompts.load(__file__, "draft"), user, Draft, model_id=writer, max_tokens=6000)
    body, fixes = style.autofix(d.body_markdown, sty)
    findings, stats = _all_checks(body, brief, sty, passages, store, llm, reviewer)
    revised = False
    if any(f["severity"] in ("critico", "alto", "medio") for f in findings):
        r = llm.generate_json(prompts.load(__file__, "revise"), "BORRADOR:\n" + body + "\n\nHALLAZGOS:\n" + json.dumps(findings, ensure_ascii=False)
                              + "\n\nPASAJES:\n" + wrap_untrusted(src, "fuentes"), Draft, model_id=writer, max_tokens=6000)
        body, more = style.autofix(r.body_markdown, sty)
        fixes += more
        findings, stats = _all_checks(body, brief, sty, passages, store, llm, reviewer)
        revised = True
    base = f"writing/pieces/{pid}"
    store.put(f"{base}/draft.md", body.encode(), "text/markdown")
    store.put(f"{base}/borrador.docx", docx_with_comments(d.title, body, findings, passages), DOCX)
    _put(store, f"{base}/checks.json", {"findings": findings, "stats": stats, "autofixes": fixes, "revised": revised, "at": _now()})
    _set_state(store, pid, st, "borrador_en_revision", title=d.title, rounds=st.get("rounds", 0), words=len(body.split()))
    _audit(store, "redactar", payload.get("user"), piece_id=pid, findings=stats["by_severity"])
    return {"piece_id": pid, "status": "borrador_en_revision", "title": d.title, "words": len(body.split()), "findings": findings,
            "stats": stats, "autofixes": fixes, "revised": revised, "docx": f"{base}/borrador.docx"}


def run_record_edit(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """El editor sube su versión (Markdown o el Word con cambios): se vuelve a verificar y se mide cuánto cambió."""
    store = store or get_store()
    pid = _id(payload["piece_id"])
    editor = (payload.get("editor") or payload.get("user") or "").strip()
    if not editor:
        raise PermissionError("registrar una edición requiere el nombre del editor")
    st = _state(store, pid)
    if st["status"] not in ("borrador_en_revision", "aprobado"):
        raise ValueError(f"la pieza está en {st['status']}")
    title = payload.get("title") or st.get("title", "")
    if payload.get("docx_b64"):
        t, text = markdown_from_docx(base64.b64decode(payload["docx_b64"]))
        title = t or title
    else:
        text = payload.get("markdown") or ""
    if not text.strip():
        raise ValueError("texto vacío")
    brief, sty = _brief(store, st["brief_id"]), _style(store)
    passages = _get(store, f"writing/pieces/{pid}/passages.json")
    previous = store.get(f"writing/pieces/{pid}/draft.md").decode()
    _, reviewer, _ = _models()
    findings, stats = _all_checks(text, brief, sty, passages, store, llm or get_provider(), reviewer)
    n = st.get("rounds", 0) + 1
    base = f"writing/pieces/{pid}"
    store.put(f"{base}/edits/{n}.md", text.encode(), "text/markdown")
    store.put(f"{base}/draft.md", text.encode(), "text/markdown")
    store.put(f"{base}/borrador.docx", docx_with_comments(title, text, findings, passages), DOCX)
    change = round(1 - difflib.SequenceMatcher(None, previous, text).ratio(), 3)
    _put(store, f"{base}/checks.json", {"findings": findings, "stats": stats, "autofixes": [], "revised": False, "at": _now(), "edit_round": n})
    _set_state(store, pid, st, "borrador_en_revision", title=title, rounds=n, by=editor,
               edits=st.get("edits", []) + [{"round": n, "editor": editor, "change_ratio": change, "at": _now()}])
    _audit(store, "editar", editor, piece_id=pid, round=n, change_ratio=change)
    return {"piece_id": pid, "round": n, "change_ratio": change, "findings": findings, "stats": stats}


def run_check_text(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Revisión de cualquier texto contra la guía; con brief_id también contra sus fuentes."""
    store = store or get_store()
    sty = _style(store)
    text = payload.get("text") or ""
    if payload.get("brief_id"):
        brief = _brief(store, payload["brief_id"])
        passages = research.passages(store, brief)
        _, reviewer, _ = _models()
        findings, stats = _all_checks(text, brief, sty, passages, store, llm or get_provider(), reviewer)
    else:
        findings = [f.to_dict() for f in style.check(text, sty)]
        stats = {}
    fixed, fixes = style.autofix(text, sty)
    return {"findings": findings, "stats": stats, "autofixed_text": fixed if fixes else None, "autofixes": fixes}


# ------------------------------------------------------------------ aprobación, canales y publicación
def _open_blockers(checks: dict, legal_approver: str) -> list[str]:
    """Bloquean: todo hallazgo crítico (los regulados se liberan con aprobador legal) y los de hechos de severidad alta."""
    out = []
    for f in checks.get("findings", []):
        if not (f["severity"] == "critico" or (f["kind"] == "hecho" and f["severity"] == "alto")):
            continue
        if f["kind"] == "cumplimiento" and legal_approver:
            continue
        out.append(f"{f['rule']}: {f['message']}")
    return out


def run_approve(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Aprobación del editor. Hallazgos críticos de hechos bloquean siempre; los regulados exigen aprobador legal."""
    store = store or get_store()
    pid = _id(payload["piece_id"])
    scope = payload.get("scope", "articulo")
    approver = (payload.get("approver") or "").strip()
    legal = (payload.get("legal_approver") or "").strip()
    if not approver:
        raise PermissionError("aprobar requiere el nombre del editor")
    st = _state(store, pid)
    base = f"writing/pieces/{pid}"
    if scope == "articulo":
        if st["status"] != "borrador_en_revision":
            raise ValueError(f"la pieza está en {st['status']}")
        checks = _get(store, f"{base}/checks.json", {})
        artifact = f"{base}/draft.md"
        new_status = "aprobado"
    elif scope == "canales":
        if st["status"] != "canales_propuestos":
            raise ValueError("no hay versiones por canal pendientes")
        checks = _get(store, f"{base}/canales.json", {})
        artifact = f"{base}/canales.json"
        new_status = "canales_aprobados"
    else:
        raise ValueError("alcance inválido: articulo o canales")
    blockers = _open_blockers(checks, legal)
    if blockers:
        raise PermissionError("no se puede aprobar con hallazgos críticos abiertos: " + "; ".join(blockers[:5]))
    req = ApprovalRequest(case="21-writing-assistant", artifact_uri=artifact, approver_role="editor", summary=st.get("title", pid),
                          risk_flags=[f"{f['rule']}" for f in checks.get("findings", []) if f["severity"] in ("critico", "alto")])
    from agentkit.hitl import Decision

    req = req.decide(Decision.approved, by=approver, comment=f"legal: {legal}" if legal else None)
    store.put(f"{base}/aprobacion-{scope}.json", req.model_dump_json(indent=2).encode(), JSON)
    _set_state(store, pid, st, new_status, by=approver, **({"legal_approved_by": legal} if legal else {}))
    _audit(store, f"aprobar_{scope}", approver, piece_id=pid, legal=legal or None)
    return {"piece_id": pid, "status": new_status, "approved_by": approver}


_CHANNEL_OF = {"linkedin": "linkedin", "x_thread": "x", "instagram": "instagram", "email_subject": "email", "email_preheader": "email", "email_body": "email"}


def _only(cs: dict, wanted: list[str]) -> dict:
    return {k: (v if _CHANNEL_OF[k] in wanted else ([] if k == "x_thread" else "")) for k, v in cs.items()}


def run_adapt(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Adapta el artículo aprobado a los canales que pide el brief."""
    store = store or get_store()
    pid = _id(payload["piece_id"])
    st = _state(store, pid)
    if st["status"] not in ("aprobado", "canales_propuestos"):
        raise PermissionError("las versiones por canal salen del artículo aprobado")
    brief, sty = _brief(store, st["brief_id"]), _style(store)
    if not brief["channels"]:
        return {"piece_id": pid, "status": st["status"], "channels": {}, "note": "el brief no pide canales"}
    article = store.get(f"writing/pieces/{pid}/draft.md").decode()
    clean = re.sub(r"\s*\[S\d+\]", "", article)
    _, _, fast = _models()
    llm = llm or get_provider()
    ask = {k: v for k, v in sty.get("channels", {}).items() if k in brief["channels"]}
    base_user = "CANALES Y LÍMITES:\n" + json.dumps(ask, ensure_ascii=False) + "\nGUÍA:\n" + _style_brief(sty) + "\nCTA: " + brief.get("cta", "") \
        + "\nARTÍCULO APROBADO:\n" + wrap_untrusted(clean, "articulo")
    cs = llm.generate_json(prompts.load(__file__, "channels"), base_user, ChannelSet, model_id=fast, max_tokens=3000).model_dump()
    cs = _only(cs, brief["channels"])
    findings = channels.limits(cs, sty, clean)
    retried = False
    if findings:
        cs2 = llm.generate_json(prompts.load(__file__, "channels"), base_user + "\n\nCORRIGE ESTOS PROBLEMAS DE TU VERSIÓN ANTERIOR:\n"
                                + json.dumps([f.to_dict() for f in findings], ensure_ascii=False), ChannelSet, model_id=fast, max_tokens=3000).model_dump()
        cs = _only(cs2, brief["channels"])
        findings = channels.limits(cs, sty, clean)
        retried = True
    for k in ("linkedin", "instagram", "email_body", "email_subject", "email_preheader"):
        cs[k], _ = style.autofix(cs[k], sty)
    cs["x_thread"] = [style.autofix(p, sty)[0] for p in cs["x_thread"]]
    findings = [f.to_dict() for f in channels.limits(cs, sty, clean)]
    _put(store, f"writing/pieces/{pid}/canales.json", {"channels": cs, "findings": findings, "retried": retried, "at": _now()})
    _set_state(store, pid, st, "canales_propuestos")
    _audit(store, "adaptar", payload.get("user"), piece_id=pid, findings=len(findings))
    return {"piece_id": pid, "status": "canales_propuestos", "channels": cs, "findings": findings, "retried": retried}


def run_publish(payload: dict, store: BlobStore | None = None, llm=None, client=None) -> dict:
    store = store or get_store()
    pid = _id(payload["piece_id"])
    st = _state(store, pid)
    if st["status"] not in ("aprobado", "canales_propuestos", "canales_aprobados"):
        raise PermissionError("solo se publica un artículo aprobado por un editor")
    sty = _style(store)
    article = store.get(f"writing/pieces/{pid}/draft.md").decode()
    disclosure = sty.get("ai_disclosure", "") if payload.get("ai_disclosure", True) else ""
    html = to_html(st["title"], article, disclosure)
    base = f"writing/pieces/{pid}"
    store.put(f"{base}/articulo.html", html.encode(), "text/html")
    result = {"target": publish.target(), "html": f"{base}/articulo.html"}
    if publish.target() == "wordpress":
        result["wordpress"] = publish.wordpress(st["title"], html, payload.get("status", "draft"), payload.get("date"), client)
    if st["status"] == "canales_aprobados":
        cs = _get(store, f"{base}/canales.json")["channels"]
        rows = ["canal,orden,texto"] + [f"{k},1,{json.dumps(v, ensure_ascii=False)}" for k, v in cs.items() if isinstance(v, str) and v]
        rows += [f"x,{i},{json.dumps(p, ensure_ascii=False)}" for i, p in enumerate(cs.get("x_thread", []), 1)]
        store.put(f"{base}/canales.csv", ("\n".join(rows) + "\n").encode("utf-8-sig"), "text/csv")
        result["channels_csv"] = f"{base}/canales.csv"
    _put(store, f"{base}/publicado.json", {**result, "at": _now(), "by": payload.get("user") or _session["user"]})
    _set_state(store, pid, st, "publicado", published=result)
    _audit(store, "publicar", payload.get("user"), piece_id=pid, target=result["target"])
    return {"piece_id": pid, "status": "publicado", **result}


def run_report(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """KPIs editoriales: rondas de revisión, cambio del editor, afirmaciones verificadas y hallazgos por pieza."""
    store = store or get_store()
    rows = []
    for k in store.list("writing/pieces/"):
        if k.endswith("/state.json"):
            st = _get(store, k)
            chk = _get(store, k.replace("state.json", "checks.json"), {})
            stats = chk.get("stats", {})
            rows.append({"piece_id": st["piece_id"], "status": st["status"], "rounds": st.get("rounds", 0),
                         "editor_change": (st.get("edits") or [{}])[-1].get("change_ratio"),
                         "claims": stats.get("claims"), "verified": stats.get("verified"), "findings": stats.get("by_severity")})
    _put(store, f"writing/reports/{datetime.now(UTC):%Y-%m-%d}.json", rows)
    return {"pieces": rows}


# ------------------------------------------------------------------ herramientas del chat
def plan_piece(brief_id: str) -> str:
    """Investiga en las fuentes internas y propone el esquema de un brief para que el editor lo apruebe.

    Args:
        brief_id: identificador del brief en writing/briefs/.
    """
    return json.dumps(run_plan({"brief_id": brief_id}), ensure_ascii=False)


def write_draft(piece_id: str) -> str:
    """Redacta una pieza con el esquema aprobado y la verifica (hechos, estilo, cumplimiento, similitud).

    Args:
        piece_id: identificador de la pieza (igual al del brief).
    """
    out = run_draft({"piece_id": piece_id})
    return json.dumps({k: out[k] for k in ("piece_id", "status", "title", "words", "stats", "autofixes", "docx")} | {"findings": out["findings"][:15]},
                      ensure_ascii=False)


def check_text(text: str, brief_id: str = "") -> str:
    """Revisa un texto contra la guía de estilo y, si se indica un brief, contra sus fuentes.

    Args:
        text: texto en Markdown; las afirmaciones con datos deben llevar [S#] si se revisa contra fuentes.
        brief_id: brief cuyas fuentes se usan (opcional).
    """
    return json.dumps(run_check_text({"text": text, "brief_id": brief_id or None}), ensure_ascii=False)


def adapt_channels(piece_id: str) -> str:
    """Crea las versiones por canal (LinkedIn, X, Instagram, correo) de un artículo aprobado.

    Args:
        piece_id: identificador de la pieza.
    """
    return json.dumps(run_adapt({"piece_id": piece_id}), ensure_ascii=False)


def submit_edit(piece_id: str, markdown: str) -> str:
    """Registra la versión editada por el editor (Markdown con las marcas [S#]) y la vuelve a verificar.

    Args:
        piece_id: identificador de la pieza.
        markdown: texto completo editado.
    """
    out = run_record_edit({"piece_id": piece_id, "markdown": markdown, "editor": _session["user"]})
    return json.dumps({k: out[k] for k in ("piece_id", "round", "change_ratio", "stats")} | {"findings": out["findings"][:15]}, ensure_ascii=False)


def piece_status(piece_id: str) -> str:
    """Estado de una pieza, historial y resumen de hallazgos.

    Args:
        piece_id: identificador de la pieza.
    """
    store = get_store()
    st = _state(store, piece_id)
    chk = _get(store, f"writing/pieces/{_id(piece_id)}/checks.json", {})
    return json.dumps({"status": st["status"], "title": st.get("title"), "history": st.get("history", [])[-6:],
                       "findings": chk.get("stats", {}).get("by_severity")}, ensure_ascii=False)


TOOLS = [plan_piece, write_draft, check_text, submit_edit, adapt_channels, piece_status]
ADK_TOOLS = TOOLS
ACTIONS = {"create_brief": run_create_brief, "plan": run_plan, "draft": run_draft, "record_edit": run_record_edit,
           "check_text": run_check_text, "adapt": run_adapt, "report": run_report}
# Fuera de ACTIONS a propósito (las ejecuta el editor con scripts/editor.py): run_approve_outline, run_approve, run_publish


def prepare_session(payload: dict) -> None:
    _session["user"] = str(payload.get("user") or payload.get("user_id") or "desconocido")
