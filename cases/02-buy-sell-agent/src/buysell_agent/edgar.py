"""Cliente mínimo de SEC EDGAR para comunicados de resultados (8-K Item 2.02, Exhibit 99.1).

La SEC exige un User-Agent con nombre y correo de contacto y un máximo de 10 solicitudes
por segundo. Configure SEC_USER_AGENT="Empresa contacto@empresa.com".
Para emisores locales sin EDGAR, cargue el comunicado al almacenamiento en
releases/<ticker>/<periodo>.pdf|txt y use analyze_release con release_key.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from html.parser import HTMLParser

SEC = "https://www.sec.gov"
DATA = "https://data.sec.gov"


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._skip = False

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip = True
        if tag in ("p", "div", "br", "tr", "li", "h1", "h2", "h3"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self._skip = False

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    p = _Text()
    p.feed(html)
    text = "".join(p.parts).replace("\xa0", " ")
    return re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t]+", " ", text)).strip()


class EdgarClient:
    def __init__(self, user_agent: str | None = None, min_interval: float = 0.15):
        self.ua = user_agent or os.getenv("SEC_USER_AGENT")
        if not self.ua or "@" not in self.ua:
            raise RuntimeError("Configure SEC_USER_AGENT con nombre de la empresa y correo de contacto.")
        self.min_interval = min_interval
        self._last = 0.0

    def _get(self, url: str) -> bytes:
        wait = self.min_interval - (time.monotonic() - self._last)
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(url, headers={"User-Agent": self.ua, "Accept-Encoding": "identity"})
        for attempt in range(4):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    self._last = time.monotonic()
                    return r.read()
            except urllib.error.HTTPError as e:
                if e.code in (429, 503) and attempt < 3:
                    time.sleep(2**attempt)
                    continue
                raise
        raise RuntimeError(f"No se pudo obtener {url}")

    def cik(self, ticker: str) -> str:
        data = json.loads(self._get(f"{SEC}/files/company_tickers.json"))
        for row in data.values():
            if row["ticker"].upper() == ticker.upper():
                return str(row["cik_str"]).zfill(10)
        raise KeyError(f"Ticker no encontrado en EDGAR: {ticker}")

    def earnings_8k(self, ticker: str, since: str | None = None, limit: int = 5) -> list[dict]:
        """8-K con Item 2.02 (resultados) más recientes. since = 'YYYY-MM-DD' opcional."""
        cik = self.cik(ticker)
        sub = json.loads(self._get(f"{DATA}/submissions/CIK{cik}.json"))["filings"]["recent"]
        out = []
        for i, form in enumerate(sub["form"]):
            if form != "8-K" or "2.02" not in (sub.get("items", [""] * len(sub["form"]))[i] or ""):
                continue
            if since and sub["filingDate"][i] <= since:
                continue
            out.append({"cik": cik, "accession": sub["accessionNumber"][i], "date": sub["filingDate"][i], "primary": sub["primaryDocument"][i]})
            if len(out) >= limit:
                break
        return out

    def exhibit_99(self, cik: str, accession: str) -> tuple[str, str]:
        """Devuelve (url, texto) del Exhibit 99.1 del 8-K; si no existe, el documento principal."""
        acc = accession.replace("-", "")
        base = f"{SEC}/Archives/edgar/data/{int(cik)}/{acc}"
        index = json.loads(self._get(f"{base}/index.json"))
        names = [i["name"] for i in index["directory"]["item"]]
        pick = next((n for n in names if re.search(r"ex-?99", n, re.I) and n.lower().endswith((".htm", ".html", ".txt"))), None)
        pick = pick or next(n for n in names if n.lower().endswith((".htm", ".html")))
        url = f"{base}/{pick}"
        raw = self._get(url).decode("utf-8", errors="replace")
        return url, html_to_text(raw) if pick.lower().endswith((".htm", ".html")) else raw
