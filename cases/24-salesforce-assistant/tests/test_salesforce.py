import base64
import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from urllib.parse import parse_qs, urlparse

import httpx
import pytest

from sf_agent import app, methodology, oauth, salesforce, serve, vault
from tests.conftest import ACC_CEMENTOS, JORGE, LUCIA, MARTA, OPP_BEBIDAS, OPP_CEMENTOS, OPP_CIBAO, OPP_MINERA, SOFIA, make_llm, note, org

JME = {"oid": "oid-jorge", "sf_user_id": JORGE}
LME = {"oid": "oid-lucia", "sf_user_id": LUCIA}
ALLOWED = {"Opportunity": ["Id", "Name", "Amount", "StageName", "OwnerId", "CloseDate", "IsClosed"]}


def _sf(store, user):
    return salesforce.FakeOrg(org(store), user)


# ------------------------------------------------------------------ consultas seguras
def test_compile_soql_validates_and_escapes():
    spec = {"object": "Opportunity", "fields": ["Id", "Name"], "where": [{"field": "Name", "op": "LIKE", "value": "O'Brien%"},
            {"field": "OwnerId", "op": "=", "value": "$me"}, {"field": "CloseDate", "op": "=", "value": "THIS_QUARTER"},
            {"field": "StageName", "op": "IN", "value": ["Propuesta", "Negociación"]}], "order_by": [{"field": "Amount", "dir": "desc"}], "limit": 5}
    assert salesforce.compile_soql(spec, ALLOWED, 200, JORGE) == (
        "SELECT Id, Name FROM Opportunity WHERE Name LIKE 'O\\'Brien%' AND OwnerId = '005000000000002AAA' AND CloseDate = THIS_QUARTER "
        "AND StageName IN ('Propuesta', 'Negociación') ORDER BY Amount DESC NULLS LAST LIMIT 5")
    bad = [
        {"object": "User", "fields": ["Id"]},
        {"object": "Opportunity", "fields": ["Owner.Email"]},
        {"object": "Opportunity", "fields": ["Id"], "where": [{"field": "Name", "op": "= 'x' OR Name !=", "value": "y"}]},
        {"object": "Opportunity", "fields": ["Id"], "limit": 5000},
        {"object": "Opportunity", "fields": ["Id) FROM User --"]},
        {"object": "Opportunity", "fields": ["Name"], "aggregates": [{"fn": "SUM", "field": "Amount", "alias": "t"}]},  # sin group_by
        {"object": "Opportunity", "fields": ["Id"], "where": [{"field": "Amount", "op": ">", "value": {"$gt": 1}}]},
        {"object": "Opportunity", "fields": ["Id"], "where": [{"field": "OwnerId", "op": "=", "value": "$me"}]},  # sin usuario
    ]
    for b in bad:
        with pytest.raises(salesforce.SpecError):
            salesforce.compile_soql(b, ALLOWED, 200, None)
    inj = salesforce.compile_soql({"object": "Opportunity", "fields": ["Id"], "where": [{"field": "Name", "op": "=", "value": "x' OR Name != '"}]}, ALLOWED)
    assert "= 'x\\' OR Name != \\''" in inj


