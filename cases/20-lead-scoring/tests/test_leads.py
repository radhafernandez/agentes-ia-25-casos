"""Caso 20: modelo calibrado, señales verificadas, enrutamiento, consentimiento, grupo de control, CRM y MLOps."""

import io
import json
from urllib.parse import unquote

import httpx
import pytest
from openpyxl import load_workbook

from lead_agent import app, crm, model, routing

from .conftest import make_llm


def score(store, lead_id, **kw):
    return app.run_score_lead({"lead_id": lead_id, **kw}, store, make_llm())


def scored(store, lead_id):
    return json.loads(store.get(f"leads/scored/{lead_id}.json"))


def test_model_quality_and_recovered_effects(trained_model):
    v = trained_model["validation"]
    assert v["auc"] >= 0.75 and v["lift_top_decile"] >= 2.5 and v["ece"] <= 0.05
    assert trained_model["gate"]["passed"] and not trained_model["gate"]["segment_flags"]
    c = trained_model["coef"]
    assert c["source=referido"] > 0 > c["source=lista_fria"] and c["seniority=estudiante"] < 0 < c["demo_requested"]
    assert "country" not in json.dumps(list(c)) and "region" not in json.dumps(list(c))  # sin variables de región en el modelo


def test_explanations_are_exact_for_linear_model(trained_model):
    row = {"source": "referido", "industry": "salud", "seniority": "director", "timeline": "trimestre", "decision_role": "decisor",
           "employees": 800, "pages_viewed": 12, "demo_requested": 1, "email_engagement": 0.6, "budget_mentioned": 1}
    s = model.score(trained_model, row)
    base = sum(trained_model["coef"].get(f"{c}={v}", 0) * p for c, d in trained_model["category_freq"].items() for v, p in d.items())
    z = trained_model["intercept"] + base + sum(s["contributions"].values())
    assert abs(1 / (1 + 2.718281828459045 ** -z) - s["probability"]) < 1e-6  # la suma de contribuciones reconstruye el logit


def test_high_intent_lead_scored_routed_and_drafted(store):
    out = score(store, "L-1001")
    assert out["decile"] >= 9 and out["route"]["team"] == "salud" and out["route"]["rep"] == "Gabriela Núñez"
    rec = scored(store, "L-1001")
    assert rec["signals"]["budget_amount"] == 80000 and rec["signals"]["timeline"] == "trimestre" and rec["signals"]["decision_role"] == "decisor"
    assert rec["features"]["industry"] == "salud" and rec["company"] == "Clínicas del Caribe"
    assert out["first_message"].startswith("Hola Laura") and len(out["explanation"].splitlines()) <= 3
    pushed = json.loads(store.get("leads/crm/L-1001.json"))
    assert pushed["fields"]["ai_lead_score"] == out["score"] and pushed["owner"] is None  # asignación como sugerencia por defecto


def test_free_email_no_enrichment_and_invented_number_falls_back(store):
    out = score(store, "L-1002")
    rec = scored(store, "L-1002")
    assert rec["enrichment"].startswith("correo gratuito") and rec["features"]["seniority"] == "estudiante"
    assert out["decile"] <= 3 and out["route"]["team"] == "caribe"
    assert out["explanation"].startswith("Probabilidad estimada") and any("plantilla" in i for i in out["issues"])


def test_injection_discards_text_signals(store):
    out = score(store, "L-1003")
    rec = scored(store, "L-1003")
    assert rec["signals"]["timeline"] == "desconocido" and rec["signals"]["decision_role"] == "desconocido"
    assert any("instrucciones dirigidas a la IA" in i for i in out["issues"]) and out["decile"] < 9


def test_no_enrichment_consent_and_invented_budget_discarded(store):
    score(store, "L-1004")
    rec = scored(store, "L-1004")
    assert rec["enrichment"] == "sin consentimiento de enriquecimiento" and rec["features"]["industry"] == "desconocido"
    assert rec["signals"]["budget_mentioned"] is False and rec["signals"]["timeline"] == "semestre"
    assert any("budget_mentioned" in i for i in rec["issues"]) and rec["route"]["team"] == "andina"


