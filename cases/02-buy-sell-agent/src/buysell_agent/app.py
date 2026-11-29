"""Definición del caso 2 para los tres runtimes: herramientas, acciones e instrucciones.

Convenciones en el almacenamiento:
  coverage/universe.csv                 ticker,issuer,profile (buy|sell),source (edgar|storage)
  consensus/<TICKER>/<periodo>.json     {"revenue": ..., "eps_diluted": ..., ...}
  theses/<TICKER>.json                  tesis vigente (perfil buy, memoria de largo plazo)
  releases/<TICKER>/<archivo>.txt|pdf   comunicados de emisores sin EDGAR
  compliance/restricted_list.csv        ticker
  outputs/<perfil>/<TICKER>/<timestamp>/resultado.json | nota.docx | aprobacion.json
  state/last_seen.json                  último 8-K procesado por ticker
"""

from __future__ import annotations

import csv
import io
import json
import os
from datetime import datetime, timezone

from agentkit import prompts
from agentkit.config import get_settings
from agentkit.documents import Document, LocalPdfExtractor, TextExtractor
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import pipeline
from .compliance import BarrierStore, restricted_tickers
from .render import note_to_docx
from .schemas import Profile, Thesis

AGENT_NAME = "buy-sell-agent"
DESCRIPTION = "Analiza resultados trimestrales: thesis check (buy side) o borrador de nota (sell side)."
APPROVAL_REQUIRED: set[str] = set()


def _profile() -> Profile:
    return Profile(os.getenv("AGENT_PROFILE", "buy"))


def _store(store: BlobStore | None = None) -> BlobStore:
    return BarrierStore(store or get_store(), _profile())


INSTRUCTIONS = prompts.load(__file__, "chat", profile=_profile().value)


def _read_json(store: BlobStore, key: str, default=None):
    try:
        return json.loads(store.get(key))
    except Exception:
        return default


# ------------------------------------------------------------------ herramientas
def latest_earnings_release(ticker: str) -> str:
    """Obtiene el texto del comunicado de resultados más reciente de un ticker.

    Args:
        ticker: símbolo del emisor (ej. ACME).
    Returns:
        JSON con source, date y los primeros 6.000 caracteres del comunicado.
    """
    doc, meta = _load_release(ticker, _store())
    return json.dumps({**meta, "text": doc.text[:6000]}, ensure_ascii=False)


def get_consensus(ticker: str, period: str) -> str:
    """Consenso de analistas del periodo (revenue, eps_diluted, operating_income, ebitda).

    Args:
        ticker: símbolo del emisor.
        period: periodo, ej. Q3 FY2026.
    """
    data = _read_json(_store(), f"consensus/{ticker.upper()}/{period.replace(' ', '_')}.json", {})
    return json.dumps(data or {"aviso": "Sin consenso cargado para ese periodo."}, ensure_ascii=False)


def check_restricted(ticker: str) -> str:
    """Indica si el emisor está en la lista restringida de cumplimiento.

    Args:
        ticker: símbolo del emisor.
    """
    return json.dumps({"ticker": ticker.upper(), "restricted": ticker.upper() in restricted_tickers(_store())})


def analyze_release(ticker: str, period: str) -> dict:
    """Ejecuta el análisis completo del comunicado más reciente y deja el resultado pendiente de aprobación.

    Args:
        ticker: símbolo del emisor.
        period: periodo del comunicado, ej. Q3 FY2026.
    """
    return run_analysis({"ticker": ticker, "period": period})


def run_coverage_scan() -> dict:
    """Revisa nuevos comunicados de resultados de toda la cobertura del perfil y los analiza.
    Úsala solo cuando el usuario o el programador pidan ejecutar scan_coverage."""
    return scan_coverage({})


TOOLS = [latest_earnings_release, get_consensus, check_restricted, analyze_release]
ADK_TOOLS = TOOLS + [run_coverage_scan]