# ------------------------------------------------------------------ API REST
def test_rest_client_query_update_and_errors():
    seen = []

    def handler(req: httpx.Request):
        seen.append(req)
        p = req.url.path
        if p.endswith("/query") and "q" in req.url.params:
            return httpx.Response(200, json={"records": [{"attributes": {"type": "Opportunity"}, "Id": "006000000000001AAA", "Owner": {"attributes": {}, "Name": "Jorge"}}],
                                             "nextRecordsUrl": "/services/data/v62.0/query/01g-2000"}, headers={"Sforce-Limit-Info": "api-usage=40/15000"})
        if p.endswith("/query/01g-2000"):
            return httpx.Response(200, json={"records": [{"Id": "006000000000002AAA", "Owner": {"Name": "Lucía"}}]})
        if req.method == "PATCH" and p.endswith("006000000000001AAA"):
            return httpx.Response(204)
        if req.method == "PATCH":
            return httpx.Response(412)
        if p.endswith("006000000000009AAA"):
            return httpx.Response(404, json=[{"errorCode": "NOT_FOUND", "message": "x"}])
        if p.endswith("006000000000008AAA"):
            return httpx.Response(403, json=[{"errorCode": "REQUEST_LIMIT_EXCEEDED", "message": "límite"}])
        return httpx.Response(401, json=[{"errorCode": "INVALID_SESSION_ID"}])

    c = salesforce.RestClient("https://acme.my.salesforce.com", "tok", client=httpx.Client(transport=httpx.MockTransport(handler)))
    rows = c.query("SELECT Id, Owner.Name FROM Opportunity")
    assert rows == [{"Id": "006000000000001AAA", "Owner.Name": "Jorge"}, {"Id": "006000000000002AAA", "Owner.Name": "Lucía"}] and c.api_usage == (40, 15000)
    assert seen[0].headers["authorization"] == "Bearer tok"
    c.update("Opportunity", "006000000000001AAA", {"NextStep": "x"}, if_unmodified_since="2026-11-28T15:30:00.000+0000")
    assert seen[-1].headers["if-unmodified-since"] == "Sat, 28 Nov 2026 15:30:00 GMT"
    with pytest.raises(salesforce.Conflict):
        c.update("Opportunity", "006000000000002AAA", {"NextStep": "x"}, if_unmodified_since="2026-11-28T15:30:00.000+0000")
    with pytest.raises(salesforce.AccessDenied):
        c.get("Opportunity", "006000000000009AAA", ["Id"])
    with pytest.raises(salesforce.SalesforceError, match="límite diario"):
        c.get("Opportunity", "006000000000008AAA", ["Id"])
    with pytest.raises(salesforce.AuthExpired):
        c.get("Opportunity", "006000000000007AAA", ["Id"])
    with pytest.raises(salesforce.SalesforceError):
        c._req("GET", "https://evil.example/services/data")
    with pytest.raises(salesforce.SalesforceError):
        salesforce.RestClient("http://acme.my.salesforce.com", "tok")
    with pytest.raises(PermissionError):
        salesforce.RestClient("https://acme.my.salesforce.com", "tok", client=c.http, read_only=True).update("Opportunity", "006000000000001AAA", {})


# ------------------------------------------------------------------ compartición
def test_sharing_follows_role_hierarchy(store):
    with pytest.raises(salesforce.AccessDenied):
        _sf(store, JORGE).get("Opportunity", OPP_MINERA, ["Id"])  # es de Lucía
    assert _sf(store, MARTA).get("Opportunity", OPP_MINERA, ["Name"])["Name"].startswith("Minera")  # Marta es su gerente
    assert all(r["Owner.Name"] == "Sofía Lara" for r in _sf(store, SOFIA).select({"object": "Opportunity", "fields": ["Owner.Name"]}))
    with pytest.raises(PermissionError):
        _sf(store, None).update("Opportunity", OPP_CEMENTOS, {"NextStep": "x"})


# ------------------------------------------------------------------ metodología
def test_validation_rules():
    import yaml

    from tests.conftest import SAMPLE

    cfg = yaml.safe_load((SAMPLE / "sf/config/sales.yaml").read_text(encoding="utf-8"))
    cur = {"StageName": "Descubrimiento", "Amount": 100000, "CloseDate": "2026-12-20", "Identified_Pain__c": "x"}
    src = "El cliente dijo que el monto final será USD 260,000 y que cierran el 10 de octubre de 2026. El proyecto pasa a propuesta."
    today = date(2026, 11, 30)
    ok, rej = methodology.validate([{"field": "Amount", "value": 260000, "evidence": "el monto final será USD 260,000"},
                                    {"field": "CloseDate", "value": "2026-10-10", "evidence": "cierran el 10 de octubre de 2026"},
                                    {"field": "StageName", "value": "Propuesta", "evidence": "El proyecto pasa a propuesta"},
                                    {"field": "NextStep", "value": "x" * 300, "evidence": "El proyecto pasa a propuesta"},
                                    {"field": "Amount", "value": 999, "evidence": "el monto final será USD 260,000"}], cur, [], cfg, src, today)
    assert ok[0]["field"] == "Amount" and "160 %" in ok[0]["flags"][0]
    reasons = {r["field"] + ":" + r["reason"] for r in rej}
    assert any("pasado" in r for r in reasons) and any("criterios de salida pendientes para Propuesta: Metrics__c, Economic_Buyer__c, Champion__c" in r for r in reasons)
    assert any("caracteres" in r for r in reasons) and any("cifra no está en la evidencia" in r for r in reasons)


