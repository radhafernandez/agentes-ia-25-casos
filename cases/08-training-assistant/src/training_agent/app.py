"""Definición del caso 8 para los runtimes.

Almacenamiento:
  training/sources/<curso>/*.pdf|txt|md        procedimientos, políticas y manuales vigentes (fuente única)
  training/courses/<curso>/course.json         curso generado (estado: borrador o publicado)
  training/courses/<curso>/manual.docx         manual con banco de preguntas para el revisor
  training/courses/<curso>/aprobacion.json     solicitud de aprobación al dueño del contenido
  training/learners/<colaborador>/<curso>.json progreso (cajas de Leitner, intentos, certificación)
  training/xapi/<fecha>/<id>.json              sentencias xAPI para el LRS del LMS
  training/reports/<curso>/<fecha>.xlsx        reporte de avance
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import UTC, date, datetime

from agentkit import prompts
from agentkit.documents import load_any
from agentkit.hitl import ApprovalRequest
from agentkit.providers import get_provider
from agentkit.storage import BlobStore, get_store

from . import pipeline
from .learning import grade, pick_questions, weak_objectives, xapi_statements
from .render import handbook_docx, progress_xlsx
from .schemas import Course, LearnerState

AGENT_NAME = "training-agent"
DESCRIPTION = "Convierte procedimientos internos en cursos con evaluación, tutor con citas y repetición espaciada."
APPROVAL_REQUIRED: set[str] = set()  # publicar no es herramienta ni acción: lo hace el dueño con scripts/owner.py
INSTRUCTIONS = prompts.load(__file__, "chat")
_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{1,60}$")
_session: dict = {}


def _id(v: str, what: str) -> str:
    if not _ID.match(v or ""):
        raise ValueError(f"{what} inválido")
    return v


def _docs(store: BlobStore, course_id: str):
    keys = [k for k in store.list(f"training/sources/{course_id}/") if k.lower().endswith((".pdf", ".txt", ".md"))]
    if not keys:
        raise FileNotFoundError(f"Sin documentos en training/sources/{course_id}/")
    return [load_any(k, store.get(k)) for k in keys]


def _course(store: BlobStore, course_id: str, published_only: bool = True) -> Course:
    raw = json.loads(store.get(f"training/courses/{course_id}/course.json"))
    if published_only and raw.get("status") != "publicado":
        raise PermissionError("El curso aún no está publicado por el dueño del contenido.")
    return Course.model_validate(raw["course"])


def _state(store: BlobStore, learner: str, course_id: str) -> LearnerState:
    try:
        return LearnerState.model_validate_json(store.get(f"training/learners/{learner}/{course_id}.json"))
    except Exception:
        return LearnerState(learner_id=learner, course_id=course_id)


def run_build_course(payload: dict, store: BlobStore | None = None, llm=None) -> dict:
    """Construye el curso en borrador desde las fuentes aprobadas (módulos, preguntas y manual) y deja la solicitud de aprobación del dueño."""
    store = store or get_store()
    cid = _id(payload["course_id"], "course_id")
    version = payload.get("version") or datetime.now(UTC).strftime("%Y.%m.%d")
    course = pipeline.build_course(cid, _docs(store, cid), llm or get_provider(), version, int(payload.get("questions_per_module", 5)))
    base = f"training/courses/{cid}"
    store.put(f"{base}/course.json", json.dumps({"status": "borrador", "course": json.loads(course.model_dump_json())}, ensure_ascii=False).encode(), "application/json")
    manual = store.put(f"{base}/manual.docx", handbook_docx(course), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    nq = sum(len(m.content.questions) for m in course.modules)
    approval = ApprovalRequest(case="08-training-assistant", artifact_uri=manual, approver_role="duenio_del_contenido",
                               summary=f"Curso {course.title} v{version}: {len(course.modules)} módulos, {nq} preguntas",
                               risk_flags=[f"Descartado: {r['reason']}" for r in course.rejected][:20])
    store.put(f"{base}/aprobacion.json", approval.model_dump_json(indent=2).encode(), "application/json")
    return {"status": "borrador", "manual": manual, "modules": len(course.modules), "questions": nq, "rejected": len(course.rejected)}


def run_publish(payload: dict, store: BlobStore | None = None) -> dict:
    """Publica el curso tras la revisión humana. Solo la llama scripts/owner.py con la identidad real del dueño."""
    store = store or get_store()
    cid = _id(payload["course_id"], "course_id")
    approver = str(payload.get("approver") or "").strip()
    if not approver:
        raise PermissionError("publicar requiere la identidad del dueño del contenido (scripts/owner.py)")
    key = f"training/courses/{cid}/course.json"
    raw = json.loads(store.get(key))
    raw.update(status="publicado", approved_by=approver, approved_at=datetime.now(UTC).isoformat())
    store.put(key, json.dumps(raw, ensure_ascii=False).encode(), "application/json")
    return {"status": "publicado", "course_id": cid}


def run_start_quiz(payload: dict, store: BlobStore | None = None, today: date | None = None) -> dict:
    store = store or get_store()
    learner, cid = _id(payload["learner_id"], "learner_id"), _id(payload["course_id"], "course_id")
    course = _course(store, cid)
    qs = pick_questions(course, _state(store, learner, cid), int(payload.get("n", 5)), today or date.today())
    return {"course": course.title, "questions": [{"id": q.id, "stem": q.stem, "options": q.options} for q in qs]}


def run_submit(payload: dict, store: BlobStore | None = None, today: date | None = None) -> dict:
    store = store or get_store()
    learner, cid = _id(payload["learner_id"], "learner_id"), _id(payload["course_id"], "course_id")
    course = _course(store, cid)
    state = _state(store, learner, cid)
    graded = grade(course, state, {k: int(v) for k, v in payload["answers"].items()}, today or date.today())
    store.put(f"training/learners/{learner}/{cid}.json", state.model_dump_json().encode(), "application/json")
    for st in xapi_statements(learner, course, graded, os.getenv("LMS_HOMEPAGE", "https://lms.example.com")):
        store.put(f"training/xapi/{st['timestamp'][:10]}/{st['id']}.json", json.dumps(st, ensure_ascii=False).encode(), "application/json")
    return {**graded, "weak_objectives": weak_objectives(state)}


def run_report(payload: dict, store: BlobStore | None = None) -> dict:
    """Genera el reporte de avance del curso en Excel, por colaborador y por objetivo."""
    store = store or get_store()
    cid = _id(payload["course_id"], "course_id")
    course = _course(store, cid, published_only=False)
    states = []
    for key in store.list("training/learners/"):
        if key.endswith(f"/{cid}.json"):
            states.append(LearnerState.model_validate_json(store.get(key)))
    uri = store.put(f"training/reports/{cid}/{date.today():%Y-%m-%d}.xlsx", progress_xlsx(course, states),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    return {"report": uri, "learners": len(states), "certified": sum(1 for s in states if s.certified_at)}


# ------------------------------------------------------------------ herramientas (chat del colaborador)
def _learner() -> str:
    if not _session.get("learner_id"):
        raise PermissionError("Sesión sin colaborador identificado")
    return _session["learner_id"]


def ask_tutor(question: str, course_id: str) -> str:
    """Responde dudas sobre los procedimientos del curso con citas; si no está en los documentos, escala al supervisor.

    Args:
        question: duda del colaborador.
        course_id: curso (ej. reclamos-tarjetas).
    """
    store = get_store()
    _course(store, _id(course_id, "course_id"))
    return get_answer(question, course_id, store).model_dump_json()


def get_answer(question: str, course_id: str, store: BlobStore, llm=None):
    return pipeline.tutor(question, _docs(store, course_id), llm or get_provider())


def start_quiz(course_id: str, n: int = 5) -> str:
    """Inicia una práctica con preguntas que te tocan hoy (repetición espaciada).

    Args:
        course_id: curso.
        n: número de preguntas (1 a 15).
    """
    out = run_start_quiz({"learner_id": _learner(), "course_id": course_id, "n": max(1, min(n, 15))})
    _session["quiz"] = {"course_id": course_id, "id": str(uuid.uuid4())}
    return json.dumps(out, ensure_ascii=False)


def submit_answers(course_id: str, answers_json: str) -> str:
    """Califica tus respuestas y actualiza tu progreso.

    Args:
        course_id: curso.
        answers_json: JSON {"id_pregunta": índice_de_opción_empezando_en_0}.
    """
    return json.dumps(run_submit({"learner_id": _learner(), "course_id": course_id, "answers": json.loads(answers_json)}), ensure_ascii=False)


def my_progress(course_id: str) -> str:
    """Tu avance: intentos, dominio y objetivos a reforzar.

    Args:
        course_id: curso.
    """
    s = _state(get_store(), _learner(), _id(course_id, "course_id"))
    return json.dumps({"attempts": len(s.attempts), "certified_at": s.certified_at, "weak_objectives": weak_objectives(s),
                       "mastered": sum(1 for b in s.boxes.values() if b >= 3)}, ensure_ascii=False)


# AWS: la integración del LMS o de Teams invoca el runtime con learner_id derivado de su inicio de sesión (llamador de
# confianza, ver README). Google Cloud y Azure no pasan esa sesión a las herramientas: el chat ofrece solo el tutor y la
# práctica personal corre por las acciones start_quiz y submit_answers que llama la integración.
TOOLS = [ask_tutor, start_quiz, submit_answers, my_progress]
def progress_report(course_id: str) -> str:
    """Genera el reporte de avance del curso (Excel por colaborador y por objetivo).

    Args:
        course_id: curso (ej. reclamos-tarjetas).
    """
    return json.dumps(run_report({"course_id": course_id}), ensure_ascii=False, default=str)


ADK_TOOLS = [ask_tutor, progress_report]  # progress_report: Cloud Scheduler solo puede pedir herramientas
ACTIONS = {"build_course": run_build_course, "start_quiz": run_start_quiz, "submit_answers": run_submit, "report": run_report}
# Fuera de ACTIONS a propósito (la ejecuta el dueño del contenido con scripts/owner.py y su identidad): run_publish


def prepare_session(payload: dict) -> None:
    _session.clear()
    if payload.get("learner_id"):
        _session["learner_id"] = _id(payload["learner_id"], "learner_id")
