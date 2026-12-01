"""Definición del caso 22 para los runtimes.

Ciclo: demanda -> plan (solo combinaciones con datos propios mínimos y demanda real) -> generación de bloques con
controles -> MUESTRA para revisión humana -> APROBACIÓN DEL LOTE por el dueño editorial (scripts/owner.py, su
identidad) -> publicación gradual (cupo diario) -> monitoreo con Search Console -> propuestas de mejorar o retirar,
que aplica el dueño.

Almacenamiento:
  seo/config/page_types.yaml        tipos de página, mínimos de datos, ritmo, grupo de control, muestreo
  seo/data/listings.csv             inventario (exportado del warehouse)
  seo/data/search_terms.csv         investigación de palabras clave
  seo/data/search_console.csv       desempeño por página (si no se usa la API)
  seo/pages/<page_id>.json          estado, datos, bloques, hallazgos e historial de cada página
  seo/batches/<id>.json             lote generado, muestra, revisión y aprobación
  seo/reports/<fecha>/              demanda, plan, monitoreo y propuestas
  seo/audit/<fecha>/                quién generó, aprobó, publicó o retiró
  sitio (SITE_BUCKET o seo/site/)   HTML, sitemap.xml, robots.txt, redirects.json
"""

from __future__ import annotations

import hashlib
import json
import os
import random
from datetime import UTC, datetime

import yaml

from agentkit import prompts
from agentkit.config import get_settings
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import batch, dataset, demand, generate, search_console, site
from .schemas import IntentClusters

AGENT_NAME = "seo-agent"
DESCRIPTION = "Páginas programáticas solo con datos propios: demanda, plan, bloques verificados, publicación gradual y monitoreo."
APPROVAL_REQUIRED: set[str] = set()  # aprobar lotes y aplicar retiros los hace el dueño editorial con scripts/owner.py
INSTRUCTIONS = prompts.load(__file__, "chat")
_session: dict = {"user": "desconocido"}
JSON = "application/json"
PAGE_TYPE = "tipo-operacion-sector"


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
    ts = _now().strftime("%Y%m%dT%H%M%S%fZ")
    _put(store, f"seo/audit/{ts[:8]}/{ts}-{event}.json", {"event": event, "ts": ts, "user": user or _session["user"], **data})


def _cfg(store) -> dict:
    return yaml.safe_load(store.get("seo/config/page_types.yaml"))


def page_id(data: dict) -> str:
    return f"{data['operation']}--{data['type']}--{dataset.slug(data['sector'])}"


def _pages(store) -> dict[str, dict]:
    return {p["page_id"]: p for p in (_get(store, k) for k in store.list("seo/pages/") if k.endswith(".json")) if p}


def _save_page(store, page: dict, status: str | None = None, **extra):
    if status:
        page["status"] = status
        page.setdefault("history", []).append({"status": status, "at": _now().isoformat(), **extra})
    _put(store, f"seo/pages/{page['page_id']}.json", page)


def site_store():
    """Destino del sitio: el bucket o contenedor del sitio (SITE_BUCKET) o seo/site/ en el almacenamiento del agente."""
    s = get_settings()
    bucket = os.getenv("SITE_BUCKET")
    if bucket and s.cloud == "aws":
        from agentkit.storage import S3Store

        return S3Store(bucket, s.aws_region), ""
    if bucket and s.cloud == "gcp":
        from agentkit.storage import GCSStore

        return GCSStore(bucket, s.gcp_project), ""
    if bucket and s.cloud == "azure":
        from agentkit.storage import AzureBlobStore

        return AzureBlobStore(os.environ["SITE_STORAGE_URL"], bucket), ""
    return get_store(), "seo/site/"


def _in_control(pid: str, pct: int) -> bool:
    return int(hashlib.sha256(pid.encode()).hexdigest(), 16) % 100 < pct