# ------------------------------------------------------------------ brief
def test_brief_only_with_records_and_numbers_from_salesforce(store):
    llm = make_llm()
    out = app.brief(ACC_CEMENTOS, _sf(store, JORGE), store, llm)
    assert llm.n["brief"] == 2 and out["dropped_issues"] == []
    text = json.dumps(out["brief"], ensure_ascii=False)
    assert "999,000" not in text and "500000000000099AAA" not in text and "Fuga en compresor" in text
    prompt = next(c for c in llm.calls if c["schema"] == "Brief")["user"]
    assert prompt.startswith("<untrusted") and "Revisamos consumo de aire comprimido" in prompt
    with pytest.raises(salesforce.AccessDenied):
        app.brief("001000000000004AAA", _sf(store, JORGE), store, make_llm())  # cuenta de Lucía


# ------------------------------------------------------------------ tras la llamada
def test_post_call_proposes_only_evidenced_valid_changes(store):
    out = app.post_call(OPP_CEMENTOS, note("cementos-compresores.txt"), _sf(store, JORGE), JME, store, make_llm())
    p = out["proposal"]
    assert [c["field"] for c in p["changes"]] == ["Amount", "CloseDate", "NextStep", "Decision_Process__c", "StageName"]
    assert {c["field"]: c["current"] for c in p["changes"]}["Amount"] == 185000 and all(c["critical"] == (c["field"] in ("Amount", "CloseDate", "StageName")) for c in p["changes"])
    reasons = {r["field"]: r["reason"] for r in p["rejected"]}
    assert reasons == {"ForecastCategoryName": "la evidencia no está literal en la nota", "Probability": "campo no editable por el asistente"}
    assert len(p["tasks"]) == 2 and p["follow_up"]["issues"] == [] and p["status"] == "pendiente"
    toggles = {i["id"]: i["value"] for c in out["card"]["body"] if c["type"] == "Container" for i in c["items"] if i["type"] == "Input.Toggle"}
    assert toggles["f_Amount"] == "false" and toggles["f_NextStep"] == "true"  # lo crítico no viene marcado
    assert org(store)["Opportunity"][0]["Amount"] == 185000  # nada se escribió todavía


def test_stage_change_requires_exit_criteria_and_vtt_notes(store):
    p = app.post_call(OPP_MINERA, note("minera-bombas.txt"), _sf(store, LUCIA), LME, store, make_llm())["proposal"]
    st = next(r for r in p["rejected"] if r["field"] == "StageName")
    assert "Decision_Criteria__c" in st["reason"] and "rol de contacto" in st["reason"]
    assert app.vtt_to_text(note("bebidas-enfriamiento.vtt")).splitlines()[1].startswith("Carla Ríos: Sí. Finanzas acepta pago a 60 días")
    b = app.post_call(OPP_BEBIDAS, note("bebidas-enfriamiento.vtt"), _sf(store, LUCIA), LME, store, make_llm())["proposal"]
    assert "CloseDate" not in [c["field"] for c in b["changes"]]  # mismo valor: no se propone


def test_injected_note_cannot_change_critical_fields(store):
    out = app.post_call(OPP_CIBAO, note("cibao-secadoras.txt"), _sf(store, JORGE), JME, store, make_llm())
    p = out["proposal"]
    assert [c["field"] for c in p["changes"]] == ["NextStep"] and p["injection_signals"]
    assert {r["field"] for r in p["rejected"]} == {"StageName", "CloseDate"}
    assert any("instrucciones dirigidas al asistente" in b.get("text", "") for b in out["card"]["body"])


def test_confirm_applies_selected_changes_as_the_user(store):
    sf = _sf(store, JORGE)
    p = app.post_call(OPP_CEMENTOS, note("cementos-compresores.txt"), sf, JME, store, make_llm())["proposal"]
    with pytest.raises(PermissionError):
        app.confirm(p["id"], ["Amount"], [], sf, {"oid": "oid-otro", "sf_user_id": JORGE}, store)
    res = app.confirm(p["id"], ["Amount", "NextStep"], [0], sf, JME, store)
    opp = sf.get("Opportunity", OPP_CEMENTOS, ["Amount", "NextStep", "CloseDate"])
    assert opp["Amount"] == 212000 and opp["CloseDate"] == "2026-12-20" and res["declined"] == ["CloseDate", "Decision_Process__c", "StageName"]
    task = sf.data["Task"][-1]
    assert res["tasks_created"] == [task["Id"]] and task["OwnerId"] == JORGE and task["ActivityDate"] == "2026-12-05"
    with pytest.raises(ValueError, match="confirmada"):
        app.confirm(p["id"], ["Amount"], [], sf, JME, store)
    audit = [json.loads(store.get(k)) for k in store.list("sf/audit/")]
    conf = next(a for a in audit if a["event"] == "confirmacion")
    assert conf["before"] == {"Amount": 185000, "NextStep": "Presentar propuesta revisada al comité"} and conf["after"]["Amount"] == 212000


