import json
import time
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from snow_agent import answers, app, serve, snowflake
from tests.conftest import AGENT, ANA, AS_OF, GERENTE, JOSE, PEDRO, SAMPLE, ident, make_llm


def fake(login):
    return snowflake.FakeSnowflake(SAMPLE, login, AS_OF)


# ---------- Acceso por territorio y enmascaramiento (lo aplica Snowflake; la simulación lo emula) ----------

def test_row_access_by_territory():
    q = "SELECT DISTINCT territorio_id FROM VENTAS_IA.DATOS.VENTAS ORDER BY 1"
    assert [r["territorio_id"] for r in fake(JOSE).query(q)] == ["T01"]
    assert [r["territorio_id"] for r in fake(ANA).query(q)] == ["T01", "T02"]
    assert len(fake(GERENTE).query(q)) == 5
    assert len(fake(None).query(q)) == 5  # usuario de servicio (ACCESO_TOTAL)


def test_unknown_user_is_rejected_and_masking_applies():
    with pytest.raises(snowflake.AuthRejected):
        fake("desconocido@bebidas.example")
    assert fake(JOSE).query("SELECT costo FROM VENTAS_IA.DATOS.VENTAS LIMIT 1")[0]["costo"] is None
    assert fake(ANA).query("SELECT costo FROM VENTAS_IA.DATOS.VENTAS LIMIT 1")[0]["costo"] is not None
    assert fake(GERENTE).query("SELECT telefono FROM VENTAS_IA.DATOS.CLIENTES LIMIT 1")[0]["telefono"] == "***"


# ---------- Lectura y verificación de respuestas ----------

def test_parse_collects_sql_tables_and_citations():
    p = answers.parse(fake(ANA).agent_run(AGENT, "¿Cómo va el cumplimiento de cuota de este mes?"))
    assert p["sql"] and p["tools"] == ["VentasAnalyst"] and len(p["tables"]) == 1
    assert p["tables"][0]["columns"] == ["territorio", "cuota_cajas", "cajas_vendidas", "cumplimiento_pct"] and p["tables"][0]["row_count"] == 2
    s = answers.parse(fake(JOSE).agent_run(AGENT, "¿Cuánto descuento adicional puedo dar sin aprobación?"))
    assert s["citations"] and s["citations"][0]["doc_id"] == "politica_descuentos" and not s["tables"]


def test_verify_flags_numbers_not_in_results():
    p = answers.parse(fake(JOSE).agent_run(AGENT, "¿Cuál fue la venta neta total el mes pasado?"))
    v = answers.verify(p, "¿Cuál fue la venta neta total el mes pasado?")
    assert v == {"verified": False, "unverified_numbers": ["12.3 %"]}
    ok = {"text": "Venta USD 49,855.03, caída de 46.3 % y margen de 35.1 %; 6,881 cajas en 2026-10.",
          "tables": [{"rows": [["49855.03", "-46.3", "0.351", "6881", "2026-10-05"]], "title": ""}], "citations": []}
    assert answers.verify(ok)["verified"]
    assert answers.verify({"text": "Fueron 120 cajas.", "tables": [], "citations": []})["verified"] is False  # cifra sin ninguna fuente


# ---------- Gateway: ask, comentarios y compartir ----------

def test_ask_records_audit_without_token(store):
    out = app.ask("¿Cómo va el cumplimiento de cuota de este mes?", fake(ANA), ident(ANA), store)
    assert out["verified"] and out["card"]["type"] == "AdaptiveCard" and out["sql"]
    rec = json.loads(store.get(f"snow/requests/{out['request_id']}.json"))
    assert rec["user"] == ANA and rec["row_counts"] == [2]
    blob = b"".join(store.get(k) for k in store.list("snow/"))
    assert b"token-de-prueba" not in blob