# ------------------------------------------------------------------ lógica
def _load_release(ticker: str, store: BlobStore) -> tuple[Document, dict]:
    keys = sorted(store.list(f"releases/{ticker.upper()}/"))
    if keys:
        key = keys[-1]
        data = store.get(key)
        doc = LocalPdfExtractor().extract(data, f"release-{ticker.lower()}") if key.endswith(".pdf") else TextExtractor().extract(data, f"release-{ticker.lower()}")
        return doc, {"source": f"storage:{key}", "date": None}
    from .edgar import EdgarClient

    client = EdgarClient()
    filings = client.earnings_8k(ticker, limit=1)
    if not filings:
        raise FileNotFoundError(f"Sin comunicados de resultados para {ticker}")
    f = filings[0]
    url, text = client.exhibit_99(f["cik"], f["accession"])
    doc = TextExtractor().extract(text.encode(), f"release-{ticker.lower()}")
    return doc, {"source": url, "date": f["date"], "accession": f["accession"]}


def run_analysis(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    profile = _profile()
    st = _store(store)
    ticker, period = payload["ticker"].upper(), payload["period"]
    release, meta = _load_release(ticker, st)
    consensus = _read_json(st, f"consensus/{ticker}/{period.replace(' ', '_')}.json", {}) or {}
    thesis = None
    if profile == Profile.buy:
        raw = _read_json(st, f"theses/{ticker}.json")
        if raw is None:
            raise FileNotFoundError(f"No hay tesis registrada en theses/{ticker}.json")
        thesis = Thesis.model_validate(raw)
    result = pipeline.analyze(release, ticker, consensus, profile, llm or get_provider(), thesis=thesis,
                              restricted=restricted_tickers(st), fast_model_id=get_settings().fast_model_id)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base = f"outputs/{profile.value}/{ticker}/{stamp}"
    uri = st.put(f"{base}/resultado.json", result.model_dump_json(indent=2).encode(), "application/json")
    if result.note is not None:
        uri = st.put(f"{base}/nota.docx", note_to_docx(result), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    approval = pipeline.approval_for(result, uri)
    st.put(f"{base}/aprobacion.json", approval.model_dump_json(indent=2).encode(), "application/json")
    return {"status": "pending_approval", "source": meta.get("source"), "artifact": uri,
            "verification_rate": result.verification_rate,
            "verdict": result.thesis_check.verdict if result.thesis_check else None,
            "compliance_blocked": result.compliance.blocked if result.compliance else None,
            "approval": json.loads(approval.model_dump_json())}


def scan_coverage(payload: dict | None = None, store: BlobStore | None = None, llm=None) -> dict:
    """Revisa EDGAR por nuevos 8-K de resultados en la cobertura del perfil y los analiza.
    Lo dispara el programador de cada nube (EventBridge Scheduler, Cloud Scheduler, Container Apps Job)."""
    from .edgar import EdgarClient

    st = _store(store)
    profile = _profile()
    rows = list(csv.DictReader(io.StringIO(st.get("coverage/universe.csv").decode("utf-8"))))
    state = _read_json(st, "state/last_seen.json", {}) or {}
    client, processed, errors = EdgarClient(), [], []
    for row in rows:
        if row.get("profile", profile.value) != profile.value or row.get("source", "edgar") != "edgar":
            continue
        t = row["ticker"].upper()
        try:
            new = client.earnings_8k(t, since=state.get(t), limit=1)
            if not new:
                continue
            period = row.get("next_period") or new[0]["date"]
            processed.append({t: run_analysis({"ticker": t, "period": period}, store=store, llm=llm)["status"]})
            state[t] = new[0]["date"]
        except Exception as exc:  # un emisor con error no detiene el resto
            errors.append({t: repr(exc)[:300]})
    st.put("state/last_seen.json", json.dumps(state).encode(), "application/json")
    return {"processed": processed, "errors": errors}


def prepare_session(payload: dict) -> None:
    """Sin estado por sesión: las herramientas leen del almacenamiento del perfil."""


ACTIONS = {"analyze_release": run_analysis, "scan_coverage": scan_coverage}