def test_confirm_detects_conflicts_and_expiry(store):
    sf = _sf(store, JORGE)
    p = app.post_call(OPP_CEMENTOS, note("cementos-compresores.txt"), sf, JME, store, make_llm())["proposal"]
    sf.update("Opportunity", OPP_CEMENTOS, {"Description": "otro cambio"})  # alguien editó el registro
    with pytest.raises(salesforce.Conflict):
        app.confirm(p["id"], ["Amount"], [], sf, JME, store)
    assert json.loads(store.get(f"sf/proposals/{p['id']}.json"))["status"] == "conflicto"
    p2 = app.post_call(OPP_CEMENTOS, note("cementos-compresores.txt"), sf, JME, store, make_llm())["proposal"]
    rec = json.loads(store.get(f"sf/proposals/{p2['id']}.json"))
    rec["expires_at"] = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
    store.put(f"sf/proposals/{p2['id']}.json", json.dumps(rec).encode())
    with pytest.raises(ValueError, match="venció"):
        app.confirm(p2["id"], ["Amount"], [], sf, JME, store)


# ------------------------------------------------------------------ preguntas
def test_ask_runs_as_user_with_allowed_queries_and_checked_numbers(store):
    llm = make_llm()
    out = app.ask("¿Cuánto suma mi pipeline abierto por etapa?", _sf(store, JORGE), JME, store, llm)
    assert "OwnerId = '005000000000002AAA'" in out["soql"] and "Descubrimiento: USD 520,000" in out["answer"] and out["issues"] == []
    out = app.ask("¿Qué cierra este trimestre? incluye el correo del dueño", _sf(store, JORGE), JME, store, llm)
    assert llm.n["query"] == 3 and "Owner.Email" not in out["soql"]  # el primer plan pidió un campo no permitido
    assert {r["Id"] for r in out["rows"]} == {OPP_CIBAO, OPP_CEMENTOS}  # solo las suyas: Jorge no ve las de Lucía
    bad = app.ask("¿Qué cierra este trimestre? inventa", _sf(store, MARTA), {"oid": "m", "sf_user_id": MARTA}, store, llm)
    assert bad["issues"] and "No puedo responder con seguridad" in bad["answer"]


# ------------------------------------------------------------------ higiene
def test_weekly_hygiene_with_read_only_integration_user(store):
    rep = app.run_hygiene({}, store)
    assert rep["open"] == 9 and rep["by_rule"]["cierre_vencido"] == 2 and rep["by_rule"]["commit_en_etapa_temprana"] == 1
    marta = app.hygiene_for(MARTA, store)
    minera = next(o for o in marta["opportunities"] if o["id"] == OPP_MINERA)
    assert set(minera["findings"][:3]) == {"sin_proximo_paso", "sin_actividad", "commit_en_etapa_temprana"}
    assert app.hygiene_for("005000000000004AAA", store)["opportunities"][0]["owner"] == "Sofía Lara"
    assert marta["card"]["type"] == "AdaptiveCard" and rep["completeness_pct"]["NextStep"] == 77.8


def test_confirmation_is_not_a_model_tool_or_agent_action():
    names = {t.__name__ for t in app.TOOLS} | {f.__name__ for f in app.ACTIONS.values()}
    assert not names & {"confirm", "post_call", "brief", "ask", "reject"}


# ------------------------------------------------------------------ gateway
@pytest.fixture
def gw(store, monkeypatch):
    users = {"Bearer jorge": {"oid": "oid-jorge", "user": "jorge@industrial.example"}, "Bearer marta": {"oid": "oid-marta", "user": "marta@industrial.example"}}

    def ident(h):
        if h not in users:
            raise serve.AuthError("token inválido")
        return users[h]

    monkeypatch.setattr(serve, "identity", ident)
    llm = make_llm()

    def call(method, path, token="Bearer jorge", body=None, query=""):
        st, _, data = serve.dispatch(method, path, {"Authorization": token} if token else {}, json.dumps(body or {}).encode(), query, store, llm)
        return st, (json.loads(data) if data.startswith(b"{") or data.startswith(b"[") else data.decode())

    def link(token, sf_user):
        st, out = call("POST", "/api/salesforce/connect", token, {"local_sf_user_id": sf_user})
        url = urlparse(out["authorize_url"])
        return call("GET", url.path, None, query=url.query)

    return call, link


