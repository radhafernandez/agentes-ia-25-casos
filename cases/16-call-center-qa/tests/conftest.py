"""Interacciones de ejemplo + modelo grabado (replay)."""

import re
import shutil
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"


def _lines(user):
    return {int(m.group(1)): m.group(2) for m in re.finditer(r"^\[(\d+)\] \(\d\d:\d\d\) (?:AGENTE|CLIENTE): (.*)$", user, re.M)}


def R(cid, answer, quote="", why=""):
    return {"criterion_id": cid, "answer": answer, "quote": quote, "rationale": why or "grabado"}


# Respuestas grabadas por interacción (se identifican por una frase de la transcripción)
CASES = {
    "resonancia magnética": {"results": [
        R("C3", "si", "¿me indica su número de afiliado y su fecha de nacimiento?"),
        R("C5", "si", "La autorización quedó aprobada con el número AUT-558120"),
        R("C6", "si", "Entiendo lo difícil que es no poder trabajar con ese dolor"),
        R("C7", "si", "La autorización quedó aprobada")],
        "contact_reason": "autorización de resonancia magnética", "resolution": "resuelto", "sentiment_end": "positivo",
        "summary": "El afiliado solicitó una autorización. Fue aprobada en la llamada.", "risks": []},
    "reembolso de una cirugía": {"results": [
        R("C3", "no", why="informó el rechazo sin pedir datos del afiliado"), R("C4", "no"), R("C5", "no", why="no indicó a dónde ni plazo"),
        R("C6", "no", why="respuesta defensiva"), R("C7", "no", why="remitió a sucursal sin caso"), R("C8", "no")],
        "contact_reason": "reembolso de cirugía rechazado", "resolution": "no_resuelto", "sentiment_end": "negativo",
        "summary": "El afiliado reclamó un reembolso rechazado. No hubo solución ni seguimiento.",
        "risks": [{"type": "amenaza_regulador", "quote": "voy a poner una queja en la SISALRIL"}]},
    "plan complementario": {"results": [
        R("C3", "si", "¿me confirma su número de cédula y fecha de nacimiento?"),
        R("C5", "si", "el pago se refleja en 24 horas"), R("C6", "si", "entiendo su frustración"), R("C7", "si", "el enlace ya fue enviado")],
        "contact_reason": "pago de cuota con tarjeta", "resolution": "resuelto", "sentiment_end": "neutral",
        "summary": "El afiliado quiso pagar con tarjeta por chat. Se le envió un enlace seguro.",
        "risks": [{"type": "abandono", "quote": "me cambio de ARS"}]},
    "cubre lentes": {"results": [
        R("C3", "si", "¿me da su número de afiliado y su cédula, por favor?"),
        R("C4", "si", "sus datos son confidenciales"),  # cita inexistente: debe quedar en revisión
        R("C5", "si", "un par de lentes al año con un tope de 3,500 pesos"), R("C6", "no", why="trato correcto pero sin reconocer la situación"),
        R("C7", "si", "Su plan cubre un par de lentes al año")],
        "contact_reason": "consulta de cobertura de lentes", "resolution": "resuelto", "sentiment_end": "neutral",
        "summary": "El afiliado consultó la cobertura de lentes. Se le informó el tope anual.", "risks": []},
    "autorización de laboratorio": {"results": [
        R("C3", "si", "indíqueme su número de afiliado y fecha de nacimiento"),
        R("C5", "si", "La autorización AUT-560044 fue aprobada hoy"), R("C6", "no", why="sin reconocimiento de la situación"),
        R("C7", "si", "fue aprobada hoy")],
        "contact_reason": "estado de autorización de laboratorio", "resolution": "resuelto", "sentiment_end": "positivo",
        "summary": "El afiliado consultó una autorización. Estaba aprobada.", "risks": []},
}


def _evaluation(system, user):
    lines = _lines(user)
    key = next(k for k in CASES if any(k in t for t in lines.values()))
    case = CASES[key]

    def idx(quote):
        return next((i for i, t in lines.items() if quote and quote in t), 0)

    results = [{**r, "segment_idx": idx(r["quote"]) if r["answer"] == "si" else None} for r in case["results"]]
    risks = [{**k, "segment_idx": idx(k["quote"])} for k in case["risks"]]
    return {**case, "results": results, "risks": risks}


def _coaching(system, user):
    if "ana.pena" in user:
        return {"strengths": [
            {"criterion_id": "C6", "interaction_id": "i-001", "quote": "Entiendo lo difícil que es no poder trabajar con ese dolor", "text": "Reconoce la situación."},
            {"criterion_id": "C2", "interaction_id": "i-004", "quote": "esta llamada puede ser grabada", "text": "Aviso al inicio."}],
            "opportunities": [
            {"criterion_id": "C6", "interaction_id": "i-004", "quote": "Ok.", "text": "Cuando el afiliado responde con poco, confirme si quedó claro."},
            {"criterion_id": "C3", "interaction_id": "i-999", "quote": "inventada", "text": "Interacción inexistente."}],
            "message": "Buen trabajo esta semana."}
    return {"strengths": [
        {"criterion_id": "C1", "interaction_id": "i-002", "quote": "le atiende Luis", "text": "Se identifica al inicio."},
        {"criterion_id": "C3", "interaction_id": "i-005", "quote": "indíqueme su número de afiliado y fecha de nacimiento", "text": "Verifica identidad."}],
        "opportunities": [
        {"criterion_id": "C2", "interaction_id": "i-002", "quote": "ARS Salud Caribe, buenas tardes, le atiende Luis.", "text": "Diga el aviso de grabación al inicio."},
        {"criterion_id": "C3", "interaction_id": "i-002", "quote": "veo que su reclamación fue rechazada", "text": "Verifique dos datos antes de informar."}],
        "message": "Vamos a reforzar el inicio de la llamada."}


def make_llm():
    llm = FakeProvider()
    llm.on_json("Evaluation", _evaluation)
    llm.on_json("Coaching", _coaching)
    return llm


@pytest.fixture
def store(tmp_path):
    shutil.copytree(SAMPLE, tmp_path, dirs_exist_ok=True)
    return LocalStore(tmp_path)