def test_feedback_and_share_rules(store):
    bad = app.ask("¿Cuál fue la venta neta total el mes pasado?", fake(JOSE), ident(JOSE), store)
    assert not bad["verified"] and "Compartir" not in json.dumps(bad["card"])
    with pytest.raises(PermissionError):
        app.propose_share(bad["request_id"], "ventas-metro", ident(JOSE), store)  # cifras sin respaldo
    app.feedback(bad["request_id"], False, "el 12.3 % no existe", "", ident(JOSE), store)
    with pytest.raises(PermissionError):
        app.feedback(bad["request_id"], True, "", "", ident(ANA), store)  # pregunta de otra persona
    good = app.ask("¿Cómo va el cumplimiento de cuota de este mes?", fake(JOSE), ident(JOSE), store)
    with pytest.raises(ValueError):
        app.propose_share(good["request_id"], "canal-inventado", ident(JOSE), store)
    p = app.propose_share(good["request_id"], "ventas-metro", ident(JOSE), store)["proposal"]
    with pytest.raises(PermissionError):
        app.confirm_share(p["id"], ident(ANA), store, post=lambda *a: None)
    sent = []
    assert app.confirm_share(p["id"], ident(JOSE), store, post=lambda ch, payload: sent.append((ch, payload)))["status"] == "publicada"
    assert sent[0][0] == "ventas-metro" and sent[0][1]["attachments"][0]["contentType"] == "application/vnd.microsoft.card.adaptive"
    with pytest.raises(ValueError):
        app.confirm_share(p["id"], ident(JOSE), store, post=lambda *a: None)  # ya publicada


def test_share_expires(store, monkeypatch):
    good = app.ask("¿Cómo va el cumplimiento de cuota de este mes?", fake(JOSE), ident(JOSE), store)
    p = app.propose_share(good["request_id"], "ventas-metro", ident(JOSE), store)["proposal"]
    monkeypatch.setattr(app, "_now", lambda: datetime.now(UTC) + timedelta(hours=25))
    with pytest.raises(ValueError, match="venció"):
        app.confirm_share(p["id"], ident(JOSE), store, post=lambda *a: None)


