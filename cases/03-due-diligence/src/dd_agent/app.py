"""Definición del caso 3 para los runtimes.

Almacenamiento (un prefijo por deal, permisos por prefijo):
  deals/<deal_id>/dataroom/...            documentos del data room
  deals/<deal_id>/deal.yaml               materialidad: customer_revenue_share: {Contraparte: 0.31, ...}
  deals/<deal_id>/cache/extractions.json  caché idempotente de extracciones por documento
  deals/<deal_id>/outputs/<ts>/           issue_list.xlsx, reporte.docx, resultado.json, aprobacion.json
  kyc/lists/<lista>.csv                   listas de sanciones (name,program,entry_id,aliases)
"""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from pathlib import PurePosixPath

import yaml

from agentkit import prompts
from agentkit.config import get_settings
from agentkit.documents import Document, LocalPdfExtractor, TextExtractor
from agentkit.hitl import ApprovalRequest
from agentkit.providers import get_provider
from agentkit.search import BM25Index
from agentkit.storage import BlobStore, get_store

from . import kyc, pipeline
from .render import issue_list_xlsx, report_docx
from .rules import load_playbook

AGENT_NAME = "due-diligence-agent"
DESCRIPTION = "Revisa data rooms, construye el issue list y hace debida diligencia de contrapartes."
APPROVAL_REQUIRED: set[str] = set()
INSTRUCTIONS = prompts.load(__file__, "chat", deal_id="indicado por el usuario (llame primero a open_deal)")
_DEAL = re.compile(r"^[A-Za-z0-9_-]{2,64}$")
_session: dict = {}


def _deal(deal_id: str) -> str:
    if not _DEAL.match(deal_id):
        raise ValueError("deal_id inválido")
    return deal_id


def _ocr(key: str, data: bytes, doc_id: str) -> Document | None:
    """OCR administrado para PDFs escaneados. DD_OCR = textract | documentai | docintel (vacío: sin OCR)."""
    engine = os.getenv("DD_OCR", "")
    s = get_settings()
    if engine == "textract":
        from agentkit.documents import TextractExtractor

        return TextractExtractor(s.bucket, s.aws_region).extract_s3(key, doc_id)
    if engine == "documentai":
        from agentkit.documents import DocumentAIExtractor

        return DocumentAIExtractor(s.gcp_project, os.getenv("DOCAI_LOCATION", "us"), os.environ["DOCAI_PROCESSOR_ID"]).extract(data, doc_id)
    if engine == "docintel":
        from agentkit.documents import DocumentIntelligenceExtractor

        return DocumentIntelligenceExtractor(os.environ["DOCINTEL_ENDPOINT"]).extract(data, doc_id)
    return None


def load_documents(store: BlobStore, deal_id: str) -> list[Document]:
    docs = []
    for key in store.list(f"deals/{_deal(deal_id)}/dataroom/"):
        p = PurePosixPath(key)
        data = store.get(key)
        if p.suffix.lower() == ".pdf":
            doc = LocalPdfExtractor().extract(data, p.stem)
            if sum(len(t) for t in doc.pages.values()) < 50 * max(1, len(doc.pages)):  # escaneado
                doc = _ocr(key, data, p.stem) or doc
            docs.append(doc)
        elif p.suffix.lower() in (".txt", ".md"):
            docs.append(TextExtractor().extract(data, p.stem))
    if not docs:
        raise FileNotFoundError(f"Sin documentos en deals/{deal_id}/dataroom/")
    return docs


def _json(store, key, default):
    try:
        return json.loads(store.get(key))
    except Exception:
        return default


