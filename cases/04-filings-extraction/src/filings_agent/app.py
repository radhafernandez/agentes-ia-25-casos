"""Definición del caso 4 para los runtimes.

Almacenamiento:
  coverage/universe.csv                                ticker,forms   (ej. ACME,10-K;10-Q)
  filings/<TICKER>/<FORM>/<cierre>/                    extraction.json, filing.xlsx, facts.jsonl
  filings/<TICKER>/risk_cache/<accession>.json         factores de riesgo ya extraídos (idempotencia)
  statements/inbox/<archivo>.pdf|txt                   estados financieros de emisores sin XBRL
  statements/outputs/<doc_id>/                         statements.json, statements.xlsx, aprobacion.json
  edgar/...                                            espejo de EDGAR si EDGAR_SOURCE=store
"""

from __future__ import annotations

import csv
import io
import json
import re

from agentkit import prompts
from agentkit.documents import load_any
from agentkit.hitl import ApprovalRequest
from agentkit.providers import get_provider
from agentkit.search import BM25Index
from agentkit.sec import EdgarSource, Filing, get_source
from agentkit.storage import BlobStore, get_store

from . import pipeline
from .render import facts_jsonl, filing_xlsx, statements_xlsx
from .schemas import FilingExtraction, RiskFactor

AGENT_NAME = "filings-extraction-agent"
DESCRIPTION = "Extrae cifras XBRL, factores de riesgo y MD&A de 10-K/10-Q y estados financieros en PDF."
APPROVAL_REQUIRED: set[str] = set()
INSTRUCTIONS = prompts.load(__file__, "chat", scope="emisores SEC y estados financieros en PDF")
_TICKER = re.compile(r"^[A-Za-z][A-Za-z0-9.\-]{0,9}$")
_FORMS = {"10-K", "10-Q", "10-K/A", "10-Q/A", "20-F"}
_session: dict = {}


def _ticker(t: str) -> str:
    if not _TICKER.match(t or ""):
        raise ValueError("ticker inválido")
    return t.upper()


def _form(f: str) -> str:
    if f not in _FORMS:
        raise ValueError(f"form debe ser uno de {sorted(_FORMS)}")
    return f


def _risk_cache(store: BlobStore, ticker: str):
    def get(f: Filing) -> list[RiskFactor] | None:
        try:
            return [RiskFactor.model_validate(r) for r in json.loads(store.get(f"filings/{ticker}/risk_cache/{f.accession}.json"))]
        except Exception:
            return None

    def put(f: Filing, risks: list[RiskFactor]) -> None:
        store.put(f"filings/{ticker}/risk_cache/{f.accession}.json", json.dumps([json.loads(r.model_dump_json()) for r in risks], ensure_ascii=False).encode(), "application/json")

    return get, put


