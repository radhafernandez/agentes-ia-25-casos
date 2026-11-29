"""Definición del caso 12 para los runtimes.

Almacenamiento:
  rfp/library/answers.jsonl            respuestas aprobadas: id, question, answer, tags, approved_by, expires
  rfp/library/docs/*.md|pdf            fichas técnicas, certificaciones, políticas publicables
  rfp/config.yaml                      company, owners (categoría -> especialista), decision (pesos y umbrales)
  rfp/inbox/<proceso>/*                pliego (pdf, docx, txt) y cuestionarios (xlsx)
  rfp/outputs/<proceso>/<ts>/          matriz.xlsx, propuesta.docx, resultado.json, aprobacion.json
"""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime
from pathlib import PurePosixPath

import yaml

from agentkit import prompts
from agentkit.documents import load_any
from agentkit.hitl import ApprovalRequest
from agentkit.providers import get_provider
from agentkit.search import BM25Index
from agentkit.storage import BlobStore, get_store

from . import pipeline
from .render import matrix_xlsx, proposal_docx
from .schemas import LibraryAnswer

AGENT_NAME = "rfp-agent"
DESCRIPTION = "Analiza pliegos y cuestionarios, propone respuestas con la biblioteca aprobada y arma la matriz de cumplimiento."
APPROVAL_REQUIRED: set[str] = set()
INSTRUCTIONS = prompts.load(__file__, "chat")
_ID = re.compile(r"^[A-Za-z0-9_-]{2,64}$")
_session: dict = {}


def _id(v: str) -> str:
    if not _ID.match(v or ""):
        raise ValueError("rfp_id inválido")
    return v


def config(store: BlobStore) -> dict:
    try:
        return yaml.safe_load(store.get("rfp/config.yaml")) or {}
    except Exception:
        return {}


def library(store: BlobStore, today: date) -> tuple[list[LibraryAnswer], list]:
    try:
        items = [LibraryAnswer.model_validate_json(x) for x in store.get("rfp/library/answers.jsonl").decode().splitlines() if x.strip()]
    except Exception:
        items = []
    docs = [load_any(k, store.get(k)) for k in store.list("rfp/library/docs/") if k.lower().endswith((".md", ".txt", ".pdf"))]
    return pipeline.active_library(items, today), docs


def run_analyze(payload: dict, store: BlobStore | None = None, llm=None, today: date | None = None) -> dict:
    store = store or get_store()
    llm = llm or get_provider()
    today = today or date.today()
    rid = _id(payload["rfp_id"])
    reqs, rfp_docs, bad = [], [], []
    for key in store.list(f"rfp/inbox/{rid}/"):
        p = PurePosixPath(key)
        data = store.get(key)
        if p.suffix.lower() == ".xlsx":
            reqs += pipeline.questionnaire_requirements(data, p.stem)
        elif p.suffix.lower() == ".docx":
            rfp_docs.append(pipeline.docx_document(data, p.stem))
        elif p.suffix.lower() in (".pdf", ".txt", ".md"):
            rfp_docs.append(load_any(key, data))
    if not reqs and not rfp_docs:
        raise FileNotFoundError(f"Sin documentos en rfp/inbox/{rid}/")
    for d in rfp_docs:
        r, b = pipeline.extract_requirements(d, llm)
        reqs += r
        bad += b
    for n, r in enumerate(reqs, 1):  # IDs únicos en todo el proceso (pliego y cuestionarios)
        r.id = f"R-{n:03d}"
    meta = pipeline.extract_meta(rfp_docs[0], llm) if rfp_docs else pipeline.RfpMeta()
    lib, lib_docs = library(store, today)
    cfg = config(store)
    drafts = pipeline.draft_answers(reqs, lib, lib_docs, llm)
    answers = pipeline.review(reqs, drafts, lib, lib_docs, cfg.get("owners", {}))
    decision = pipeline.bid_decision(answers, meta, cfg.get("decision", {}), float(payload.get("strategic_fit", 0.5)), today)
    alerts = pipeline.injection_check(rfp_docs)
    base = f"rfp/outputs/{rid}/{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}"
    xlsx = store.put(f"{base}/matriz.xlsx", matrix_xlsx(answers, meta, decision), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    store.put(f"{base}/propuesta.docx", proposal_docx(answers, meta, cfg.get("company", "Nuestra empresa")),
              "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    result = {"meta": meta.model_dump(), "answers": [a.model_dump() for a in answers], "decision": decision.model_dump(),
              "invalid_requirements": bad, "security_alerts": alerts}
    store.put(f"{base}/resultado.json", json.dumps(result, ensure_ascii=False, indent=2).encode(), "application/json")
    approval = ApprovalRequest(case="12-rfp-response", artifact_uri=xlsx, approver_role="gerente_de_licitaciones",
                               summary=f"{rid}: {decision.recommendation} ({decision.score}/100), {len(answers)} requisitos",
                               risk_flags=decision.reasons + [f"Alerta de contenido en {a['doc_id']}" for a in alerts])
    store.put(f"{base}/aprobacion.json", approval.model_dump_json(indent=2).encode(), "application/json")
    _session["last"] = result
    counts = {c: sum(1 for a in answers if a.compliance == c) for c in ("cumple", "parcial", "no_cumple", "requiere_sme")}
    return {"status": "pending_approval", "matrix": xlsx, "requirements": len(answers), "compliance": counts,
            "decision": decision.recommendation, "score": decision.score, "due_date": meta.due_date.value, "alerts": len(alerts)}


# ------------------------------------------------------------------ herramientas
def analyze_rfp(rfp_id: str, strategic_fit: float = 0.5) -> str:
    """Analiza el pliego de rfp/inbox/<rfp_id>/ y genera la matriz de cumplimiento y el borrador de propuesta.

    Args:
        rfp_id: identificador del proceso.
        strategic_fit: ajuste estratégico de 0 a 1 definido por el equipo comercial.
    """
    return json.dumps(run_analyze({"rfp_id": rfp_id, "strategic_fit": strategic_fit}), ensure_ascii=False)


def pending_items(category: str = "") -> str:
    """Requisitos del último análisis que requieren especialista o no se cumplen.

    Args:
        category: tecnico, seguridad, servicio, comercial, legal, experiencia o vacío.
    """
    res = _session.get("last")
    if not res:
        return "Primero ejecute analyze_rfp."
    items = [a for a in res["answers"] if a["compliance"] in ("requiere_sme", "no_cumple") and (not category or a["category"] == category)]
    return json.dumps([{k: a[k] for k in ("requirement_id", "requirement", "compliance", "sme", "gaps", "issues")} for a in items], ensure_ascii=False)


def search_library(query: str) -> str:
    """Busca en la biblioteca de respuestas aprobadas y vigentes.

    Args:
        query: términos de búsqueda.
    """
    from agentkit.documents import Document

    lib, docs = library(get_store(), date.today())
    corpus = [Document(f"LIB:{a.id}", {1: f"{a.question}\n{a.answer}"}, {}) for a in lib] + docs
    if not corpus:
        return "Biblioteca vacía."
    return json.dumps([{"source": h.doc_id, "text": h.text[:800]} for h in BM25Index(corpus).search(query, 5)], ensure_ascii=False)


TOOLS = [analyze_rfp, pending_items, search_library]
ADK_TOOLS = TOOLS
ACTIONS = {"analyze_rfp": run_analyze}


def prepare_session(payload: dict) -> None:
    return None
