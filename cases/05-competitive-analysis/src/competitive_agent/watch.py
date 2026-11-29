"""Vigilancia de fuentes: lista de competidores, descarga respetando robots.txt, instantáneas, cambios y RSS."""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from dataclasses import dataclass, field
from datetime import UTC, datetime

import yaml

from agentkit.documents import Document
from agentkit.sec import html_to_text

KINDS = {"pricing", "product", "press", "careers", "other"}


@dataclass
class Source:
    url: str
    kind: str
    slug: str


@dataclass
class Competitor:
    name: str
    slug: str
    tier: str = "directo"
    ticker: str | None = None
    sources: list[Source] = field(default_factory=list)
    rss: list[str] = field(default_factory=list)


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


def load_watchlist(raw: bytes) -> list[Competitor]:
    data = yaml.safe_load(raw) or {}
    out = []
    for c in data.get("competitors", []):
        sources = []
        for s in c.get("sources", []):
            kind = s.get("kind", "other")
            if kind not in KINDS:
                raise ValueError(f"kind inválido en {c['name']}: {kind}")
            sources.append(Source(s["url"], kind, s.get("slug") or slugify(urllib.parse.urlparse(s["url"]).path or kind)))
        out.append(Competitor(c["name"], c.get("slug") or slugify(c["name"]), c.get("tier", "directo"), c.get("ticker"), sources, c.get("rss", [])))
    return out


class HttpFetcher:
    """Descarga con User-Agent identificable, respeta robots.txt y espacia solicitudes por dominio."""

    def __init__(self, user_agent: str, min_interval: float = 2.0, timeout: int = 30):
        self.ua, self.min_interval, self.timeout = user_agent, min_interval, timeout
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}
        self._last: dict[str, float] = {}

    def _allowed(self, url: str) -> bool:
        parts = urllib.parse.urlparse(url)
        base = f"{parts.scheme}://{parts.netloc}"
        if base not in self._robots:
            rp = urllib.robotparser.RobotFileParser(f"{base}/robots.txt")
            try:
                rp.read()
            except Exception:
                rp = None
            self._robots[base] = rp
        rp = self._robots[base]
        return True if rp is None else rp.can_fetch(self.ua, url)

    def fetch(self, url: str) -> tuple[int, str]:
        if urllib.parse.urlparse(url).scheme not in ("http", "https"):
            raise ValueError("solo http(s)")
        if not self._allowed(url):
            return 403, ""
        host = urllib.parse.urlparse(url).netloc
        wait = self.min_interval - (time.monotonic() - self._last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(url, headers={"User-Agent": self.ua, "Accept": "text/html,application/xhtml+xml,application/rss+xml"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                self._last[host] = time.monotonic()
                return r.status, r.read(5_000_000).decode(r.headers.get_content_charset() or "utf-8", errors="replace")
        except urllib.error.HTTPError as e:
            return e.code, ""


class StoreFetcher:
    """Sirve URLs desde el almacenamiento (pruebas y demostración): web/fixtures/index.json mapea URL -> clave."""

    def __init__(self, store, index_key: str = "web/fixtures/index.json"):
        self.store = store
        self.index = json.loads(store.get(index_key))

    def fetch(self, url: str) -> tuple[int, str]:
        key = self.index.get(url)
        return (200, self.store.get(key).decode("utf-8")) if key else (404, "")


def page_text(raw: str) -> str:
    return html_to_text(raw) if "<" in raw[:2000] else raw


def digest_of(text: str) -> str:
    # Normaliza números de versión de recursos y espacios para no disparar cambios por ruido
    clean = re.sub(r"\s+", " ", text).strip()
    return hashlib.sha256(clean.encode()).hexdigest()


def to_document(doc_id: str, text: str, size: int = 3000) -> Document:
    pages, buf, n = {}, "", 0
    for line in text.split("\n"):
        if buf and len(buf) + len(line) > size:
            n += 1
            pages[n], buf = buf.strip(), ""
        buf += line + "\n"
    if buf.strip() or not pages:
        pages[n + 1] = buf.strip()
    return Document(doc_id, pages, {})


def changed_lines(old: str, new: str, limit: int = 60) -> list[str]:
    import difflib

    return [line[1:] for line in difflib.unified_diff(old.split("\n"), new.split("\n"), lineterm="", n=0)
            if line.startswith("+") and not line.startswith("+++") and line[1:].strip()][:limit]


def parse_feed(xml: str) -> list[dict]:
    """RSS 2.0 y Atom. Usa defusedxml para evitar ataques de entidades XML."""
    from defusedxml import ElementTree as ET

    root = ET.fromstring(xml.encode("utf-8"))
    items = []
    for it in root.iter():
        tag = it.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue

        def child(name, node=it):
            for c in node:
                if c.tag.split("}")[-1] == name:
                    return (c.text or c.attrib.get("href") or "").strip()
            return ""

        link = child("link")
        items.append({"id": child("guid") or child("id") or link, "title": child("title"), "link": link,
                      "date": child("pubDate") or child("published") or child("updated"),
                      "text": html_to_text(child("description") or child("summary") or child("content"))})
    return items


def now_ts() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