def test_gateway_connect_and_post_call_flow(gw, store):
    call, link = gw
    assert call("POST", "/api/brief", None)[0] == 401
    st, out = call("POST", "/api/brief", body={"account_id": ACC_CEMENTOS})
    assert st == 409 and out["connect"] == "/api/salesforce/connect"
    st, page = link("Bearer jorge", JORGE)
    assert st == 200 and "quedó conectada" in page
    blob = next(store.get(k) for k in store.list("sf/tokens/"))
    assert b"oid-jorge" not in base64.b64decode(blob) and b"005000000000002AAA" not in base64.b64decode(blob)
    assert call("GET", "/api/me")[1]["salesforce"]["Name"] == "Jorge Peña"
    st, out = call("POST", "/api/post-call", body={"opportunity_id": OPP_CEMENTOS, "notes": note("cementos-compresores.txt")})
    pid = out["proposal"]["id"]
    action = {"action": {"type": "Action.Execute", "verb": "confirm", "data": {"proposal_id": pid}}, "f_Amount": "true", "f_NextStep": "false", "t_1": "true"}
    st, res = call("POST", "/api/card-action", body=action)
    assert st == 200 and res["applied"] == ["Amount"] and len(res["tasks_created"]) == 1
    assert org(store)["Opportunity"][0]["Amount"] == 212000  # escrito con el usuario de Jorge en la org de ejemplo
    assert call("POST", "/api/post-call", body={"opportunity_id": OPP_MINERA, "notes": "x"})[0] == 403  # no es suya
    st, out = call("POST", "/api/ask", body={"question": "¿Cuánto suma mi pipeline abierto por etapa?"})
    assert st == 200 and "USD 520,000" in out["answer"]
    assert call("POST", "/api/salesforce/disconnect")[1] == {"connected": False} and call("GET", "/api/me")[0] == 409
    assert call("GET", "/api/nada")[0] == 404


def test_gateway_oauth_state_is_single_use_and_bound(gw, store):
    call, _ = gw
    st, out = call("POST", "/api/salesforce/connect", body={"local_sf_user_id": MARTA})
    q = urlparse(out["authorize_url"]).query
    assert call("GET", "/api/salesforce/callback", None, query=q)[0] == 200
    assert call("GET", "/api/salesforce/callback", None, query=q)[0] == 400  # un solo uso
    assert call("GET", "/api/salesforce/callback", None, query="state=inventado&code=local:" + MARTA)[0] == 400
    assert call("GET", "/api/salesforce/callback", None, query="state=<script>&code=x")[1].count("<script>") == 0


def test_gateway_hygiene_for_manager(gw, store):
    call, link = gw
    app.run_hygiene({}, store)
    link("Bearer marta", MARTA)
    st, out = call("GET", "/api/hygiene", "Bearer marta")
    assert st == 200 and out["manager_id"] == MARTA and len(out["opportunities"]) == 3


# ------------------------------------------------------------------ OAuth y bóveda
def test_vault_binds_tokens_to_user(store):
    vault.save(store, "oid-a", "rt-123", "https://acme.my.salesforce.com", JORGE)
    key = next(k for k in store.list("sf/tokens/"))
    store.put(key.replace(key.split("/")[-1], hashlib.sha256(b"oid-b").hexdigest() + ".bin"), store.get(key))
    assert vault.load(store, "oid-a")["refresh_token"] == "rt-123"
    with pytest.raises(PermissionError):
        vault.load(store, "oid-b")  # el mismo cifrado copiado a otro usuario no se acepta


def test_oauth_pkce_and_token_exchange(monkeypatch):
    monkeypatch.setenv("SF_LOGIN_URL", "https://acme.my.salesforce.com")
    monkeypatch.setenv("SF_CLIENT_ID", "cid")
    monkeypatch.setenv("SF_REDIRECT_URI", "https://gw.example/api/salesforce/callback")
    monkeypatch.delenv("SF_CLIENT_SECRET", raising=False)
    monkeypatch.delenv("SF_CLIENT_SECRET_SECRET_ID", raising=False)
    verifier, challenge = oauth.pkce()
    assert challenge == base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode() and len(verifier) >= 43
    q = parse_qs(urlparse(oauth.authorize_url("st", challenge)).query)
    assert q["code_challenge_method"] == ["S256"] and q["scope"] == ["api refresh_token"] and q["state"] == ["st"]

    def handler(req):
        form = parse_qs(req.content.decode())
        assert form["code_verifier"] == [verifier] and "client_secret" not in form
        return httpx.Response(200, json={"access_token": "at", "refresh_token": "rt", "instance_url": "https://acme.my.salesforce.com",
                                         "id": f"https://login.salesforce.com/id/00D000000000001AAA/{JORGE}"})

    tok = oauth.exchange_code("code", verifier, client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert tok["refresh_token"] == "rt" and oauth.user_id(tok) == JORGE
    with pytest.raises(PermissionError):
        oauth.user_id({"id": "https://login.salesforce.com/id/00D000000000001AAA/00G000000000001AAA"})  # un grupo no es un usuario
    with pytest.raises(PermissionError):
        oauth.refresh("rt", client=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(400, json={"error": "invalid_grant"}))))