@pytest.fixture
def entra(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    tenant, aud = "11111111-2222-3333-4444-555555555555", "api://snowflake-ventas"
    monkeypatch.setenv("ENTRA_TENANT_ID", tenant)
    monkeypatch.setenv("ENTRA_AUDIENCE", aud)
    monkeypatch.setattr(serve.auth, "_jwks", lambda url: SimpleNamespace(get_signing_key_from_jwt=lambda t: SimpleNamespace(key=key.public_key())))

    def token(upn=JOSE, scp="session:role-any", aud=aud, **extra):
        claims = {"iss": f"https://sts.windows.net/{tenant}/", "aud": aud, "tid": tenant, "oid": "oid-" + str(upn), "scp": scp,
                  "exp": int(time.time()) + 600, **({"upn": upn} if upn else {}), **extra}
        return "Bearer " + jwt.encode(claims, key, algorithm="RS256")

    return token


def call(store, method, path, token=None, body=None, post=None):
    st, _, data = serve.dispatch(method, path, {"Authorization": token} if token else {}, json.dumps(body or {}).encode(), store, post)
    return st, json.loads(data)


def test_gateway_token_rules(store, entra):
    assert call(store, "POST", "/api/ask", None, {"question": "x"})[0] == 401
    assert call(store, "POST", "/api/ask", entra(scp="User.Read"), {"question": "x"})[0] == 401          # sin alcance de Snowflake
    assert call(store, "POST", "/api/ask", entra(upn=None), {"question": "x"})[0] == 401                 # sin upn
    assert call(store, "POST", "/api/ask", entra(aud="api://otra-app"), {"question": "x"})[0] == 401     # otra audiencia
    st, out = call(store, "POST", "/api/ask", entra(upn="nadie@bebidas.example"), {"question": "x"})
    assert st == 401 and "mapeado" in out["error"]                                                          # Snowflake no lo conoce


def test_gateway_flow(store, entra):
    st, out = call(store, "POST", "/api/ask", entra(JOSE), {"question": "¿Qué clientes bajaron más su volumen en las últimas cuatro semanas?"})
    assert st == 200 and out["verified"] and out["tables"][0]["rows"][0][0] == "Colmado La Esquina"
    assert all(r[0] in {"Colmado La Esquina", "Colmado Don Pepe", "Colmado El Progreso", "Supermercado Villa Mella", "Cafetería Los Prados",
                        "Supermercado Norte Plaza", "Restaurante El Fogón", "Distribuidora Norte"} for r in out["tables"][0]["rows"])  # solo T01
    st, sh = call(store, "POST", "/api/card-action", entra(JOSE), {"action": {"verb": "share", "data": {"request_id": out["request_id"], "channel": "ventas-metro"}}})
    assert st == 200 and sh["proposal"]["status"] == "pendiente"
    sent = []
    st, done = call(store, "POST", "/api/share/confirm", entra(JOSE), {"proposal_id": sh["proposal"]["id"]}, post=lambda ch, p: sent.append(ch))
    assert st == 200 and sent == ["ventas-metro"]
    assert call(store, "POST", "/api/feedback", entra(ANA), {"request_id": out["request_id"], "correct": True})[0] == 403
    assert call(store, "GET", "/api/nada", entra(JOSE))[0] == 404


def test_cortex_client_headers_and_errors():
    seen = {}

    def handler(req: httpx.Request):
        seen["url"], seen["h"] = str(req.url), req.headers
        return httpx.Response(200, json={"role": "assistant", "content": [{"type": "text", "text": "ok"}]})

    c = snowflake.CortexClient("https://acme.snowflakecomputing.com", "tok", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert c.agent_run(AGENT, "hola")["content"][0]["text"] == "ok"
    assert seen["url"].endswith("/api/v2/databases/VENTAS_IA/schemas/APP/agents/ASISTENTE_VENTAS:run")
    assert seen["h"]["X-Snowflake-Authorization-Token-Type"] == "OAUTH" and seen["h"]["Authorization"] == "Bearer tok"
    for code, exc in ((401, snowflake.AuthRejected), (403, snowflake.AccessDenied), (400, snowflake.SnowflakeError)):
        c = snowflake.CortexClient("https://acme.snowflakecomputing.com", "tok", client=httpx.Client(transport=httpx.MockTransport(lambda r, code=code: httpx.Response(code))))
        with pytest.raises(exc):
            c.agent_run(AGENT, "hola")
    with pytest.raises(ValueError):
        snowflake.CortexClient("http://acme.snowflakecomputing.com", "tok")
    with pytest.raises(ValueError):
        c.agent_run("VENTAS_IA.APP;DROP", "hola")


def test_sample_account_only_in_local(monkeypatch, store):
    monkeypatch.setenv("AGENT_CLOUD", "aws")
    with pytest.raises(RuntimeError):
        app.service_session()
    with pytest.raises(RuntimeError):
        serve.client_for(ident(JOSE))


# ---------- Runtime: resumen semanal y uso ----------

def test_weekly_summary_per_supervisor(store, llm):
    s = app.run_weekly({"as_of": AS_OF.isoformat()}, store, llm, fake(None))
    assert s["clientes_con_caida"] == 3 and s["por_zona"] == {"Este": 1, "Metro": 1, "Norte": 1}
    ana = app.weekly_for(ANA, store)
    assert [c["cliente"] for c in ana["clientes"]] == ["Colmado La Esquina"] and ana["nota_verificada"]
    assert llm.n["weekly"] == 4  # el primer intento inventó un total y un cliente: el código pidió corregir
    assert "Colmado Pontón" not in json.dumps(app.weekly_for(PEDRO, store))  # caída menor que el umbral
    assert app.weekly_for(JOSE, store) is None  # los vendedores no reciben el resumen de zona


def test_weekly_falls_back_when_model_keeps_inventing(store):
    llm = make_llm()
    llm.on_json("WeeklyNote", lambda s, u: {"resumen": "Caída total de 9,999 cajas.", "prioridades": []})
    app.run_weekly({"as_of": AS_OF.isoformat()}, store, llm, fake(None))
    rep = app.weekly_for(ANA, store)
    assert not rep["nota_verificada"] and "9,999" not in rep["nota"]["resumen"] and "Colmado La Esquina" in rep["nota"]["resumen"]


def test_usage_report(store, monkeypatch):
    app.ask("¿Cómo va el cumplimiento de cuota de este mes?", fake(JOSE), ident(JOSE), store)
    bad = app.ask("¿Cuál fue la venta neta total el mes pasado?", fake(JOSE), ident(JOSE), store)
    app.feedback(bad["request_id"], False, "comparación inventada", "", ident(JOSE), store)
    month = f"{datetime.now(UTC):%Y-%m}"

    class Usage:
        def query(self, sql, params):
            return [{"creditos": 0.5}] if "CREDITOS_WAREHOUSE" in sql else [{"usuario": "JOSEPEREZ", "solicitudes": 2, "creditos": 0.3}]

    rep = app.run_usage({"month": month}, store, session=Usage())
    assert rep["preguntas"] == 2 and rep["verificadas_pct"] == 50.0 and rep["exactitud_reportada_pct"] == 0.0
    assert rep["incorrectas_para_bi"][0]["request_id"] == bad["request_id"] and rep["creditos_por_pregunta"] == 0.4
    closed = app.run_usage({}, store)  # la tarea del día 1 reporta el mes que acaba de cerrar
    assert closed["month"] == f"{datetime.now(UTC).replace(day=1) - timedelta(days=1):%Y-%m}" and closed["preguntas"] == 0
    assert "inválido" in app.usage_report("2026-13x")


def test_runtime_contract():
    assert set(app.ACTIONS) == {"weekly", "usage"}
    names = {t.__name__ for t in app.TOOLS}
    assert not names & {"ask", "feedback", "propose_share", "confirm_share", "cancel_share"}
    assert json.loads(app.semantic_guide())["consultas_verificadas"]


# ---------- Despliegue de objetos de Snowflake ----------

def test_deploy_renders_valid_plan(capsys):
    import yaml

    from scripts import deploy_snowflake as d

    assert d.split_sql("SELECT ';' AS a; -- comentario; con punto y coma\nCREATE AGENT X FROM SPECIFICATION $$a: 'b'; c$$;") == \
        ["SELECT ';' AS a", "CREATE AGENT X FROM SPECIFICATION $$a: 'b'; c$$"]
    with pytest.raises(ValueError):
        d.render("USE {{DB}}; {{FALTA}}", {"DB": "X"})
    with pytest.raises(ValueError):
        d.workload_identity("aws", "arn:aws:iam::123:role/x'; DROP USER y")
    with pytest.raises(ValueError):
        d.workload_identity("gcp", "sa@proyecto.iam.gserviceaccount.com")  # debe ser el uniqueId
    assert d.workload_identity("azure", "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", "11111111-2222-3333-4444-555555555555").startswith("TYPE = AZURE ISSUER")
    with pytest.raises(ValueError):
        d.main(["--dry-run", "--db", "VENTAS;DROP"])
    tenant = "11111111-2222-3333-4444-555555555555"
    assert d.main(["--dry-run", "--datos-ejemplo", "--entra-tenant", tenant, "--snowflake-app-uri", "api://snowflake-ventas",
                   "--wif", "gcp", "--wif-valor", "123456789012345678901"]) == 0
    out = capsys.readouterr().out
    assert d.main(["--dry-run", "--solo", "servicio", "--entra-tenant", tenant, "--snowflake-app-uri", "api://snowflake-ventas", "--wif", "azure",
                   "--wif-valor", "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee", "--wif-adicional", "foundry=ffffffff-bbbb-cccc-dddd-eeeeeeeeeeee"]) == 0
    assert "ADD WORKLOAD IDENTITY foundry TYPE = AZURE" in capsys.readouterr().out
    with pytest.raises(ValueError):
        d.main(["--dry-run", "--wif-adicional", "foundry=x"])
    assert "{{" not in out and "EXTERNAL_OAUTH_AUDIENCE_LIST = ('api://snowflake-ventas')" in out and "TYPE = GCP SUBJECT = '123456789012345678901'" in out
    assert out.index("ADD ROW ACCESS POLICY") < out.index("INSERT INTO VENTAS_IA.DATOS.VENTAS") < out.index("CREATE OR REPLACE AGENT")
    spec = out.split("FROM SPECIFICATION\n$$", 1)[1].split("$$", 1)[0]
    agent = yaml.safe_load(spec)
    assert agent["tool_resources"]["VentasAnalyst"]["semantic_view"] == "VENTAS_IA.SEMANTICA.VENTAS"
    sem = yaml.safe_load(d.render((d.SQL / "semantica/ventas.yaml").read_text(encoding="utf-8"), {"DB": "VENTAS_IA"}))
    names = {t["name"] for t in sem["tables"]}
    assert all(f"__{t}" in " ".join(q["sql"] for q in sem["verified_queries"]) for t in ("ventas", "clientes", "cuotas"))
    assert all(r["left_table"] in names and r["right_table"] in names for r in sem["relationships"])


def test_feedback_becomes_candidate(store, tmp_path):
    import yaml

    from scripts import feedback_to_verified as f

    bad = app.ask("¿Cuál fue la venta neta total el mes pasado?", fake(JOSE), ident(JOSE), store)
    app.feedback(bad["request_id"], False, "comparación inventada", "", ident(JOSE), store)
    good = app.ask("¿Cómo va el cumplimiento de cuota de este mes?", fake(JOSE), ident(JOSE), store)
    app.feedback(good["request_id"], True, "", "", ident(JOSE), store)
    out = tmp_path / "c.yaml"
    f.main(["--data-root", str(tmp_path / ".data"), "--out", str(out)])
    items = yaml.safe_load(out.read_text(encoding="utf-8"))["candidatas"]
    assert len(items) == 1 and items[0]["name"] == "cual_fue_la_venta_neta_total_el_mes_pasado" and "SUM(venta_neta)" in items[0]["sql"]