# ------------------------------------------------------------------ demanda y plan
def run_research(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Cruza el dataset con la demanda de búsqueda por sector, agrupa las intenciones restantes y guarda el reporte de demanda."""
    store = store or get_store()
    cfg = _cfg(store)
    listings = dataset.load_listings(store)
    sectors = sorted({r["sector"] for r in listings})
    dem, other = demand.load(store, cfg, sectors)
    clusters = []
    if other and payload.get("cluster", True):
        llm = llm or get_provider()
        out = llm.generate_json(prompts.load(__file__, "intents"), json.dumps(other[:200], ensure_ascii=False), IntentClusters,
                                model_id=get_settings().model_id, max_tokens=3000)
        known = {o["query"] for o in other}
        for c in out.clusters:
            qs = [q for q in c.queries if q in known]
            if qs:
                clusters.append({**c.model_dump(), "queries": qs, "volume": sum(o["volume"] for o in other if o["query"] in qs)})
    report = {"generated_at": _now().isoformat(), "combinations": len(dem), "matched_volume": sum(v["volume"] for v in dem.values()),
              "other_intents": clusters, "unmatched": len(other)}
    _put(store, f"seo/reports/{_now():%Y-%m-%d}/demanda.json",
         {**report, "demand": [{"type": t, "operation": o, "sector": s, **v} for (t, o, s), v in sorted(dem.items(), key=lambda kv: -kv[1]["volume"])]})
    return report


def run_plan(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Decide qué páginas crear, actualizar, marcar noindex o retirar. Sin datos mínimos y demanda real no hay página."""
    store = store or get_store()
    cfg = _cfg(store)
    pt = cfg["page_types"][PAGE_TYPE]
    listings = dataset.load_listings(store)
    sectors = sorted({r["sector"] for r in listings})
    dem, _ = demand.load(store, cfg, sectors)
    stats = dataset.combos(listings)
    pages = _pages(store)
    plan = {"create": [], "update": [], "noindex": [], "retire": [], "control": [], "skipped_low_data": 0, "skipped_low_demand": 0}
    seen = set()
    for key, s in stats.items():
        vol = dem.get(key, {}).get("volume", 0)
        pid = page_id(s)
        seen.add(pid)
        if s["active_listings"] < pt["min_active_listings"]:
            plan["skipped_low_data"] += 1
            if pid in pages and pages[pid]["status"] in ("publicada", "aprobada"):
                plan["retire"].append(pid)
            continue
        if vol < pt["min_monthly_volume"]:
            plan["skipped_low_demand"] += 1
            continue
        page = pages.get(pid) or {"page_id": pid, "url": site.page_url(cfg, pt, s), "created_at": _now().isoformat()}
        h = dataset.data_hash(s)
        page.update(volume=vol, indexable=s["active_listings"] >= pt["noindex_below"])
        if pid not in pages and _in_control(pid, int(cfg.get("control_group_pct", 0))):
            page.update(data=s, data_hash=h)
            _save_page(store, page, "control")
            plan["control"].append(pid)
            continue
        if pid not in pages or page["status"] in ("planificada", "rechazada"):
            page.update(data=s, data_hash=h)
            _save_page(store, page, "planificada")
            plan["create"].append(pid)
        elif page["status"] in ("generada", "aprobada") and page.get("data_hash") != h:
            # bloques redactados con datos que ya cambiaron: se vuelven a redactar y a revisar
            page.update(data=s, data_hash=h, blocks=None)
            _save_page(store, page, "planificada", reason="datos nuevos antes de publicar")
            plan["update"].append(pid)
        elif page["status"] == "publicada" and page.get("data_hash") != h and page.get("next_hash") != h:
            # la página publicada sigue mostrando su versión aprobada (datos y texto coherentes) hasta aprobar la nueva
            page.update(next_data=s, next_hash=h, needs_regeneration=True)
            _save_page(store, page)
            plan["update"].append(pid)
        else:
            _save_page(store, page)
        if not page["indexable"] and page["status"] != "control":
            plan["noindex"].append(pid)
    for pid, p in pages.items():  # combinaciones que ya no tienen inventario activo
        if pid not in seen and p["status"] in ("publicada", "aprobada"):
            plan["retire"].append(pid)
    for pid in plan["retire"]:
        _save_page(store, pages[pid], "retirar", reason="perdió los datos mínimos")
    _put(store, f"seo/reports/{_now():%Y-%m-%d}/plan.json", plan)
    _audit(store, "planificar", payload.get("user"), **{k: len(v) if isinstance(v, list) else v for k, v in plan.items()})
    return {k: (len(v) if isinstance(v, list) else v) for k, v in plan.items()} | {"create_ids": plan["create"][:20]}


# ------------------------------------------------------------------ generación y lote
def _others(pages: dict, exclude: str) -> dict[str, set]:
    return {pid: generate.trigrams(" ".join(p["blocks"].values())) for pid, p in pages.items()
            if pid != exclude and p.get("blocks") and p["status"] not in ("rechazada", "retirada")}


def _finish_batch(store, cfg: dict, done: list[str], user: str | None) -> dict:
    if not done:
        return {}
    bid = _now().strftime("%Y%m%dT%H%M%S")
    k = max(5, round(len(done) * cfg.get("sample_review_pct", 10) / 100))
    sample = sorted(random.Random(bid).sample(done, min(k, len(done))))
    b = {"batch_id": bid, "pages": done, "sample": sample, "status": "pendiente_revision", "created_at": _now().isoformat()}
    _put(store, f"seo/batches/{bid}.json", b)
    _audit(store, "generar_lote", user, batch=bid, pages=len(done))
    return b


def run_generate(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Redacta los bloques de las páginas planificadas o con datos nuevos (hasta `limit`) y arma un lote para revisión."""
    store = store or get_store()
    cfg = _cfg(store)
    pt = cfg["page_types"][PAGE_TYPE]
    pages = _pages(store)
    sectors = sorted({p["data"]["sector"] for p in pages.values() if p.get("data")})
    todo = [p for p in pages.values() if p["status"] == "planificada" or (p.get("needs_regeneration") and p["status"] == "publicada")]
    todo = sorted(todo, key=lambda p: -p.get("volume", 0))[: int(payload.get("limit", cfg.get("publish_per_day", 25) * 2))]
    llm = llm or get_provider()
    model = get_settings().fast_model_id
    done, rejected, calls = [], [], 0
    for p in todo:
        live = p["status"] == "publicada"
        data = p.get("next_data") or p["data"]
        blocks, issues, n = generate.write(data, cfg, pt, sectors, _others(pages, p["page_id"]), llm, model)
        calls += n
        if live:  # versión nueva de una página publicada: borrador hasta la aprobación; la publicada no cambia
            p.update(draft_blocks=None if issues else blocks, draft_issues=issues, needs_regeneration=False)
            _save_page(store, p, "publicada", event="regeneracion_rechazada" if issues else "regenerada")
            (rejected if issues else done).append(p["page_id"])
            continue
        p.update(blocks=blocks, issues=issues, generated_at=_now().isoformat(), needs_regeneration=False)
        if issues:
            _save_page(store, p, "rechazada", reason="; ".join(issues)[:300])
            rejected.append(p["page_id"])
        else:
            _save_page(store, p, "generada")
            done.append(p["page_id"])
        pages[p["page_id"]] = p
    b = _finish_batch(store, cfg, done, payload.get("user"))
    return {"generated": len(done), "rejected": rejected, "llm_calls": calls, "batch": b.get("batch_id"), "sample": b.get("sample", [])}


def run_batch_export(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Exporta las páginas planificadas al formato de lote de la nube (AGENT_CLOUD) para generar a menor costo."""
    store = store or get_store()
    cfg = _cfg(store)
    pt = cfg["page_types"][PAGE_TYPE]
    cloud = payload.get("cloud") or get_settings().cloud
    todo = [p for p in _pages(store).values() if p["status"] == "planificada"][: int(payload.get("limit", 10000))]
    items = [(p["page_id"], *generate.request(p["data"], cfg, pt)) for p in todo]
    key = f"seo/batch-io/{_now():%Y%m%dT%H%M%S}-{cloud}-input.jsonl"
    store.put(key, batch.export(cloud, items, payload.get("model") or get_settings().fast_model_id or "modelo").encode(), "application/jsonl")
    return {"input": key, "records": len(items), "cloud": cloud}


def run_batch_import(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Importa la salida del lote: cada página pasa por los mismos controles que la generación en línea."""
    store = store or get_store()
    cfg = _cfg(store)
    pt = cfg["page_types"][PAGE_TYPE]
    cloud = payload.get("cloud") or get_settings().cloud
    results = batch.parse(cloud, store.get(payload["output_key"]).decode("utf-8"))
    pages = _pages(store)
    sectors = sorted({p["data"]["sector"] for p in pages.values() if p.get("data")})
    done, rejected = [], []
    for pid, blocks in results.items():
        p = pages.get(pid)
        if not p or p["status"] != "planificada":
            continue
        issues = generate.check(blocks, p["data"], cfg, pt, sectors, _others(pages, pid))
        p.update(blocks=blocks, issues=issues, generated_at=_now().isoformat())
        _save_page(store, p, "rechazada" if issues else "generada", **({"reason": "; ".join(issues)[:300]} if issues else {}))
        (rejected if issues else done).append(pid)
        pages[pid] = p
    b = _finish_batch(store, cfg, done, payload.get("user"))
    return {"imported": len(done), "rejected": rejected, "batch": b.get("batch_id"), "sample": b.get("sample", [])}


def run_approve_batch(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Aprobación del dueño editorial tras revisar la muestra. No es acción del runtime: la llama scripts/owner.py."""
    store = store or get_store()
    approver = (payload.get("approver") or "").strip()
    if not approver:
        raise PermissionError("aprobar un lote requiere la identidad del dueño editorial")
    b = _get(store, f"seo/batches/{payload['batch_id']}.json")
    if not b:
        raise FileNotFoundError("lote no encontrado")
    if b["status"] != "pendiente_revision":
        raise ValueError(f"el lote está {b['status']}")
    rejected = set(payload.get("rejected", []))
    unknown = rejected - set(b["sample"])
    if unknown:
        raise ValueError(f"solo se rechazan páginas de la muestra revisada: {sorted(unknown)}")
    whole = len(rejected) / len(b["sample"]) > 0.2  # la muestra representa al lote: si falla más del 20 %, no se publica nada
    b.update(status="rechazado" if whole else "aprobado", reviewed_by=approver, rejected=sorted(rejected), reviewed_at=_now().isoformat())
    for pid in b["pages"]:
        p = _get(store, f"seo/pages/{pid}.json")
        ok = not whole and pid not in rejected
        if p and p["status"] == "generada":
            _save_page(store, p, "aprobada" if ok else "rechazada", by=approver,
                       **({} if ok else {"reason": f"lote {b['batch_id']} rechazado en la revisión por muestreo" if whole else "rechazada en la muestra"}))
        elif p and p["status"] == "publicada" and p.get("draft_blocks"):
            if ok:
                p.update(blocks=p["draft_blocks"], data=p.get("next_data") or p["data"], data_hash=p.get("next_hash") or p.get("data_hash"),
                         updated_version_at=_now().isoformat())
            for k in ("draft_blocks", "next_data", "next_hash"):
                p.pop(k, None)
            _save_page(store, p, "publicada", by=approver, event="version_aprobada" if ok else "version_rechazada")
        # otra situación (la página cambió de estado tras armar el lote, p. ej. datos nuevos): no se toca
    _put(store, f"seo/batches/{b['batch_id']}.json", b)
    _audit(store, "revisar_lote", approver, batch=b["batch_id"], status=b["status"], rejected=sorted(rejected))
    return {"batch_id": b["batch_id"], "status": b["status"], "rejected": sorted(rejected)}


# ------------------------------------------------------------------ publicación
def run_publish(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Publica páginas aprobadas dentro del cupo diario, aplica retiros y regenera índices, sitemap y robots."""
    store = store or get_store()
    cfg = _cfg(store)
    pt = cfg["page_types"][PAGE_TYPE]
    out, prefix = site_store()
    pages = _pages(store)
    listings = dataset.load_listings(store)
    by_combo: dict = {}
    for r in listings:
        if r["status"] == "activa":
            by_combo.setdefault((r["type"], r["operation"], r["sector"]), []).append(r)
    today = site.today()
    published_today = sum(1 for p in pages.values() if (p.get("published_at") or "")[:10] == today)
    quota = max(0, int(cfg.get("publish_per_day", 25)) - published_today)
    approved = sorted((p for p in pages.values() if p["status"] == "aprobada"), key=lambda p: -p.get("volume", 0))
    to_publish = approved[:quota]
    redirects = _get(out, f"{prefix}redirects.json", {}) or {}
    retired = []
    for p in pages.values():
        if p["status"] == "retirar":
            redirects[p["url"]] = site.hub_url(p["data"])
            out.put(f"{prefix}{p['url'].strip('/')}/index.html", site.redirect_page(cfg, redirects[p["url"]]).encode(), "text/html; charset=utf-8")
            _save_page(store, p, "retirada", by=payload.get("user") or "programado")
            retired.append(p["page_id"])
    new_ids = {p["page_id"] for p in to_publish}
    for p in to_publish:
        p["status"], p["published_at"] = "publicada", _now().isoformat()
    live = {pid: p for pid, p in pages.items() if p["status"] == "publicada"}
    for p in live.values():
        d = p["data"]
        links = [(f"{cfg['labels']['type_plural'][d['type']].capitalize()} en {cfg['labels']['operation'][d['operation']]} en {q['data']['sector']}", q["url"])
                 for q in live.values() if q["page_id"] != p["page_id"] and q["data"]["type"] == d["type"] and q["data"]["operation"] == d["operation"]]
        links = sorted(links)[:6] + [(f"{cfg['labels']['type_plural'][q['data']['type']].capitalize()} en {cfg['labels']['operation'][q['data']['operation']]} en {d['sector']}", q["url"])
                                     for q in live.values() if q["page_id"] != p["page_id"] and q["data"]["sector"] == d["sector"]][:4]
        html = site.render_page(cfg, pt, p, by_combo.get((d["type"], d["operation"], d["sector"]), []), links, p.get("indexable", True))
        out.put(f"{prefix}{p['url'].strip('/')}/index.html", html.encode(), "text/html; charset=utf-8")
        if p["page_id"] in new_ids:
            _save_page(store, p, "publicada", by=payload.get("user") or "programado")
        else:
            _save_page(store, p)
    hubs: dict = {}
    for p in live.values():
        d = p["data"]
        hubs.setdefault((d["operation"], d["type"]), []).append((d["sector"], p["url"], d["active_listings"]))
    for (op, ptype), children in hubs.items():
        out.put(f"{prefix}{op}/{ptype}/index.html", site.render_hub(cfg, op, ptype, sorted(children)).encode(), "text/html; charset=utf-8")
    lab = cfg["labels"]
    home = [(f"{lab['type_plural'][t].capitalize()} en {lab['operation'][op]}", f"/{op}/{t}/", len(ch)) for (op, t), ch in sorted(hubs.items())]
    out.put(f"{prefix}index.html", site.render_home(cfg, home).encode(), "text/html; charset=utf-8")
    out.put(f"{prefix}404.html", site.not_found(cfg).encode(), "text/html; charset=utf-8")
    entries = [(p["url"], (p.get("published_at") or today)[:10]) for p in live.values() if p.get("indexable", True)]
    entries += [(f"/{op}/{ptype}/", today) for op, ptype in hubs] + ([("/", today)] if hubs else [])
    out.put(f"{prefix}sitemap.xml", site.sitemap(cfg, entries).encode(), "application/xml")
    out.put(f"{prefix}robots.txt", site.robots(cfg).encode(), "text/plain")
    out.put(f"{prefix}redirects.json", json.dumps(redirects, ensure_ascii=False, indent=2).encode(), JSON)
    _audit(store, "publicar", payload.get("user"), published=[p["page_id"] for p in to_publish], retired=retired)
    return {"published": len(to_publish), "pending_approved": len(approved) - len(to_publish), "quota_left": quota - len(to_publish),
            "retired": retired, "live": len(live), "noindex": sum(1 for p in live.values() if not p.get("indexable", True))}


# ------------------------------------------------------------------ monitoreo
def run_monitor(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Propuestas de mejorar, fusionar o retirar según Search Console. Las aplica el dueño editorial (scripts/owner.py)."""
    store = store or get_store()
    perf = search_console.performance(store, int(payload.get("days", 28)))
    pages = _pages(store)
    now = _now()
    proposals, with_impr, live = [], 0, 0
    for p in pages.values():
        if p["status"] != "publicada":
            continue
        live += 1
        age = (now - datetime.fromisoformat(p["published_at"])).days
        m = perf.get(p["url"], {"clicks": 0, "impressions": 0, "ctr": 0.0, "position": 0.0})
        with_impr += m["impressions"] > 0
        if age >= 90 and m["impressions"] == 0:
            proposals.append({"page_id": p["page_id"], "action": "retirar", "reason": f"{age} días publicada sin impresiones", **m})
        elif age >= 28 and m["impressions"] >= 1000 and m["ctr"] < 0.015:
            proposals.append({"page_id": p["page_id"], "action": "mejorar_snippet",
                              "reason": f"CTR {m['ctr']:.1%} con {m['impressions']} impresiones: se reescribe la intro, que alimenta la meta descripción", **m})
        elif age >= 28 and 8 <= m["position"] <= 20 and m["impressions"] >= 1000:
            proposals.append({"page_id": p["page_id"], "action": "reforzar", "reason": f"posición media {m['position']:.1f}", **m})
    controls = [pid for pid, p in pages.items() if p["status"] == "control"]
    report = {"generated_at": now.isoformat(), "live": live, "with_impressions_pct": round(100 * with_impr / live, 1) if live else None,
              "clicks": sum(perf.get(p["url"], {}).get("clicks", 0) for p in pages.values() if p["status"] == "publicada"),
              "control_group": len(controls), "proposals": proposals}
    _put(store, f"seo/reports/{now:%Y-%m-%d}/monitoreo.json", report)
    return report


def run_apply_proposals(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """El dueño editorial acepta propuestas: retirar (sale del sitio y redirige) o regenerar. Lo llama scripts/owner.py."""
    store = store or get_store()
    approver = (payload.get("approver") or "").strip()
    if not approver:
        raise PermissionError("aplicar propuestas requiere la identidad del dueño editorial")
    applied = []
    for item in payload.get("accept", []):
        p = _get(store, f"seo/pages/{item['page_id']}.json")
        if not p or p["status"] != "publicada":
            continue
        if item["action"] == "retirar":
            _save_page(store, p, "retirar", by=approver, reason=item.get("reason", "propuesta de monitoreo"))
        elif item["action"] in ("mejorar_snippet", "reforzar"):
            p["needs_regeneration"] = True
            _save_page(store, p)
        applied.append(item)
    _audit(store, "aplicar_propuestas", approver, applied=applied)
    return {"applied": len(applied)}


def run_daily(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Tarea diaria: plan con el inventario del día, publicación de lo aprobado dentro del cupo y nuevo lote."""
    store = store or get_store()
    return {"plan": run_plan(payload, store, llm), "publish": run_publish(payload, store, llm), "generate": run_generate(payload, store, llm)}


# ------------------------------------------------------------------ herramientas
def research_demand() -> str:
    """Demanda de búsqueda por combinación y otras intenciones agrupadas (para nuevos tipos de página)."""
    return json.dumps(run_research({}), ensure_ascii=False)


def plan_pages() -> str:
    """Plan del día: páginas a crear, actualizar, marcar noindex o retirar, y grupo de control."""
    return json.dumps(run_plan({}), ensure_ascii=False)


def generate_pages(limit: int = 50) -> str:
    """Redacta y verifica los bloques de las páginas planificadas y arma un lote para revisión por muestreo.

    Args:
        limit: máximo de páginas en este lote.
    """
    return json.dumps(run_generate({"limit": limit}), ensure_ascii=False)


def publish_approved() -> str:
    """Publica las páginas aprobadas por el dueño editorial dentro del cupo diario y aplica retiros."""
    return json.dumps(run_publish({}), ensure_ascii=False)


def monitor_pages() -> str:
    """Desempeño en Search Console y propuestas de mejorar o retirar páginas (las decide el dueño editorial)."""
    return json.dumps(run_monitor({}), ensure_ascii=False)


def daily_cycle() -> str:
    """Ciclo diario programado: plan con el inventario del día, publicación de lo aprobado dentro del cupo y nuevo lote."""
    return json.dumps(run_daily({"user": "programado"}), ensure_ascii=False)


def page_status(page_id: str) -> str:
    """Estado, datos, bloques y hallazgos de una página.

    Args:
        page_id: identificador (operación--tipo--sector).
    """
    import re

    if not re.fullmatch(r"[a-z0-9-]{3,120}", page_id or ""):
        return json.dumps({"error": "identificador inválido"}, ensure_ascii=False)
    p = _get(get_store(), f"seo/pages/{page_id}.json")
    if not p:
        return json.dumps({"error": "página no encontrada"}, ensure_ascii=False)
    return json.dumps({k: p.get(k) for k in ("page_id", "url", "status", "volume", "indexable", "blocks", "issues", "history")}, ensure_ascii=False)


TOOLS = [research_demand, plan_pages, generate_pages, publish_approved, monitor_pages, daily_cycle, page_status]
ADK_TOOLS = TOOLS
ACTIONS = {"research": run_research, "plan": run_plan, "generate": run_generate, "publish": run_publish, "monitor": run_monitor,
           "daily": run_daily, "batch_export": run_batch_export, "batch_import": run_batch_import}
# Fuera de ACTIONS a propósito (las ejecuta el dueño editorial con scripts/owner.py): run_approve_batch, run_apply_proposals


def prepare_session(payload: dict) -> None:
    _session["user"] = str(payload.get("user") or payload.get("user_id") or "desconocido")
