"""Acceso a SEC EDGAR: listado de filings, documentos y hechos XBRL (companyfacts).

Dos fuentes con la misma interfaz:
- EdgarClient: sec.gov y data.sec.gov. La SEC exige User-Agent con empresa y correo y como
  máximo 10 solicitudes por segundo. Configure SEC_USER_AGENT="Empresa contacto@empresa.com".
- StoreEdgarSource: espejo en el almacenamiento del caso (pruebas, redes sin salida a internet
  o archivo de auditoría). Estructura bajo el prefijo (por defecto edgar/):
      company_tickers.json
      submissions/CIK##########.json
      companyfacts/CIK##########.json
      archives/<cik sin ceros>/<accession sin guiones>/<documento>
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from html.parser import HTMLParser

SEC = "https://www.sec.gov"
DATA = "https://data.sec.gov"


class _Text(HTMLParser):
    BLOCK = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table"}

    def __init__(self):
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style") or (tag.startswith("ix:header")):
            self._skip += 1
        if tag in self.BLOCK:
            self.parts.append("\n")
        if tag in ("td", "th"):
            self.parts.append(" | ")

    def handle_endtag(self, tag):
        if tag in ("script", "style") or tag.startswith("ix:header"):
            self._skip = max(0, self._skip - 1)

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    """Texto plano de un documento HTML o iXBRL, con saltos de línea en bloques y celdas separadas por |."""
    p = _Text()
    p.feed(html)
    text = "".join(p.parts).replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


@dataclass
class Filing:
    cik: str
    form: str
    accession: str
    filing_date: str
    report_date: str
    primary_document: str

    @property
    def fiscal_year(self) -> int:
        """Año de la fecha de cierre del período reportado."""
        return int(self.report_date[:4])


class EdgarSource:
    def get_json(self, path: str) -> dict: ...
    def document(self, cik: str, accession: str, name: str) -> bytes: ...

    # ------------------------------------------------------------ operaciones comunes
    def cik(self, ticker: str) -> str:
        for row in self.get_json("company_tickers.json").values():
            if row["ticker"].upper() == ticker.upper():
                return str(row["cik_str"]).zfill(10)
        raise KeyError(f"Ticker no encontrado en EDGAR: {ticker}")

    def submissions(self, cik: str) -> dict:
        return self.get_json(f"submissions/CIK{cik}.json")

    def companyfacts(self, cik: str) -> dict:
        return self.get_json(f"companyfacts/CIK{cik}.json")

    def filings(self, cik: str, forms: tuple[str, ...] = ("10-K", "10-Q")) -> list[Filing]:
        """Filings recientes de los formularios pedidos, del más nuevo al más antiguo (sin enmiendas salvo que se pidan)."""
        r = self.submissions(cik)["filings"]["recent"]
        out = []
        for i, form in enumerate(r["form"]):
            if form in forms:
                out.append(Filing(cik, form, r["accessionNumber"][i], r["filingDate"][i], r["reportDate"][i], r["primaryDocument"][i]))
        return sorted(out, key=lambda f: f.filing_date, reverse=True)

    def find(self, cik: str, form: str, fiscal_year: int | None = None, period_end: str | None = None) -> Filing:
        for f in self.filings(cik, (form,)):
            if period_end and f.report_date != period_end:
                continue
            if fiscal_year and f.fiscal_year != int(fiscal_year):
                continue
            return f
        raise LookupError(f"No se encontró {form} para CIK {cik} (año {fiscal_year}, cierre {period_end})")

    def previous(self, filing: Filing) -> Filing | None:
        """Filing comparable anterior: el 10-K del año previo o el 10-Q del mismo trimestre del año previo."""
        target_month = filing.report_date[5:7]
        for f in self.filings(filing.cik, (filing.form,)):
            if f.report_date < filing.report_date and f.report_date[5:7] == target_month and f.fiscal_year == filing.fiscal_year - 1:
                return f
        return None

    def primary_text(self, filing: Filing) -> str:
        raw = self.document(filing.cik, filing.accession, filing.primary_document).decode("utf-8", errors="replace")
        return html_to_text(raw) if filing.primary_document.lower().endswith((".htm", ".html")) else raw

    def url(self, filing: Filing) -> str:
        return f"{SEC}/Archives/edgar/data/{int(filing.cik)}/{filing.accession.replace('-', '')}/{filing.primary_document}"


class EdgarClient(EdgarSource):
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
                with urllib.request.urlopen(req, timeout=60) as r:
                    self._last = time.monotonic()
                    return r.read()
            except urllib.error.HTTPError as e:
                if e.code in (429, 503) and attempt < 3:
                    time.sleep(2**attempt)
                    continue
                raise
        raise RuntimeError(f"No se pudo obtener {url}")

    def get_json(self, path: str) -> dict:
        base = SEC + "/files" if path == "company_tickers.json" else DATA + "/api/xbrl" if path.startswith("companyfacts/") else DATA
        return json.loads(self._get(f"{base}/{path}"))

    def document(self, cik: str, accession: str, name: str) -> bytes:
        return self._get(f"{SEC}/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{name}")


class StoreEdgarSource(EdgarSource):
    def __init__(self, store, prefix: str = "edgar/"):
        self.store, self.prefix = store, prefix

    def get_json(self, path: str) -> dict:
        return json.loads(self.store.get(self.prefix + path))

    def document(self, cik: str, accession: str, name: str) -> bytes:
        return self.store.get(f"{self.prefix}archives/{int(cik)}/{accession.replace('-', '')}/{name}")


def get_source(store=None) -> EdgarSource:
    """EDGAR_SOURCE=sec (por defecto) o store (espejo en el almacenamiento)."""
    if os.getenv("EDGAR_SOURCE", "sec") == "store":
        from .storage import get_store

        return StoreEdgarSource(store or get_store())
    return EdgarClient()