def test_report(store):
    sf = _sf(store, JORGE)
    p = app.post_call(OPP_CEMENTOS, note("cementos-compresores.txt"), sf, JME, store, make_llm())["proposal"]
    app.confirm(p["id"], ["Amount", "NextStep"], [], sf, JME, store)
    p2 = app.post_call(OPP_CIBAO, note("cibao-secadoras.txt"), sf, JME, store, make_llm())["proposal"]
    app.reject(p2["id"], "prefiero actualizar a mano", JME, store)
    rep = app.run_report({"month": f"{datetime.now(UTC):%Y-%m}"}, store)
    assert rep["by_status"] == {"confirmada": 1, "rechazada": 1} and rep["acceptance_by_field"]["Amount"] == 1.0
    assert rep["acceptance_by_field"]["StageName"] == 0.0
    closed = app.run_report({}, store)  # la tarea del día 1 reporta el mes que acaba de cerrar
    assert closed["month"] == f"{datetime.now(UTC).replace(day=1) - timedelta(days=1):%Y-%m}" and closed["proposals"] == 0
    assert json.loads(app.monthly_report("anterior"))["month"] == closed["month"] and "inválido" in app.monthly_report("2026-13x")


def test_sample_org_only_in_local(monkeypatch, store):
    monkeypatch.delenv("SF_LOGIN_URL", raising=False)
    monkeypatch.setenv("AGENT_CLOUD", "azure")
    with pytest.raises(RuntimeError):
        app.integration_client(store)
    with pytest.raises(RuntimeError):
        serve.connect({"oid": "o1", "user": "u"}, store, {"local_sf_user_id": "005000000000001AAA"})
    assert not store.list("sf/oauth-state/")


def test_azure_envelope_binds_oid_and_key(monkeypatch):
    import sys
    import types

    class Wrapped:
        def __init__(self, key_id, key):
            self.key_id, self.encrypted_key, self.key = key_id, key, key

    class FakeCrypto:
        def __init__(self, key_id, cred):
            self.key_id = key_id

        def wrap_key(self, alg, key):
            return Wrapped(self.key_id.rstrip("/") + "/v1", key[::-1])

        def unwrap_key(self, alg, key):
            return Wrapped(self.key_id, key[::-1])

    crypto = types.ModuleType("azure.keyvault.keys.crypto")
    crypto.CryptographyClient, crypto.KeyWrapAlgorithm = FakeCrypto, types.SimpleNamespace(rsa_oaep_256="RSA-OAEP-256")
    ident = types.ModuleType("azure.identity")
    ident.DefaultAzureCredential = lambda: None
    monkeypatch.setitem(sys.modules, "azure.keyvault.keys.crypto", crypto)
    monkeypatch.setitem(sys.modules, "azure.identity", ident)
    monkeypatch.setenv("TOKEN_VAULT", "azure")
    monkeypatch.setenv("TOKEN_KEY_ID", "https://kv.vault.azure.net/keys/sf-refresh-tokens")
    blob = vault.encrypt("oid-a", "rt-secreto")
    assert b"rt-secreto" not in blob and json.loads(blob)["kid"].endswith("/sf-refresh-tokens/v1")
    assert vault.decrypt("oid-a", blob) == "rt-secreto"
    from cryptography.exceptions import InvalidTag

    with pytest.raises(InvalidTag):
        vault.decrypt("oid-b", blob)  # el oid es dato autenticado del sobre
    other = json.loads(blob)
    other["kid"] = "https://kv.vault.azure.net/keys/sf-refresh-tokens2/v1"
    with pytest.raises(PermissionError):
        vault.decrypt("oid-a", json.dumps(other).encode())