def run_due_diligence(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Revisa el data room del deal, extrae hallazgos con citas, aplica las reglas del playbook y genera la lista de hallazgos (Excel), el reporte (Word) y la solicitud de aprobación del abogado."""
    store = store or get_store()
    deal_id = _deal(payload["deal_id"])
    docs = load_documents(store, deal_id)
    try:
        materiality = (yaml.safe_load(store.get(f"deals/{deal_id}/deal.yaml")) or {}).get("customer_revenue_share", {})
    except Exception:
        materiality = {}
    cache_key = f"deals/{deal_id}/cache/extractions.json"
    cache = _json(store, cache_key, {})
    result = pipeline.run(deal_id, docs, llm or get_provider(), load_playbook(), materiality, cache, get_settings().fast_model_id)
    store.put(cache_key, json.dumps(cache, ensure_ascii=False).encode(), "application/json")
    base = f"deals/{deal_id}/outputs/{datetime.now(UTC):%Y%m%dT%H%M%SZ}"
    xlsx = store.put(f"{base}/issue_list.xlsx", issue_list_xlsx(result), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    store.put(f"{base}/reporte.docx", report_docx(result), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    store.put(f"{base}/resultado.json", result.model_dump_json(indent=2).encode(), "application/json")
    reds = [f.title for f in result.findings if f.severity == "roja"]
    approval = ApprovalRequest(case="03-due-diligence", artifact_uri=xlsx, approver_role="abogado_responsable",
                               summary=f"DD {deal_id}: {len(result.findings)} hallazgos ({len(reds)} rojos)",
                               risk_flags=reds + [f"Revisar manualmente: {d}" for d in result.low_confidence_docs])
    store.put(f"{base}/aprobacion.json", approval.model_dump_json(indent=2).encode(), "application/json")
    _session["index"] = BM25Index(docs)
    _session["findings"] = result.findings
    return {"status": "pending_approval", "issue_list": xlsx, "findings": len(result.findings), "red_flags": reds,
            "invalid_citations": len(result.invalid_citations), "documents": len(docs)}


def kyc_screen_action(payload: dict, store: BlobStore | None = None) -> dict:
    store = store or get_store()
    lists = []
    for key in store.list("kyc/lists/"):
        lists += kyc.load_list(PurePosixPath(key).stem, store.get(key))
    if not lists:
        return {"error": "No hay listas de sanciones cargadas en kyc/lists/. No se puede concluir el screening."}
    hits = kyc.screen(payload["name"], lists, float(payload.get("threshold", 0.88)))
    result = kyc.rate(payload["name"], payload.get("country"), hits, payload.get("pep"), payload.get("adverse_media", []))
    return json.loads(result.model_dump_json())


# ------------------------------------------------------------------ herramientas
def open_deal(deal_id: str) -> str:
    """Carga el data room del deal para búsquedas.

    Args:
        deal_id: identificador del deal.
    """
    docs = load_documents(get_store(), deal_id)
    _session["index"] = BM25Index(docs)
    return f"{len(docs)} documentos cargados."


def search_data_room(query: str, top_k: int = 5) -> str:
    """Busca fragmentos en el data room abierto.

    Args:
        query: términos de búsqueda.
        top_k: número de resultados (1 a 10).
    """
    idx = _session.get("index")
    if idx is None:
        return "Primero abra un deal con open_deal."
    return json.dumps([{"doc_id": h.doc_id, "page": h.page, "text": h.text[:1200]} for h in idx.search(query, max(1, min(top_k, 10)))], ensure_ascii=False)


def list_findings(severity: str = "") -> str:
    """Lista los hallazgos del último análisis, opcionalmente filtrados por severidad (roja, amarilla).

    Args:
        severity: roja, amarilla o vacío para todos.
    """
    fs = _session.get("findings", [])
    return json.dumps([json.loads(f.model_dump_json()) for f in fs if not severity or f.severity == severity], ensure_ascii=False)


def kyc_screen(name: str, country: str = "") -> str:
    """Debida diligencia de contraparte: listas de sanciones y calificación de riesgo.

    Args:
        name: razón social o nombre completo.
        country: país (código ISO de 2 letras) si se conoce.
    """
    return json.dumps(kyc_screen_action({"name": name, "country": country or None}), ensure_ascii=False)


def run_dd(deal_id: str) -> dict:
    """Ejecuta la due diligence completa del data room y genera issue list y reporte.

    Args:
        deal_id: identificador del deal.
    """
    return run_due_diligence({"deal_id": deal_id})


TOOLS = [open_deal, search_data_room, list_findings, kyc_screen, run_dd]
ADK_TOOLS = TOOLS
ACTIONS = {"run_due_diligence": run_due_diligence, "kyc_screen": kyc_screen_action}


def prepare_session(payload: dict) -> None:
    if payload.get("deal_id"):
        open_deal(payload["deal_id"])
