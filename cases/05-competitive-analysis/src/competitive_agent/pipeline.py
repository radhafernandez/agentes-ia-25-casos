"""Pipelines del caso 5.

scan:   fuentes -> instantánea -> ¿cambió? (hash) -> extracción de señales y precios con cita (modelo)
        -> citas verificadas -> variaciones de precio e impacto (código) -> señales almacenadas.
digest: señales del período + variaciones + benchmark XBRL -> resumen y battlecards (modelo)
        -> afirmaciones verificadas contra las instantáneas -> Word y Excel.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

from agentkit import prompts
from agentkit.citations import Citation, normalize, parse_number, verify_all
from agentkit.documents import Document
from agentkit.guardrails import injection_signals, wrap_untrusted
from agentkit.providers import LLMProvider
from agentkit.storage import BlobStore
from agentkit.telemetry import step

from .schemas import DigestReport, PageExtraction, PriceChange, PricePoint, SignalType, StoredSignal
from .watch import Competitor, changed_lines, digest_of, now_ts, page_text, parse_feed, slugify, to_document

IMPACT = {
    SignalType.price_change: "alto", SignalType.new_product: "alto", SignalType.regulatory: "alto",
    SignalType.partnership: "medio", SignalType.feature: "medio", SignalType.leadership: "medio",
    SignalType.funding: "medio", SignalType.expansion: "medio", SignalType.hiring: "bajo", SignalType.other: "bajo",
}
LOWER = {"alto": "medio", "medio": "bajo", "bajo": "bajo"}
MAX_FEED_ITEMS = 10


def value_in_quote(value: float, quote: str) -> bool:
    """La cifra extraída debe aparecer en la cita (incluye cifras de un dígito como 5 %)."""
    return any((v := parse_number(raw)) is not None and abs(abs(v) - abs(value)) < 1e-9 for raw in re.findall(r"-?\d[\d.,]*", quote))


def impact_of(t: SignalType, tier: str) -> str:
    base = IMPACT[t]
    return base if tier == "directo" else LOWER[base]


def _P(name: str, **kw) -> str:
    return prompts.load(__file__, name, **kw)


def _block(doc: Document) -> str:
    return "\n\n".join(wrap_untrusted(f"doc_id={doc.doc_id} page={n}\n{t}", doc.doc_id) for n, t in sorted(doc.pages.items()))


def _cite_ok(c: Citation, doc: Document) -> bool:
    return c.doc_id == doc.doc_id and c.page in doc.pages and normalize(c.quote) in normalize(doc.pages[c.page])


def snapshot_key(doc_id: str) -> str:
    comp, src, ts = doc_id.split("--", 2)
    return f"web/snapshots/{comp}/{src}/{ts}.txt"


def _json(store: BlobStore, key: str, default):
    try:
        return json.loads(store.get(key))
    except Exception:
        return default


def _price_key(p: PricePoint) -> tuple[str, str, str]:
    return (normalize(p.product), normalize(p.metric), normalize(p.unit))


def price_changes(competitor: str, old: list[PricePoint], new: list[PricePoint], tol: float = 1e-9) -> list[PriceChange]:
    before = {_price_key(p): p for p in old}
    after = {_price_key(p): p for p in new}
    out = []
    for k, p in after.items():
        o = before.get(k)
        if o is None:
            out.append(PriceChange(competitor=competitor, product=p.product, metric=p.metric, unit=p.unit, old=None, new=p.value, delta=None, citation=p.citation))
        elif abs(o.value - p.value) > tol:
            out.append(PriceChange(competitor=competitor, product=p.product, metric=p.metric, unit=p.unit, old=o.value, new=p.value,
                                   delta=round(p.value - o.value, 6), citation=p.citation))
    for k, o in before.items():
        if k not in after:
            out.append(PriceChange(competitor=competitor, product=o.product, metric=o.metric, unit=o.unit, old=o.value, new=None, delta=None))
    return out


def _extract(llm: LLMProvider, doc: Document, kind: str, delta: list[str] | None, baseline: bool) -> tuple[PageExtraction, list[dict]]:
    mode = "linea_base" if baseline else "cambios"
    header = f"Tipo de fuente: {kind}. Modo: {mode}.\n"
    if delta:
        header += "Líneas nuevas o modificadas desde la última revisión:\n" + "\n".join(f"+ {d}" for d in delta) + "\n\n"
    ext = llm.generate_json(_P("extract_page"), header + _block(doc), PageExtraction, max_tokens=6000)
    bad: list[dict] = []
    ok_signals = []
    for s in ext.signals:
        if _cite_ok(s.citation, doc):
            ok_signals.append(s)
        else:
            bad.append({"doc_id": doc.doc_id, "summary": s.summary[:120]})
    ok_prices = []
    for p in ext.prices:
        if _cite_ok(p.citation, doc) and value_in_quote(p.value, p.citation.quote):
            ok_prices.append(p)
        else:
            bad.append({"doc_id": doc.doc_id, "price": f"{p.product} {p.metric} {p.value}"})
    return PageExtraction(signals=[] if baseline else ok_signals, prices=ok_prices), bad


def scan(competitors: list[Competitor], fetcher, store: BlobStore, llm: LLMProvider, ts: str | None = None) -> dict:
    ts = ts or now_ts()
    detected_at = datetime.strptime(ts, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC).isoformat()
    report = {"ts": ts, "changed": [], "unchanged": 0, "baseline": [], "signals": 0, "price_changes": 0, "errors": [], "invalid": [], "alerts": []}
    for comp in competitors:
        stored: list[StoredSignal] = []
        changes: list[PriceChange] = []
        for src in comp.sources:
            status, raw = fetcher.fetch(src.url)
            if status != 200:
                report["errors"].append({"competitor": comp.slug, "url": src.url, "status": status})
                continue
            text = page_text(raw)
            h = digest_of(text)
            latest_key = f"web/snapshots/{comp.slug}/{src.slug}/latest.json"
            prev = _json(store, latest_key, None)
            if prev and prev["hash"] == h:
                report["unchanged"] += 1
                continue
            doc_id = f"{comp.slug}--{src.slug}--{ts}"
            store.put(snapshot_key(doc_id), text.encode(), "text/plain")
            if (sig := injection_signals(text)):
                report["alerts"].append({"doc_id": doc_id, "signals": sig})
            doc = to_document(doc_id, text)
            delta = changed_lines(store.get(prev["key"]).decode(), text) if prev else None
            with step("extract_page", competitor=comp.slug, source=src.slug, baseline=prev is None):
                ext, bad = _extract(llm, doc, src.kind, delta, baseline=prev is None)
            report["invalid"] += bad
            prices_key = None
            if ext.prices:
                prices_key = f"web/prices/{comp.slug}/{src.slug}/{ts}.json"
                store.put(prices_key, json.dumps([json.loads(p.model_dump_json()) for p in ext.prices], ensure_ascii=False).encode(), "application/json")
                if prev and prev.get("prices_key"):
                    old = [PricePoint.model_validate(p) for p in _json(store, prev["prices_key"], [])]
                    changes += price_changes(comp.name, old, ext.prices)
            for s in ext.signals:
                if s.type == SignalType.price_change and src.kind == "pricing":
                    continue  # las variaciones de precio las calcula el código
                stored.append(StoredSignal(competitor=comp.name, source=src.slug, detected_at=detected_at, type=s.type, summary=s.summary,
                                           impact=impact_of(s.type, comp.tier), citation=s.citation, url=src.url))
            store.put(latest_key, json.dumps({"hash": h, "key": snapshot_key(doc_id), "ts": ts,
                                              "prices_key": prices_key or (prev or {}).get("prices_key")}).encode(), "application/json")
            (report["baseline"] if prev is None else report["changed"]).append(doc_id)

        for c in changes:
            if c.old is not None and c.new is not None:
                summary = f"{c.product}: {c.metric} pasó de {c.old:g} a {c.new:g} {c.unit}"
            elif c.new is not None:
                summary = f"{c.product}: nuevo {c.metric} de {c.new:g} {c.unit}"
            else:
                summary = f"{c.product}: dejó de publicar {c.metric} ({c.old:g} {c.unit})"
            if c.citation:
                stored.append(StoredSignal(competitor=comp.name, source="pricing", detected_at=detected_at, type=SignalType.price_change,
                                           summary=summary, impact=impact_of(SignalType.price_change, comp.tier), citation=c.citation, url=""))

        for feed in comp.rss:
            stored += _scan_feed(comp, feed, fetcher, store, llm, ts, detected_at, report)

        if stored:
            store.put(f"signals/{comp.slug}/{ts}.jsonl", ("\n".join(s.model_dump_json() for s in stored) + "\n").encode(), "application/x-ndjson")
        if changes:
            store.put(f"web/prices/changes/{comp.slug}/{ts}.json", json.dumps([json.loads(c.model_dump_json()) for c in changes], ensure_ascii=False).encode(), "application/json")
        report["signals"] += len(stored)
        report["price_changes"] += len(changes)
    return report


def _scan_feed(comp, feed, fetcher, store, llm, ts, detected_at, report) -> list[StoredSignal]:
    status, xml = fetcher.fetch(feed)
    if status != 200:
        report["errors"].append({"competitor": comp.slug, "url": feed, "status": status})
        return []
    items = parse_feed(xml)
    seen_key = f"web/rss/{comp.slug}/{slugify(feed)}.json"
    seen = _json(store, seen_key, None)
    store.put(seen_key, json.dumps(sorted({i["id"] for i in items} | set(seen or []))).encode(), "application/json")
    if seen is None:  # primera lectura: línea base, sin alertas
        report["baseline"].append(feed)
        return []
    out = []
    for item in [i for i in items if i["id"] not in set(seen)][:MAX_FEED_ITEMS]:
        doc_id = f"{comp.slug}--rss--{slugify(item['id'])[-40:]}"
        text = f"{item['title']}\n{item['date']}\n{item['text']}"
        store.put(snapshot_key(doc_id), text.encode(), "text/plain")
        if (sig := injection_signals(text)):
            report["alerts"].append({"doc_id": doc_id, "signals": sig})
        doc = to_document(doc_id, text)
        ext, bad = _extract(llm, doc, "press", None, baseline=False)
        report["invalid"] += bad
        report["changed"].append(doc_id)
        out += [StoredSignal(competitor=comp.name, source="rss", detected_at=detected_at, type=s.type, summary=s.summary,
                             impact=impact_of(s.type, comp.tier), citation=s.citation, url=item["link"]) for s in ext.signals]
    return out


def load_signals(store: BlobStore, since: datetime, competitor_slug: str | None = None) -> list[StoredSignal]:
    prefix = f"signals/{competitor_slug}/" if competitor_slug else "signals/"
    out = []
    for key in store.list(prefix):
        for line in store.get(key).decode().splitlines():
            if line.strip():
                s = StoredSignal.model_validate_json(line)
                if datetime.fromisoformat(s.detected_at) >= since:
                    out.append(s)
    return sorted(out, key=lambda s: ({"alto": 0, "medio": 1, "bajo": 2}[s.impact], s.competitor, s.detected_at))


def load_price_changes(store: BlobStore, since_ts: str) -> list[PriceChange]:
    out = []
    for key in store.list("web/prices/changes/"):
        if key.rsplit("/", 1)[-1][:16] >= since_ts[:16]:
            out += [PriceChange.model_validate(c) for c in json.loads(store.get(key))]
    return out


def digest(store: BlobStore, llm: LLMProvider, competitors: list[Competitor], days: int = 7, positioning: str = "", now: datetime | None = None) -> tuple[DigestReport, dict]:
    now = now or datetime.now(UTC)
    since = now - timedelta(days=days)
    signals = load_signals(store, since)
    changes = load_price_changes(store, since.strftime("%Y%m%dT%H%M%SZ"))
    bench = {c.name: _json(store, f"benchmark/{c.slug}.json", None) for c in competitors if c.ticker}
    corpus: dict[str, dict[int, str]] = {}
    for s in signals:
        if s.citation.doc_id not in corpus:
            try:
                corpus[s.citation.doc_id] = to_document(s.citation.doc_id, store.get(snapshot_key(s.citation.doc_id)).decode()).pages
            except Exception:
                continue
    payload = {
        "periodo": {"desde": since.date().isoformat(), "hasta": now.date().isoformat()},
        "competidores": [{"nombre": c.name, "nivel": c.tier} for c in competitors],
        "senales": [json.loads(s.model_dump_json()) for s in signals],
        "variaciones_precio": [json.loads(c.model_dump_json()) for c in changes],
        "benchmark_financiero": bench,
    }
    user = json.dumps(payload, ensure_ascii=False) + "\n\nPosicionamiento propio (fuente única para how_we_win):\n" + wrap_untrusted(positioning or "(no cargado)", "positioning")
    with step("digest", signals=len(signals)):
        rep = llm.generate_json(_P("digest"), user, DigestReport, max_tokens=8000)
    claims = rep.highlights + [m for b in rep.battlecards for m in b.their_moves]
    results = verify_all(claims, corpus)
    bad = {c.text for c, r in zip(claims, results, strict=True) if not r.verified}
    rep.highlights = [c for c in rep.highlights if c.text not in bad]
    for b in rep.battlecards:
        b.their_moves = [m for m in b.their_moves if m.text not in bad]
    meta = {"since": since.isoformat(), "signals": signals, "changes": changes, "benchmark": bench,
            "unverified": [{"text": c.text[:200], "reason": r.reason} for c, r in zip(claims, results, strict=True) if not r.verified]}
    return rep, meta
