"""Transcripción + antecedentes -> borrador SOAP con evidencia por afirmación -> verificador."""

from __future__ import annotations

from importlib import resources

import yaml

from agentkit import prompts
from agentkit.guardrails import wrap_untrusted
from agentkit.providers import LLMProvider
from agentkit.telemetry import step

from .history import History
from .schemas import Encounter, Finding, SoapNote
from .verify import verify


def rules() -> dict:
    return yaml.safe_load(resources.files(__package__).joinpath("rules.yaml").read_text(encoding="utf-8"))


def ts(s: float) -> str:
    return f"{int(s // 60):02d}:{int(s % 60):02d}"


def render_transcript(enc: Encounter) -> str:
    who = {"medico": "MÉDICO", "paciente": "PACIENTE/ACOMPAÑANTE"}
    return "\n".join(f"[{s.idx}] ({ts(s.start_s)}) {who[s.speaker]}: {s.text}" for s in enc.segments)


def generate(enc: Encounter, hist: History, llm: LLMProvider, doctor_assumed: bool = False) -> tuple[SoapNote, list[Finding]]:
    R = rules()
    spec = R["specialties"].get(enc.specialty)
    if not spec:
        raise ValueError(f"especialidad sin plantilla: {enc.specialty}")
    system = prompts.load(__file__, "soap", title=spec["title"], guidance=spec["guidance"])
    user = "ANTECEDENTES (HISTORIA CLÍNICA):\n" + hist.render() + "\n\nTRANSCRIPCIÓN DE LA CONSULTA:\n" + wrap_untrusted(render_transcript(enc), "consulta")
    with step(f"soap_{enc.specialty}"):
        note = llm.generate_json(system, user, SoapNote, max_tokens=5000)
    return note, verify(note, enc, hist, R, doctor_assumed)
