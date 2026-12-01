"""Definición del caso 5 para los runtimes.

Almacenamiento:
  config/watchlist.yaml                 competidores, nivel (directo/indirecto), ticker, fuentes y RSS
  config/positioning.md                 posicionamiento propio (única fuente de "cómo ganamos")
  web/snapshots/<comp>/<fuente>/        instantáneas de texto y latest.json (hash)
  web/prices/<comp>/<fuente>/<ts>.json  precios y tarifas extraídos
  web/prices/changes/<comp>/<ts>.json   variaciones calculadas en código
  signals/<comp>/<ts>.jsonl             señales con impacto y cita
  benchmark/<comp>.json                 cifras XBRL del último 10-K (competidores listados en EE. UU.)
  digests/<fecha>/                      digest.docx, digest.xlsx, digest.json
"""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime, timedelta

from agentkit import prompts
from agentkit.providers import get_provider
from agentkit.search import BM25Index
from agentkit.sec import get_source
from agentkit.storage import BlobStore, get_store
from agentkit.xbrl import derive, select_facts

from . import pipeline
from .render import digest_docx, digest_xlsx
from .watch import HttpFetcher, StoreFetcher, load_watchlist, to_document

AGENT_NAME = "competitive-analysis-agent"
DESCRIPTION = "Vigila competidores (precios, productos, prensa), mide su desempeño financiero y produce battlecards."
APPROVAL_REQUIRED: set[str] = set()
INSTRUCTIONS = prompts.load(__file__, "chat")
_SLUG = re.compile(r"^[a-z0-9-]{2,60}$")


def _fetcher(store: BlobStore):
    if os.getenv("WEB_SOURCE", "http") == "store":
        return StoreFetcher(store)
    ua = os.getenv("CRAWLER_USER_AGENT")
    if not ua or "@" not in ua:
        raise RuntimeError("Configure CRAWLER_USER_AGENT con nombre del bot y correo de contacto.")
    return HttpFetcher(ua)


def _competitors(store: BlobStore):
    return load_watchlist(store.get("config/watchlist.yaml"))


def run_scan(payload: dict, store: BlobStore | None = None, llm=None, fetcher=None) -> dict:
    """Revisa las fuentes de los competidores (o de uno), detecta cambios y registra las señales."""
    store = store or get_store()
    comps = _competitors(store)
    if payload.get("competitor"):
        comps = [c for c in comps if c.slug == payload["competitor"]]
    return pipeline.scan(comps, fetcher or _fetcher(store), store, llm or get_provider(), payload.get("ts"))


def run_benchmark(payload: dict, store: BlobStore | None = None, source=None) -> dict:
    """Cifras del último 10-K de cada competidor con ticker (XBRL, sin modelo)."""
    store = store or get_store()
    source = source or get_source(store)
    out = {}
    for c in _competitors(store):
        if not c.ticker:
            continue
        try:
            cik = source.cik(c.ticker)
            f = source.filings(cik, ("10-K",))[0]
            cf = source.companyfacts(cik)
            facts = select_facts(cf, f.accession, f.report_date, f.form)
            prior = select_facts(cf, f.accession, f.report_date, f.form, prior=True)
            values = {k: v.value for k, v in facts.items()} | derive(facts, prior)
            data = {"ticker": c.ticker, "accession": f.accession, "period_end": f.report_date, "source": source.url(f), "values": values}
            store.put(f"benchmark/{c.slug}.json", json.dumps(data).encode(), "application/json")
            out[c.name] = {"period_end": f.report_date, "revenue": values.get("revenue"), "operating_margin": values.get("operating_margin")}
        except Exception as e:
            out[c.name] = {"error": str(e)[:200]}
    return out


