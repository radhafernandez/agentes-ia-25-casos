"""Definición del caso 13 para los runtimes.

Almacenamiento:
  tenders/<proceso>/bases/*              pliego de condiciones y anexos (pdf, txt, md; OCR si están escaneados)
  tenders/<proceso>/bids/<oferente>/*    documentos de cada oferta
  tenders/config.yaml                    abnormally_low_pct, similarity_threshold, guarantee_tolerance
  tenders/<proceso>/outputs/<ts>/        cuadro.xlsx, informe.docx, resultado.json, aprobacion.json
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime

import yaml

from agentkit import prompts
from agentkit.documents import load_any
from agentkit.hitl import ApprovalRequest
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import evaluation, pipeline
from .render import comparison_xlsx, report_docx
from .schemas import TenderSpec

AGENT_NAME = "tender-agent"
DESCRIPTION = "Analiza bases de licitación y evalúa ofertas: documentos, precios, puntajes con evidencia y alertas para el comité."
APPROVAL_REQUIRED: set[str] = set()
INSTRUCTIONS = prompts.load(__file__, "chat")
_ID = re.compile(r"^[A-Za-z0-9_-]{2,64}$")
_session: dict = {}


def _id(v: str) -> str:
    if not _ID.match(v or ""):
        raise ValueError("identificador inválido")
    return v


def _load(store: BlobStore, prefix: str):
    return [load_any(k, store.get(k)) for k in store.list(prefix) if k.lower().endswith((".pdf", ".txt", ".md"))]


def run_analyze_tender(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    store = store or get_store()
    tid = _id(payload["tender_id"])
    docs = _load(store, f"tenders/{tid}/bases/")
    if not docs:
        raise FileNotFoundError(f"Sin bases en tenders/{tid}/bases/")
    spec, issues = pipeline.analyze_tender(docs, llm or get_provider())
    store.put(f"tenders/{tid}/spec.json", spec.model_dump_json(indent=2).encode(), "application/json")
    return {"criteria": len(spec.criteria), "required_docs": len(spec.required_docs), "budget": spec.budget, "issues": issues}


def run_evaluate(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Evalúa las ofertas contra los criterios del pliego: genera el cuadro comparativo (Excel), el informe (Word) y la solicitud de aprobación del comité evaluador."""
    store = store or get_store()
    llm = llm or get_provider()
    tid = _id(payload["tender_id"])
    if not store.list(f"tenders/{tid}/spec.json"):
        run_analyze_tender({"tender_id": tid}, store, llm)
    spec = TenderSpec.model_validate_json(store.get(f"tenders/{tid}/spec.json"))
    try:
        cfg = yaml.safe_load(store.get("tenders/config.yaml")) or {}
    except Exception:
        cfg = {}
    bidders = sorted({k.split("/")[3] for k in store.list(f"tenders/{tid}/bids/") if k.count("/") >= 4})
    if not bidders:
        raise FileNotFoundError(f"Sin ofertas en tenders/{tid}/bids/")
    bids, texts, issues = [], {}, {}
    for name in bidders:
        _id(name)
        docs = _load(store, f"tenders/{tid}/bids/{name}/")
        b, iss = pipeline.extract_bid(name, docs, spec, llm)
        bids.append(b)
        texts[name] = " ".join(d.text for d in docs)
        issues[name] = iss
    results = evaluation.evaluate(spec, bids, texts, cfg)
    base = f"tenders/{tid}/outputs/{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}"
    xlsx = store.put(f"{base}/cuadro.xlsx", comparison_xlsx(spec, results), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    store.put(f"{base}/informe.docx", report_docx(spec, results, issues), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    store.put(f"{base}/resultado.json", json.dumps({"results": [r.model_dump() for r in results], "issues": issues,
                                                    "bids": [b.model_dump() for b in bids]}, ensure_ascii=False, indent=2).encode(), "application/json")
    flags = [f"{r.bidder}: {f}" for r in results for f in r.flags]
    approval = ApprovalRequest(case="13-tender-analysis", artifact_uri=xlsx, approver_role="comite_evaluador",
                               summary=f"{tid}: {len(results)} ofertas, {sum(r.disqualified for r in results)} descalificadas",
                               risk_flags=flags + [f"{k}: {x}" for k, v in issues.items() for x in v])
    store.put(f"{base}/aprobacion.json", approval.model_dump_json(indent=2).encode(), "application/json")
    _session["last"] = results
    return {"status": "pending_approval", "comparison": xlsx,
            "ranking": [{"rank": r.rank, "bidder": r.bidder, "total": r.total} for r in results if r.rank],
            "disqualified": {r.bidder: r.reasons for r in results if r.disqualified}, "flags": flags}


# ------------------------------------------------------------------ herramientas
def analyze_tender(tender_id: str) -> str:
    """Extrae de las bases los criterios de evaluación, documentos exigidos, garantía y presupuesto.

    Args:
        tender_id: identificador del proceso.
    """
    return json.dumps(run_analyze_tender({"tender_id": tender_id}), ensure_ascii=False)


def evaluate_bids(tender_id: str) -> str:
    """Evalúa todas las ofertas recibidas y genera el cuadro comparativo e informe preliminar para el comité.

    Args:
        tender_id: identificador del proceso.
    """
    return json.dumps(run_evaluate({"tender_id": tender_id}), ensure_ascii=False)


def explain_bidder(bidder: str) -> str:
    """Detalle del último resultado de un oferente: puntajes, descalificaciones y alertas.

    Args:
        bidder: nombre de la carpeta del oferente.
    """
    for r in _session.get("last", []):
        if r.bidder == bidder:
            return r.model_dump_json()
    return "Oferente no encontrado en la última evaluación."


TOOLS = [analyze_tender, evaluate_bids, explain_bidder]
ADK_TOOLS = TOOLS
ACTIONS = {"analyze_tender": run_analyze_tender, "evaluate": run_evaluate}


def prepare_session(payload: dict) -> None:
    return None