def run_extract_filing(payload: dict, store: BlobStore | None = None, llm=None, source: EdgarSource | None = None) -> dict:
    """Extrae estados financieros (XBRL) y factores de riesgo de un 10-K o 10-Q y guarda JSON, Excel y hechos citables."""
    store = store or get_store()
    source = source or get_source(store)
    ticker, form = _ticker(payload["ticker"]), _form(payload.get("form", "10-K"))
    get, put = _risk_cache(store, ticker)
    x = pipeline.extract_filing(source, ticker, form, llm or get_provider(), payload.get("fiscal_year"), payload.get("period_end"), get, put)
    base = f"filings/{ticker}/{form.replace('/', '')}/{x.period_end}"
    store.put(f"{base}/extraction.json", x.model_dump_json(indent=2).encode(), "application/json")
    xlsx = store.put(f"{base}/filing.xlsx", filing_xlsx(x), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    store.put(f"{base}/facts.jsonl", facts_jsonl(x), "application/x-ndjson")
    failed = [c.name for c in x.checks if not c.passed]
    _session["last"] = x
    return {
        "status": "needs_review" if failed or x.invalid_citations or x.security_alerts else "ok",
        "workbook": xlsx, "accession": x.accession, "period_end": x.period_end, "facts": len(x.facts),
        "risk_factors": len(x.risk_factors), "new_risks": x.risk_diff.new, "removed_risks": x.risk_diff.removed,
        "failed_checks": failed, "invalid_citations": len(x.invalid_citations),
    }


def load_doc(store: BlobStore, key: str):
    return load_any(key, store.get(key))


def run_extract_statements(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    store = store or get_store()
    key = payload["key"]
    if not key.startswith("statements/inbox/") or ".." in key:
        raise ValueError("key debe estar bajo statements/inbox/")
    doc = load_doc(store, key)
    res = pipeline.extract_statements(doc, llm or get_provider())
    base = f"statements/outputs/{doc.doc_id}"
    store.put(f"{base}/statements.json", res.model_dump_json(indent=2).encode(), "application/json")
    xlsx = store.put(f"{base}/statements.xlsx", statements_xlsx(res), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    failed = [c.name for c in res.checks if not c.passed]
    approval = ApprovalRequest(case="04-filings-extraction", artifact_uri=xlsx, approver_role="analista_credito",
                               summary=f"Estados financieros {res.statements.company} al {res.statements.period_end}",
                               risk_flags=failed + [f"Campo anulado: {b['field']} ({b['reason']})" for b in res.invalid_citations])
    store.put(f"{base}/aprobacion.json", approval.model_dump_json(indent=2).encode(), "application/json")
    return {"status": "pending_approval", "workbook": xlsx, "failed_checks": failed, "invalid_citations": len(res.invalid_citations),
            "derived": res.derived}


def run_batch(payload: dict, store: BlobStore | None = None, llm=None, source: EdgarSource | None = None) -> dict:
    """Procesa el último filing de cada emisor del universo si aún no tiene salida (idempotente)."""
    store = store or get_store()
    source = source or get_source(store)
    rows = list(csv.DictReader(io.StringIO(store.get("coverage/universe.csv").decode("utf-8"))))
    done, skipped, errors = [], [], []
    for row in rows:
        ticker = _ticker(row["ticker"])
        for form in (row.get("forms") or "10-K;10-Q").split(";"):
            try:
                latest = source.filings(source.cik(ticker), (form,))[0]
                base = f"filings/{ticker}/{form.replace('/', '')}/{latest.report_date}/extraction.json"
                if store.list(base):
                    skipped.append(f"{ticker} {form} {latest.report_date}")
                    continue
                out = run_extract_filing({"ticker": ticker, "form": form, "period_end": latest.report_date}, store, llm, source)
                done.append({"ticker": ticker, "form": form, **{k: out[k] for k in ("status", "period_end", "new_risks")}})
            except Exception as e:  # un emisor con error no detiene el lote
                errors.append({"ticker": ticker, "form": form, "error": str(e)[:300]})
    return {"processed": done, "skipped": skipped, "errors": errors}


# ------------------------------------------------------------------ herramientas
def _extraction(ticker: str, form: str, fiscal_year: int = 0) -> FilingExtraction:
    store = get_store()
    ticker, form = _ticker(ticker), _form(form)
    prefix = f"filings/{ticker}/{form.replace('/', '')}/"
    keys = sorted(k for k in store.list(prefix) if k.endswith("extraction.json"))
    if fiscal_year:
        keys = [k for k in keys if f"/{fiscal_year}-" in k]
    if not keys:
        run_extract_filing({"ticker": ticker, "form": form, "fiscal_year": fiscal_year or None}, store)
        keys = sorted(k for k in store.list(prefix) if k.endswith("extraction.json"))
    x = FilingExtraction.model_validate_json(store.get(keys[-1]))
    _session["last"] = x
    return x


def get_financials(ticker: str, form: str = "10-K", fiscal_year: int = 0) -> str:
    """Cifras XBRL oficiales y métricas derivadas del filing (extrae el filing si no existe).

    Args:
        ticker: símbolo bursátil.
        form: 10-K o 10-Q.
        fiscal_year: año de cierre del período; 0 para el más reciente.
    """
    x = _extraction(ticker, form, fiscal_year)
    return json.dumps({"accession": x.accession, "period_end": x.period_end, "source": x.source_url,
                       "facts": {k: {"value": f.value, "unit": f.unit, "concept": f.concept} for k, f in x.facts.items()},
                       "derived": x.derived, "checks": [c.model_dump() for c in x.checks]}, ensure_ascii=False)


def get_risk_factors(ticker: str, form: str = "10-K", fiscal_year: int = 0, category: str = "") -> str:
    """Factores de riesgo con cita, opcionalmente filtrados por categoría.

    Args:
        ticker: símbolo bursátil.
        form: 10-K o 10-Q.
        fiscal_year: año de cierre; 0 para el más reciente.
        category: categoría (ej. 'tecnología y ciberseguridad') o vacío.
    """
    x = _extraction(ticker, form, fiscal_year)
    return json.dumps([json.loads(r.model_dump_json()) for r in x.risk_factors if not category or r.category.value == category], ensure_ascii=False)


def compare_risk_factors(ticker: str, form: str = "10-K", fiscal_year: int = 0) -> str:
    """Factores de riesgo nuevos y eliminados frente al filing comparable anterior.

    Args:
        ticker: símbolo bursátil.
        form: 10-K o 10-Q.
        fiscal_year: año de cierre; 0 para el más reciente.
    """
    return _extraction(ticker, form, fiscal_year).risk_diff.model_dump_json()


def search_filing(query: str, top_k: int = 5) -> str:
    """Busca texto en el último filing consultado (secciones de riesgos, MD&A y litigios).

    Args:
        query: términos de búsqueda.
        top_k: resultados (1 a 10).
    """
    x: FilingExtraction | None = _session.get("last")
    if x is None:
        return "Primero consulte un filing con get_financials o get_risk_factors."
    store = get_store()
    source = get_source(store)
    f = source.find(x.cik, x.form, period_end=x.period_end)
    doc, _, _ = pipeline.build_document(x.ticker, f, source.primary_text(f))
    hits = BM25Index([doc]).search(query, max(1, min(top_k, 10)))
    return json.dumps([{"doc_id": h.doc_id, "page": h.page, "text": h.text[:1200]} for h in hits], ensure_ascii=False)


def extract_statements(key: str) -> str:
    """Extrae y valida estados financieros de un PDF o TXT cargado en statements/inbox/.

    Args:
        key: ruta del archivo, ej. statements/inbox/cementos-norte-2025.pdf
    """
    return json.dumps(run_extract_statements({"key": key}), ensure_ascii=False)


def process_coverage() -> str:
    """Procesa el último filing de cada emisor del universo de cobertura que aún no tenga salida (idempotente)."""
    return json.dumps(run_batch({}), ensure_ascii=False, default=str)


TOOLS = [get_financials, get_risk_factors, compare_risk_factors, search_filing, extract_statements]
# Google Cloud: Cloud Scheduler solo puede pedirle al agente que use una herramienta, por eso el lote es herramienta aquí.
ADK_TOOLS = [*TOOLS, process_coverage]
ACTIONS = {"extract_filing": run_extract_filing, "extract_statements": run_extract_statements, "batch_extract": run_batch}


def prepare_session(payload: dict) -> None:
    return None
