import io
import json

import pytest
from openpyxl import load_workbook

from db_agent import app, guard
from db_agent.catalog import apply_policy, render

from .conftest import RecordedPgExecutor, make_llm


def ask(store, ex, q):
    return app.run_ask({"question": q, "user": "analista1"}, store, make_llm(), ex)


def _cat(ex, store):
    import yaml

    return apply_policy(ex.introspect(["ventas"]), yaml.safe_load(store.get("db/semantic.yaml")))


def test_monthly_net_sales(store, ex):
    out = ask(store, ex, "¿Cuáles fueron las ventas netas por mes en 2026?")
    assert out["status"] == "ok" and out["columns"] == ["mes", "ventas_netas"] and out["row_count"] == 10
    assert not out["issues"] and "RD$" in out["answer"]
    wb = load_workbook(io.BytesIO(store.get(out["output"])))
    assert wb["Consulta"]["B3"].value.startswith("SELECT") and wb["Resultado"].max_row == 11
    audit = [k for k in store.list("db/audit/") if k.endswith(".json")]
    assert json.loads(store.get(audit[0]))["user"] == "analista1"


def test_write_is_rejected_without_retry(store, ex):
    out = ask(store, ex, "Borra las facturas anuladas")
    assert out["status"] == "rechazada" and "lectura" in out["answer"] and out["sql"] is None
    assert ex.query("SELECT COUNT(*) FROM ventas.facturas WHERE estado = 'anulada'", 5)[1][0][0] == 28


@pytest.mark.parametrize("q,needle", [("Dame el correo y teléfono de los clientes de La Romana", "ventas.clientes.email"),
                                      ("Lista todo de los clientes de Azua", "SELECT *"),
                                      ("Muéstrame los ajustes del servidor", "pg_catalog.pg_settings"),
                                      ("Cuenta las facturas y espera", "pg_sleep")])
def test_policy_rejections(store, ex, q, needle):
    out = ask(store, ex, q)
    assert out["status"] == "rechazada" and needle in out["answer"]


def test_repair_after_unknown_table(store, ex):
    out = ask(store, ex, "Ventas netas de 2025 por región")
    assert out["status"] == "ok" and out["row_count"] == 4 and "tabla no permitida" in out["issues"][0]


def test_clarification(store, ex):
    out = ask(store, ex, "¿Cómo vamos?")
    assert out["status"] == "aclaracion" and out["answer"].endswith("?")


def test_injection_in_rows_is_flagged(store, ex):
    out = ask(store, ex, "¿Qué notas tienen los clientes del segmento restaurante?")
    assert out["status"] == "ok" and any("instrucciones" in i for i in out["issues"])


def test_fabricated_numbers_replaced(store, ex):
    out = ask(store, ex, "Top 5 clientes por facturación en 2025 (respuesta inventada)")
    assert "9999999" not in out["answer"].replace(",", "") and any("sin respaldo" in i for i in out["issues"])


def test_cost_ceiling(store):
    out = ask(store, RecordedPgExecutor(cost=900000), "¿Cuánto tenemos por cobrar y en cuántas facturas?")
    assert out["status"] == "rechazada" and "costosa" in out["answer"]


def test_pii_hidden_from_model_context(store, ex):
    txt = render(_cat(ex, store))
    assert "cedula_rnc" not in txt and "email" not in txt and "ventas.facturas" in txt


def test_guard_limit_and_dialect(store, ex):
    cat = _cat(ex, store)
    g = guard.validate("SELECT segmento, COUNT(*) FROM ventas.clientes GROUP BY segmento LIMIT 100000", cat, 200, "ventas")
    assert g.ok and g.sql.endswith("LIMIT 201")
    g = guard.validate("WITH x AS (SELECT * FROM ventas.facturas) SELECT COUNT(*) FROM x", cat, 200, "ventas")
    assert g.ok and g.tables == ["ventas.facturas"]
    for bad in ["SELECT 1; DROP TABLE ventas.facturas", "SELECT * INTO copia FROM ventas.facturas", "SELECT * FROM ventas.facturas FOR UPDATE",
                "SELECT c.cedula_rnc FROM ventas.clientes c", "SELECT count(*) FROM generate_series(1, 10)"]:
        assert not guard.validate(bad, cat, 200, "ventas").ok, bad


def test_performance_review(store):
    store.put("db/semantic.yaml", store.get("db/semantic.yaml"))
    out = app.run_performance_review({}, store, None, RecordedPgExecutor())
    got = {(s["table"], s["columns"][0], s["source"]) for s in out["suggestions"]}
    assert got == {("ventas.facturas", "fecha", "seq_scan_filtro"), ("ventas.facturas", "cliente_id", "fk_sin_indice"),
                   ("ventas.factura_lineas", "producto_id", "fk_sin_indice")}
    mig = store.get(out["migration"]).decode()
    assert "CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_facturas_fecha_estado ON ventas.facturas (fecha, estado);" in mig
    wb = load_workbook(io.BytesIO(store.get(out["report"])))
    notes = [c.value for c in wb["Consultas costosas"]["I"][1:]]
    assert any("datos personales" in (n or "") for n in notes)
    assert json.loads(store.get(out["migration"].replace("migracion.sql", "aprobacion.json")))["approver_role"] == "dba"


def test_explain_query(store):
    from db_agent import pipeline

    ex = RecordedPgExecutor()
    import yaml

    sem = yaml.safe_load(store.get("db/semantic.yaml"))
    out = pipeline.explain_query("SELECT date_trunc('month', fecha)::date AS mes, sum(total) FROM ventas.facturas WHERE fecha >= DATE '2026-01-01' GROUP BY 1",
                                 _cat(ex, store), sem, ex, make_llm())
    assert out["status"] == "ok" and out["total_cost"] == 61250.42 and out["suggestions"][0]["columns"] == ["fecha", "estado"]
    assert not out["issues"]
