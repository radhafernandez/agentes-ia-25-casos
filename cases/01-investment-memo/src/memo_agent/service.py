"""Servicio común a los tres runtimes: carga el data room desde el almacenamiento de la nube,
ejecuta el pipeline, guarda el memo y el anexo, y devuelve la solicitud de aprobación.

Convención de rutas en el bucket/contenedor (una carpeta por deal, permisos por prefijo):
  deals/<deal_id>/dataroom/<archivos .pdf|.txt|.md>
  deals/<deal_id>/outputs/<timestamp>/memo.docx | anexo.xlsx | resultado.json | aprobacion.json
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import PurePosixPath

from agentkit.config import get_settings
from agentkit.documents import Document, LocalPdfExtractor, TextExtractor
from agentkit.providers import LLMProvider, get_provider
from agentkit.search import BM25Index
from agentkit.storage import BlobStore, get_store

from . import pipeline
from .render import to_docx, to_xlsx
from .tools import set_active_index

_DEAL_RE = re.compile(r"^[a-zA-Z0-9_-]{2,64}$")


def _check_deal(deal_id: str) -> str:
    if not _DEAL_RE.match(deal_id):
        raise ValueError("deal_id inválido: use letras, números, guiones o guion bajo (2 a 64).")
    return deal_id


def load_data_room(store: BlobStore, deal_id: str) -> list[Document]:
    prefix = f"deals/{_check_deal(deal_id)}/dataroom/"
    docs = []
    for key in store.list(prefix):
        name = PurePosixPath(key)
        data = store.get(key)
        if name.suffix.lower() == ".pdf":
            doc = LocalPdfExtractor().extract(data, name.stem)
            if sum(len(t) for t in doc.pages.values()) < 50 * max(len(doc.pages), 1):
                doc.metadata["needs_ocr"] = True  # escaneado: procesar con el extractor OCR de la nube
        elif name.suffix.lower() in (".txt", ".md"):
            doc = TextExtractor().extract(data, name.stem)
        else:
            continue
        docs.append(doc)
    if not docs:
        raise FileNotFoundError(f"No hay documentos en {prefix}")
    return docs


def open_deal(deal_id: str, store: BlobStore | None = None) -> list[Document]:
    """Carga el data room y fija el índice activo para las herramientas del chat."""
    docs = load_data_room(store or get_store(), deal_id)
    set_active_index(BM25Index(docs))
    return docs


def generate_memo(deal_id: str, company: str, thesis: str, llm: LLMProvider | None = None, store: BlobStore | None = None) -> dict:
    """Genera el borrador del memo y lo deja pendiente de aprobación del analista."""
    settings = get_settings()
    store = store or get_store()
    llm = llm or get_provider()
    docs = open_deal(deal_id, store)
    result = pipeline.run(pipeline.DealInput(deal_id, company, thesis, docs), llm, fast_model_id=settings.fast_model_id)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    base = f"deals/{deal_id}/outputs/{stamp}"
    docx_uri = store.put(f"{base}/memo.docx", to_docx(result), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    store.put(f"{base}/anexo.xlsx", to_xlsx(result), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    store.put(f"{base}/resultado.json", result.model_dump_json(indent=2).encode(), "application/json")
    approval = pipeline.approval_for(result, deal_id, docx_uri)
    store.put(f"{base}/aprobacion.json", approval.model_dump_json(indent=2).encode(), "application/json")
    return {
        "status": "pending_approval",
        "memo_uri": docx_uri,
        "verification_rate": result.verification_rate,
        "unverified_claims": len(result.unverified_claims),
        "approval": json.loads(approval.model_dump_json()),
    }