def test_opt_out_not_processed(store):
    out = score(store, "L-1005")
    assert out["status"] == "excluido_opt_out"
    with pytest.raises(FileNotFoundError):
        store.get("leads/crm/L-1005.json")


def test_promises_and_foreign_numbers_removed_from_draft(store):
    out = score(store, "L-1006")
    assert out["first_message"] == "" and any("descarta" in i for i in out["issues"])
    assert scored(store, "L-1006")["signals"]["competitor_mentioned"] is True


def test_control_group_hides_score_from_rep(store):
    lead = json.loads(store.get("leads/inbox/L-1001.json")) | {"lead_id": "L-2040"}
    out = app.run_score_lead({"lead": lead}, store, make_llm())
    assert out["status"] == "grupo_control" and out["score"] is None and out["first_message"] == ""
    pushed = json.loads(store.get("leads/crm/L-2040.json"))["fields"]
    assert pushed == {"ai_control_group": True, "ai_model_version": scored(store, "L-2040")["model_version"]}
    assert scored(store, "L-2040")["probability"] > 0  # se guarda para medir el efecto


def test_capacity_and_release(store):
    rules = routing.load_rules(store)
    rules["teams"]["mexico"][0]["capacity"] = 1
    row = {"industry": "retail", "employees": 100, "country": "MX"}
    assert routing.assign(rules, row, 5, store, True)["rep"]["id"] == "r-mex-1"
    assert routing.assign(rules, row, 5, store, True)["rep"] is None
    routing.release(store, "r-mex-1")
    assert routing.assign(rules, row, 5, store, False)["rep"]["id"] == "r-mex-1"


def test_score_pending_is_idempotent(store):
    first = app.run_score_pending({}, store, make_llm())
    assert sorted(first["scored"]) == ["L-1001", "L-1002", "L-1003", "L-1004", "L-1005", "L-1006"] and not first["errors"]
    again = app.run_score_pending({}, store, make_llm())
    assert again["scored"] == [] and again["skipped"] == 6


def test_agent_cannot_publish_models():
    assert "promote_model" not in app.ACTIONS and all(t.__name__ != "promote_model" for t in app.TOOLS)


def test_promote_script_local(store, monkeypatch, capsys):
    import scripts.promote_model as pm

    out = app.run_train({}, store)
    monkeypatch.setenv("AGENT_CLOUD", "local")
    monkeypatch.setattr("agentkit.storage.get_store", lambda *a, **k: store)
    monkeypatch.setattr("sys.argv", ["promote_model.py", "--version", out["version"], "--approver", "duenia.modelo"])
    assert pm.main() == 0 and json.loads(store.get("leads/models/current.json"))["approval"]["approver"] == "duenia.modelo"


def test_train_promote_requires_gate_approver_and_justification(store):
    out = app.run_train({}, store)
    v = out["version"]
    assert out["gate"]["passed"]
    ws = load_workbook(io.BytesIO(store.get(f"leads/models/candidates/{v}/ficha.xlsx")))["Resumen"]
    assert any(r[0].value == "AUC" for r in ws.iter_rows())
    with pytest.raises(PermissionError):
        app.run_promote_model({"version": v}, store)
    m = json.loads(store.get(f"leads/models/candidates/{v}/model.json"))
    m["gate"]["needs_justification"] = True
    store.put(f"leads/models/candidates/{v}/model.json", json.dumps(m).encode())
    with pytest.raises(PermissionError):
        app.run_promote_model({"version": v, "approver": "jefa.ventas"}, store)
    res = app.run_promote_model({"version": v, "approver": "jefa.ventas", "justification": "Segmento con menos de un ciclo de ventas; se revisa en 60 días"}, store)
    assert res["published"] == v and json.loads(store.get("leads/models/current.json"))["approval"]["approver"] == "jefa.ventas"
    m["gate"]["passed"] = False
    store.put(f"leads/models/candidates/{v}/model.json", json.dumps(m).encode())
    with pytest.raises(PermissionError):
        app.run_promote_model({"version": v, "approver": "x", "justification": "x" * 30}, store)


