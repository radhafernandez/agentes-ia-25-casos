"""Lógica determinista de aprendizaje: validación de preguntas, repetición espaciada (Leitner), calificación y xAPI."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

from agentkit.citations import normalize

from .schemas import Course, LearnerState, Question

INTERVAL_DAYS = {1: 1, 2: 3, 3: 7, 4: 14, 5: 30}


def validate_question(q: Question, pages: dict[int, str], doc_id: str) -> str | None:
    """None si la pregunta es válida; si no, el motivo de rechazo."""
    if q.citation.doc_id != doc_id or q.citation.page not in pages:
        return "cita fuera del documento del módulo"
    if normalize(q.citation.quote) not in normalize(pages[q.citation.page]):
        return "cita no encontrada en la página"
    if q.correct_index >= len(q.options):
        return "índice de respuesta correcta fuera de rango"
    if len({normalize(o) for o in q.options}) != len(q.options):
        return "opciones repetidas"
    if any(normalize(o) in ("todas las anteriores", "ninguna de las anteriores") for o in q.options):
        return "opciones 'todas/ninguna de las anteriores' no permitidas"
    if len(q.stem) < 15:
        return "enunciado demasiado corto"
    return None


def pick_questions(course: Course, state: LearnerState, n: int, today: date) -> list[Question]:
    """Primero las vencidas (cajas bajas primero), luego las nuevas en orden de módulo."""
    allq = [q for m in course.modules for q in m.content.questions]
    due = [q for q in allq if q.id in state.due and date.fromisoformat(state.due[q.id]) <= today]
    due.sort(key=lambda q: (state.boxes.get(q.id, 1), state.due[q.id]))
    new = [q for q in allq if q.id not in state.boxes]
    return (due + new)[:n]


def grade(course: Course, state: LearnerState, answers: dict[str, int], today: date) -> dict:
    qmap = {q.id: q for m in course.modules for q in m.content.questions}
    results = []
    for qid, choice in answers.items():
        q = qmap.get(qid)
        if q is None:
            continue
        ok = choice == q.correct_index
        box = state.boxes.get(qid, 1)
        box = min(box + 1, 5) if ok else 1
        state.boxes[qid] = box
        state.due[qid] = (today + timedelta(days=INTERVAL_DAYS[box])).isoformat()
        results.append({"question_id": qid, "objective": q.objective, "correct": ok, "your_answer": choice, "correct_answer": q.correct_index,
                        "explanation": q.explanation, "citation": q.citation.model_dump(), "box": box})
    score = sum(r["correct"] for r in results) / len(results) if results else 0.0
    state.attempts.append({"date": today.isoformat(), "score": score, "results": [{k: r[k] for k in ("question_id", "objective", "correct")} for r in results]})
    mastered = sum(1 for qid in qmap if state.boxes.get(qid, 0) >= 3)
    coverage = mastered / len(qmap) if qmap else 0
    if state.certified_at is None and score >= course.pass_score and coverage >= 0.8:
        state.certified_at = today.isoformat()
    return {"score": round(score, 4), "results": results, "mastery": round(coverage, 4), "certified": state.certified_at is not None}


def weak_objectives(state: LearnerState, last_n: int = 3) -> dict[str, float]:
    tally: dict[str, list[bool]] = {}
    for a in state.attempts[-last_n:]:
        for r in a["results"]:
            tally.setdefault(r["objective"], []).append(r["correct"])
    return {k: round(sum(v) / len(v), 3) for k, v in tally.items() if sum(v) / len(v) < 0.7}


def xapi_statements(learner_id: str, course: Course, graded: dict, homepage: str) -> list[dict]:
    """Sentencias xAPI 1.0.3 para cargar al LRS del LMS (Moodle, Cornerstone, Docebo, SuccessFactors Learning)."""
    now = datetime.now(UTC).isoformat()
    actor = {"objectType": "Agent", "account": {"homePage": homepage, "name": learner_id}}
    out = []
    for r in graded["results"]:
        out.append({"id": str(uuid.uuid4()), "timestamp": now, "actor": actor,
                    "verb": {"id": "http://adlnet.gov/expapi/verbs/answered", "display": {"es": "respondió"}},
                    "object": {"objectType": "Activity", "id": f"{homepage}/cursos/{course.id}/preguntas/{r['question_id']}",
                               "definition": {"type": "http://adlnet.gov/expapi/activities/cmi.interaction", "interactionType": "choice"}},
                    "result": {"success": r["correct"], "response": str(r["your_answer"])}})
    verb = ("passed", "aprobó") if graded["certified"] else ("attempted", "intentó")
    out.append({"id": str(uuid.uuid4()), "timestamp": now, "actor": actor,
                "verb": {"id": f"http://adlnet.gov/expapi/verbs/{verb[0]}", "display": {"es": verb[1]}},
                "object": {"objectType": "Activity", "id": f"{homepage}/cursos/{course.id}", "definition": {"name": {"es": course.title}}},
                "result": {"score": {"scaled": graded["score"]}, "success": graded["certified"]}})
    return out
