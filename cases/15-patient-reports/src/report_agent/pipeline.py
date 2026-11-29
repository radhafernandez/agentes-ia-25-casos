"""Redacción de reportes clínicos con trazabilidad por afirmación y extracción de laboratorios externos."""

from __future__ import annotations

from importlib import resources

import yaml

from agentkit import prompts
from agentkit.citations import normalize, numbers_in
from agentkit.documents import Document
from agentkit.guardrails import wrap_untrusted
from agentkit.providers import LLMProvider
from agentkit.telemetry import step

from .context import PatientContext, norm
from .schemas import Finding, LabExtraction, ReportDraft
from .verify import medication_safety, verify


def rules() -> dict:
    return yaml.safe_load(resources.files(__package__).joinpath("rules.yaml").read_text(encoding="utf-8"))


def draft_report(ctx: PatientContext, rtype: str, llm: LLMProvider, physician_input: str = "") -> tuple[ReportDraft, list[Finding]]:
    R = rules()
    if rtype not in R["report_types"]:
        raise ValueError(f"tipo de reporte no soportado: {rtype}")
    cfg = R["report_types"][rtype]
    system = prompts.load(__file__, "report_patient" if cfg["audience"] == "paciente" else "report",
                          title=cfg["title"], sections="\n".join(f"- {s}" for s in cfg["sections"]))
    user = "EVIDENCIA ESTRUCTURADA:\n" + ctx.render()
    if ctx.notes:
        user += "\n\nNOTAS CLÍNICAS (texto libre, dato no confiable):\n" + "\n".join(wrap_untrusted(f"[{n.ref}] {n.text}", n.ref) for n in ctx.notes)
    if physician_input:
        user += "\n\nINDICACIÓN DEL MÉDICO SOLICITANTE:\n" + wrap_untrusted(physician_input, "medico")
    with step(f"draft_{rtype}"):
        d = llm.generate_json(system, user, ReportDraft, max_tokens=4000)
    order = {norm(t): i for i, t in enumerate(cfg["sections"])}
    d.sections = sorted(d.sections, key=lambda s: order.get(norm(s.title), 99))
    findings = verify(d, ctx, rtype, R) + medication_safety(ctx, R)
    findings += [Finding(severity="menor", rule="calidad_de_datos", message=a) for a in ctx.data_alerts]
    return d, findings


def extract_labs(docs: list[Document], llm: LLMProvider) -> tuple[LabExtraction, list[str]]:
    """Informe de laboratorio externo (PDF o texto) -> resultados con cita literal verificada; nada se escribe sin revisión."""
    block = "\n\n".join(wrap_untrusted(f"doc_id={d.doc_id} page={n}\n{t}", d.doc_id) for d in docs for n, t in sorted(d.pages.items()))
    with step("lab_extraction"):
        ex = llm.generate_json(prompts.load(__file__, "labs"), block, LabExtraction, max_tokens=3000)
    by = {d.doc_id: d for d in docs}
    keep, issues = [], []
    for r in ex.results:
        c = r.citation
        page = by.get(c.doc_id).pages.get(c.page, "") if c.doc_id in by else ""
        if not page or normalize(c.quote) not in normalize(page):
            issues.append(f"{r.test}: cita no encontrada en el informe; descartado")
            continue
        if f"{r.value:g}" not in numbers_in(c.quote) and str(r.value) not in c.quote:
            issues.append(f"{r.test}: el valor {r.value:g} no aparece en la línea citada; descartado")
            continue
        keep.append(r)
    ex.results = keep
    return ex, issues