def run_digest(payload: dict, store: BlobStore | None = None, llm=None, now: datetime | None = None) -> dict:
    """Genera el resumen de inteligencia competitiva de los últimos días, con benchmark actualizado si hace falta."""
    store = store or get_store()
    comps = _competitors(store)
    try:
        positioning = store.get("config/positioning.md").decode()
    except Exception:
        positioning = ""
    now = now or datetime.now(UTC)
    if payload.get("refresh_benchmark", True) and any(c.ticker for c in comps):
        stale = [c for c in comps if c.ticker and not store.list(f"benchmark/{c.slug}.json")]
        if stale or now.day <= 7:  # primera semana del mes: actualiza con el último 10-K
            try:
                run_benchmark({}, store)
            except Exception:  # sin acceso a EDGAR el digest continúa sin benchmark nuevo
                pass
    rep, meta = pipeline.digest(store, llm or get_provider(), comps, int(payload.get("days", 7)), positioning, now)
    base = f"digests/{now:%Y-%m-%d}"
    docx = store.put(f"{base}/digest.docx", digest_docx(rep, meta, f"Inteligencia competitiva al {now:%Y-%m-%d}"),
                     "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    store.put(f"{base}/digest.xlsx", digest_xlsx(meta), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    store.put(f"{base}/digest.json", rep.model_dump_json(indent=2).encode(), "application/json")
    return {"digest": docx, "signals": len(meta["signals"]), "price_changes": len(meta["changes"]),
            "highlights": len(rep.highlights), "unverified": len(meta["unverified"])}


# ------------------------------------------------------------------ herramientas
def list_signals(competitor: str = "", days: int = 30, impact: str = "") -> str:
    """Señales competitivas recientes con cita.

    Args:
        competitor: slug del competidor (ver watchlist) o vacío para todos.
        days: ventana en días.
        impact: alto, medio, bajo o vacío.
    """
    if competitor and not _SLUG.match(competitor):
        return "competidor inválido"
    sig = pipeline.load_signals(get_store(), datetime.now(UTC) - timedelta(days=days), competitor or None)
    return json.dumps([json.loads(s.model_dump_json()) for s in sig if not impact or s.impact == impact][:100], ensure_ascii=False)


def compare_pricing(product_keyword: str = "") -> str:
    """Último precio o tarifa publicado por cada competidor, opcionalmente filtrado por producto.

    Args:
        product_keyword: texto a buscar en el nombre del producto (ej. 'ahorro', 'tarjeta').
    """
    store = get_store()
    rows = []
    for key in store.list("web/snapshots/"):
        if not key.endswith("latest.json"):
            continue
        latest = json.loads(store.get(key))
        if not latest.get("prices_key"):
            continue
        for p in json.loads(store.get(latest["prices_key"])):
            if product_keyword.lower() in p["product"].lower():
                rows.append({"competitor": key.split("/")[2], "product": p["product"], "metric": p["metric"], "value": p["value"],
                             "unit": p["unit"], "conditions": p.get("conditions"), "as_of": latest["ts"], "citation": p["citation"]})
    return json.dumps(rows, ensure_ascii=False)


def get_benchmark() -> str:
    """Benchmark financiero (XBRL) de los competidores listados: ingresos, crecimiento y márgenes."""
    store = get_store()
    return json.dumps({k.split("/")[-1][:-5]: json.loads(store.get(k)) for k in store.list("benchmark/")}, ensure_ascii=False)


def search_snapshots(query: str, competitor: str = "", top_k: int = 5) -> str:
    """Busca en las instantáneas más recientes de las páginas vigiladas.

    Args:
        query: términos de búsqueda.
        competitor: slug del competidor o vacío.
        top_k: resultados (1 a 10).
    """
    store = get_store()
    docs = []
    for key in store.list(f"web/snapshots/{competitor}/" if competitor and _SLUG.match(competitor) else "web/snapshots/"):
        if key.endswith("latest.json"):
            latest = json.loads(store.get(key))
            comp, src = key.split("/")[2:4]
            docs.append(to_document(f"{comp}--{src}--{latest['ts']}", store.get(latest["key"]).decode()))
    if not docs:
        return "Sin instantáneas: ejecute la acción scan."
    return json.dumps([{"doc_id": h.doc_id, "page": h.page, "text": h.text[:1000]} for h in BM25Index(docs).search(query, max(1, min(top_k, 10)))], ensure_ascii=False)


def latest_digest() -> str:
    """Contenido del digest competitivo más reciente."""
    store = get_store()
    keys = sorted(k for k in store.list("digests/") if k.endswith("digest.json"))
    return store.get(keys[-1]).decode() if keys else "Aún no hay digest: ejecute la acción digest."


def scan_competitors() -> str:
    """Revisa las fuentes de todos los competidores y registra los cambios detectados."""
    return json.dumps(run_scan({}), ensure_ascii=False, default=str)


def weekly_digest(days: int = 7) -> str:
    """Genera el resumen de inteligencia competitiva de los últimos días (por defecto, 7).

    Args:
        days: ventana en días (1 a 31).
    """
    return json.dumps(run_digest({"days": max(1, min(int(days), 31))}), ensure_ascii=False, default=str)


TOOLS = [list_signals, compare_pricing, get_benchmark, search_snapshots, latest_digest]
# Google Cloud: Cloud Scheduler solo puede pedirle al agente que use una herramienta, por eso los lotes son herramientas aquí.
ADK_TOOLS = [*TOOLS, scan_competitors, weekly_digest]
ACTIONS = {"scan": run_scan, "digest": run_digest, "benchmark": run_benchmark}


def prepare_session(payload: dict) -> None:
    return None