def test_outcomes_feed_training_and_monitor(store):
    app.run_score_pending({}, store, make_llm())
    app.run_record_outcome({"lead_id": "L-1001", "outcome": "convertido"}, store)
    app.run_record_outcome({"lead_id": "L-1002", "outcome": "descalificado", "rep_flag": "puntuacion_alta", "comment": "estudiante"}, store)
    with pytest.raises(ValueError):
        app.run_record_outcome({"lead_id": "L-1003", "outcome": "ganado"}, store)
    rows = app._training_rows(store)
    assert any(r.get("lead_id") == "L-1001" and r["converted"] == 1 for r in rows)
    rep = app.run_monitor({}, store)
    assert rep["ab_test"]["treated_n"] == 2 and rep["report"].endswith("rendimiento.xlsx")


def test_drift_detects_shift(trained_model):
    import csv

    from .conftest import SAMPLE

    rows = list(csv.DictReader((SAMPLE / "leads/history/historico.csv").read_text(encoding="utf-8").splitlines()))[-400:]
    assert max(model.drift(trained_model, rows).values()) < 0.1
    shifted = [r | {"source": "lista_fria", "pages_viewed": 0} for r in rows]
    d = model.drift(trained_model, shifted)
    assert d["source"] > 0.2 and d["pages_viewed"] > 0.2


def test_forget_lead_removes_personal_data(store):
    score(store, "L-1001")
    app.run_forget_lead({"lead_id": "L-1001"}, store)
    rec = scored(store, "L-1001")
    assert rec["first_message"] == "" and "budget_quote" not in rec["signals"] and rec["features"]["industry"] == "salud"
    with pytest.raises(FileNotFoundError):
        store.get("leads/inbox/L-1001.json")


def test_crm_adapters_map_fields_and_validate_inputs(store, monkeypatch):
    cfg = app._crm_cfg(store)
    seen = []

    def handler(req: httpx.Request):
        seen.append((req.method, str(req.url), req.content.decode() if req.content else ""))
        if str(req.url).endswith("/token"):
            return httpx.Response(200, json={"access_token": "tok"})
        if req.method == "GET" and "query" in str(req.url):
            return httpx.Response(200, json={"records": [{"Id": "00Q1"}]})
        if req.method == "GET":
            return httpx.Response(200, json={"name": "Ana", "email": "a@b.com", "country": "co", "consent_contact": "true", "pages_viewed": "3"})
        return httpx.Response(204)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    monkeypatch.setenv("SALESFORCE_CREDENTIALS", json.dumps({"instance_url": "https://acme.my.salesforce.com", "client_id": "c", "client_secret": "s"}))
    sf = crm.get_crm(cfg | {"provider": "salesforce"}, store, client)
    lead = sf.get_lead("00Q1")
    assert lead["country"] == "CO" and lead["consent"]["contact"] is True and lead["pages_viewed"] == 3
    assert sf.list_new("2026-11-29T00:00:00Z") == ["00Q1"]
    sf.update("00Q1", {"score": 87, "decile": 10}, owner_id="005A0000001")
    body = json.loads(seen[-1][2])
    assert body == {"ai_lead_score": 87, "ai_lead_decile": 10, "OwnerId": "005A0000001"}
    with pytest.raises(ValueError):
        sf.list_new("2026-11-29' OR 1=1")
    with pytest.raises(ValueError):
        sf.get_lead("00Q1/../../x")
    monkeypatch.setenv("HUBSPOT_TOKEN", "pat")
    hs = crm.get_crm(cfg | {"provider": "hubspot"}, store, client)
    hs.update("501", {"score": 40})
    assert seen[-1][0] == "PATCH" and json.loads(seen[-1][2]) == {"properties": {"ai_lead_score": 40}}
    monkeypatch.setenv("DYNAMICS_URL", "https://org.crm.dynamics.com")
    monkeypatch.setenv("DYNAMICS_CREDENTIALS", json.dumps({"tenant_id": "t", "client_id": "c", "client_secret": "s"}))
    dy = crm.get_crm(cfg | {"provider": "dynamics"}, store, client)
    dy.update("8f2c1d4e-1111-2222-3333-444455556666", {"score": 55}, owner_id="aaaa-bbbb")
    assert json.loads(seen[-1][2])["ownerid@odata.bind"] == "/systemusers(aaaa-bbbb)"
    assert any("org.crm.dynamics.com/.default" in unquote(c) for _, _, c in seen)
