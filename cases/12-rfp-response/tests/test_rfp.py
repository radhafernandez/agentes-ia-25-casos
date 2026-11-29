import io
import json
from datetime import date

import pytest
from openpyxl import load_workbook

from rfp_agent import app, pipeline
from rfp_agent.schemas import BidDecision, RfpMeta

from .conftest import make_llm

TODAY = date(2026, 12, 7)


def _result(store):
    key = [k for k in store.list("rfp/outputs/ind-2026-001/") if k.endswith("resultado.json")][0]
    return json.loads(store.get(key))


def test_full_analysis_and_decision(store):
    out = app.run_analyze({"rfp_id": "ind-2026-001", "strategic_fit": 0.8}, store, make_llm(), TODAY)
    assert out["requirements"] == 10  # 2 del cuestionario + 8 del pliego (uno descartado por cita inexistente)
    assert out["decision"] == "no_participar" and out["due_date"] == "2027-01-15"
    res = _result(store)
    by = {a["requirement"]: a for a in res["answers"]}
    assert by["¿Cuenta con informe SOC 2 Tipo II vigente?"]["compliance"] == "requiere_sme"  # respuesta vencida
    assert any("15" in i for i in by["¿Realiza pruebas de penetración externas al menos una vez al año?"]["issues"])
    assert by["Disponibilidad mínima de 99.9% mensual."]["compliance"] == "cumple"
    assert by["Datos alojados en una región de América Latina (valorable)."]["compliance"] == "parcial"
    assert by["Tiempo de restauración de respaldos no mayor de 2 horas."]["compliance"] == "no_cumple"
    assert by["Inscripción activa en el Registro de Proveedores del Estado."]["sme"] == "Departamento legal"
    assert res["invalid_requirements"] and any("R-0" in r for r in res["decision"]["reasons"][0].split())
    ids = [a["requirement_id"] for a in res["answers"]]
    assert ids == [f"R-{i:03d}" for i in range(1, 11)]


def test_outputs(store):
    out = app.run_analyze({"rfp_id": "ind-2026-001"}, store, make_llm(), TODAY)
    wb = load_workbook(io.BytesIO(store.get(out["matrix"])))
    ws = wb["Matriz de cumplimiento"]
    assert ws.max_row == 11 and ws.data_validations.dataValidation
    assert str(wb["Resumen"]["B6"].value).startswith("=COUNTIF(")
    prop = [k for k in store.list("rfp/outputs/ind-2026-001/") if k.endswith("propuesta.docx")][0]
    from docx import Document

    text = "\n".join(p.text for p in Document(io.BytesIO(store.get(prop))).paragraphs)
    assert "[PENDIENTE: Departamento legal]" in text and "99.95%" in text


def test_decision_rules():
    meta = RfpMeta.model_validate({"due_date": {"value": "2027-01-15"}})
    from rfp_agent.schemas import ReviewedAnswer

    def a(c, m=True):
        return ReviewedAnswer(requirement_id="R", answer="x", compliance=c, category="tecnico", mandatory=m, requirement="r")

    d: BidDecision = pipeline.bid_decision([a("cumple"), a("cumple"), a("parcial", False)], meta, {}, 0.9, TODAY)
    assert d.recommendation == "participar" and d.score >= 70
    assert pipeline.bid_decision([a("cumple"), a("requiere_sme")], meta, {}, 0.9, TODAY).recommendation == "participar_con_condiciones"
    assert pipeline.bid_decision([a("no_cumple")], meta, {}, 1.0, TODAY).recommendation == "no_participar"


def test_expired_library_excluded(store):
    lib, _ = app.library(store, TODAY)
    assert "A-SOC-OLD" not in {x.id for x in lib}


def test_questionnaire_without_question_column_fails():
    from openpyxl import Workbook

    wb = Workbook()
    wb.active.append(["Columna A", "Columna B"])
    buf = io.BytesIO()
    wb.save(buf)
    with pytest.raises(ValueError):
        pipeline.questionnaire_requirements(buf.getvalue(), "q")
