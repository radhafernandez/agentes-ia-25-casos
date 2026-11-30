import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from seo_agent import app, dataset, demand, generate, site
from tests.conftest import blocks_for, fake_batch_output, make_llm

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import owner  # noqa: E402


def _cfg(store):
    return app._cfg(store)


def _cycle(store, llm=None):
    app.run_plan({}, store)
    return app.run_generate({}, store, llm or make_llm())


def _approve_latest(store, reject=()):
    bid = sorted(store.list("seo/batches/"))[-1].split("/")[-1][:-5]
    args = ["approve", "--batch", bid, "--approver", "editora@portal.example"]
    for r in reject:
        args += ["--reject", r]
    assert owner.main(args) == 0
    return app._get(store, f"seo/batches/{bid}.json")


# ------------------------------------------------------------------ datos y demanda
def test_combos_and_facts_come_from_active_inventory(store):
    rows = dataset.load_listings(store)
    stats = dataset.combos(rows)
    naco = stats[("apartamento", "alquiler", "Naco")]
    active = [r for r in rows if r["status"] == "activa" and (r["type"], r["operation"], r["sector"]) == ("apartamento", "alquiler", "Naco")]
    assert naco["active_listings"] == len(active) == 50
    assert naco["price_p10_usd"] <= naco["price_median_usd"] <= naco["price_p90_usd"]
    assert "listing_ids" not in dataset.facts(naco)  # el modelo no recibe identificadores de anuncios


def test_demand_parses_synonyms_and_keeps_other_intents(store):
    cfg = _cfg(store)
    sectors = sorted({r["sector"] for r in dataset.load_listings(store)})
    assert demand.parse("aptos en renta en naco", cfg, sectors) == ("apartamento", "alquiler", "Naco")
    assert demand.parse("comprar casa piantini", cfg, sectors) == ("casa", "venta", "Piantini")
    assert demand.parse("requisitos para alquilar un apartamento", cfg, sectors) is None
    dem, other = demand.load(store, cfg, sectors)
    assert dem[("apartamento", "alquiler", "Naco")]["volume"] > 1000
    assert other and all("query" in o for o in other)


def test_research_clusters_only_keep_real_queries(store):
    rep = app.run_research({}, store, make_llm())
    queries = [q for c in rep["other_intents"] for q in c["queries"]]
    assert "consulta inventada" not in queries  # el modelo no puede agregar consultas que no están en los datos
    assert rep["combinations"] > 50


# ------------------------------------------------------------------ plan
def test_plan_requires_own_data_and_demand_and_holds_out_control_group(store):
    plan = app.run_plan({}, store)
    pages = app._pages(store)
    pt = _cfg(store)["page_types"][app.PAGE_TYPE]
    assert plan["skipped_low_data"] > 0 and plan["control"] > 0
    for p in pages.values():
        assert p["data"]["active_listings"] >= pt["min_active_listings"]
        assert p["volume"] >= pt["min_monthly_volume"]
        assert p["indexable"] == (p["data"]["active_listings"] >= pt["noindex_below"])
    control = [p for p in pages.values() if p["status"] == "control"]
    assert all(app._in_control(p["page_id"], 20) for p in control)
    # idempotente: el segundo plan no crea de nuevo ni reasigna el grupo de control
    again = app.run_plan({}, store)
    assert again["control"] == 0 and {p["page_id"] for p in app._pages(store).values() if p["status"] == "control"} == {p["page_id"] for p in control}


# ------------------------------------------------------------------ generación
def test_check_flags_invented_numbers_other_sectors_claims_dashes_and_length(store):
    cfg = _cfg(store)
    pt = cfg["page_types"][app.PAGE_TYPE]
    data = dataset.combos(dataset.load_listings(store))[("apartamento", "alquiler", "Naco")]
    sectors = ["Naco", "Piantini"]
    good = blocks_for(dataset.facts(data))
    assert generate.check(good, data, cfg, pt, sectors, {}) == []
    bad = {"intro": good["intro"] + " Es el mejor sector, cerca de Piantini — con un 12 % de alza.", "market_summary": "palabra " * 130}
    issues = " | ".join(generate.check(bad, data, cfg, pt, sectors, {}))
    for expected in ("cifras que no están en los datos: 12", "otro sector: Piantini", "afirmación prohibida: el mejor sector", "raya larga", "130 palabras"):
        assert expected in issues
    dup = {"x": generate.trigrams(" ".join(good.values()))}
    assert "casi duplicado de x" in " ".join(generate.check(good, data, cfg, pt, sectors, dup))


def test_generate_retries_once_and_rejects_what_still_fails(store):
    llm = make_llm()
    out = _cycle(store, llm)
    pages = app._pages(store)
    assert llm.attempts[("apartamento", "venta", "Piantini")] == 2  # primer intento con otro sector y superlativo, corregido
    assert pages["venta--apartamento--piantini"]["status"] == "generada"
    assert pages["venta--apartamento--gazcue"]["status"] == "rechazada"  # cifra inventada en ambos intentos
    assert "12" in pages["venta--apartamento--gazcue"]["issues"][0]
    assert out["llm_calls"] <= 2 * (out["generated"] + len(out["rejected"]))
    b = app._get(store, f"seo/batches/{out['batch']}.json")
    assert b["status"] == "pendiente_revision" and len(b["sample"]) == max(5, round(out["generated"] / 10))
    assert set(b["sample"]) <= set(b["pages"])


# ------------------------------------------------------------------ aprobación por muestreo
def test_approval_is_not_an_agent_action_or_tool():
    funcs = {t.__name__ for t in app.TOOLS} | {f.__name__ for f in app.ACTIONS.values()}
    assert not funcs & {"run_approve_batch", "run_apply_proposals"}
    assert not any(n.startswith(("approve", "apply")) for n in set(app.ACTIONS) | {t.__name__ for t in app.TOOLS})
    with pytest.raises(PermissionError):
        app.run_approve_batch({"batch_id": "x", "approver": ""})


def test_owner_needs_identity_outside_local_mode(store, monkeypatch, capsys):
    _cycle(store)
    bid = sorted(store.list("seo/batches/"))[-1].split("/")[-1][:-5]
    monkeypatch.setenv("AGENT_CLOUD", "local")
    with pytest.raises(SystemExit):
        owner.main(["approve", "--batch", bid])  # en local hay que nombrar al aprobador
    assert owner.main(["batches"]) == 0 and bid in capsys.readouterr().out
    assert owner.main(["review", "--batch", bid]) == 0
    assert "listing_ids" not in capsys.readouterr().out


def test_sample_rejection_within_tolerance_rejects_only_those_pages(store):
    out = _cycle(store)
    b = app._get(store, f"seo/batches/{out['batch']}.json")
    first = b["sample"][0]
    b2 = _approve_latest(store, reject=[first])  # 1 de 5 = 20 %: dentro de la tolerancia
    assert b2["status"] == "aprobado" and b2["reviewed_by"] == "editora@portal.example"
    pages = app._pages(store)
    assert pages[first]["status"] == "rechazada"
    assert sum(1 for pid in b["pages"] if pages[pid]["status"] == "aprobada") == len(b["pages"]) - 1
    with pytest.raises(ValueError):  # un lote ya revisado no se vuelve a aprobar
        app.run_approve_batch({"batch_id": b["batch_id"], "approver": "otra"}, store)


def test_sample_rejection_above_tolerance_rejects_whole_batch(store):
    out = _cycle(store)
    b = app._get(store, f"seo/batches/{out['batch']}.json")
    with pytest.raises(ValueError):
        app.run_approve_batch({"batch_id": b["batch_id"], "approver": "e", "rejected": [p for p in b["pages"] if p not in b["sample"]][:1]}, store)
    b2 = _approve_latest(store, reject=b["sample"][:2])
    assert b2["status"] == "rechazado"
    assert all(app._pages(store)[pid]["status"] == "rechazada" for pid in b["pages"])


# ------------------------------------------------------------------ publicación
def test_publish_respects_daily_quota_and_builds_site(store):
    _cycle(store)
    _approve_latest(store)
    approved = sum(1 for p in app._pages(store).values() if p["status"] == "aprobada")
    first = app.run_publish({}, store)
    assert first["published"] == min(25, approved) and first["quota_left"] == 25 - first["published"]
    second = app.run_publish({}, store)
    assert second["published"] == 0 and second["pending_approved"] == approved - first["published"]
    out, prefix = app.site_store()
    sm = out.get(f"{prefix}sitemap.xml").decode()
    live = [p for p in app._pages(store).values() if p["status"] == "publicada"]
    for p in live:
        assert (f"{p['url']}</loc>" in sm) == p["indexable"]
        assert out.get(f"{prefix}{p['url'].strip('/')}/index.html")
    assert "/alquiler/apartamento/</loc>" in sm and "Sitemap:" in out.get(f"{prefix}robots.txt").decode()
    assert 'href="/alquiler/apartamento/"' in out.get(f"{prefix}index.html").decode()
    assert "noindex" in out.get(f"{prefix}404.html").decode()
    assert not any(p["status"] == "control" for p in live)


def test_page_html_escapes_data_and_has_structured_data(store):
    cfg = _cfg(store)
    pt = cfg["page_types"][app.PAGE_TYPE]
    data = dataset.combos(dataset.load_listings(store))[("apartamento", "alquiler", "Naco")]
    data = {**data, "sector": "Naco</script><script>alert(1)</script>"}
    page = {"data": data, "blocks": {"intro": "Texto <b>con</b> etiquetas.", "market_summary": "Ok."}}
    html_out = site.render_page(cfg, pt, page, [], [("A <i>", "/x/")], indexable=False)
    assert "<script>alert(1)" not in html_out and "<b>con</b>" not in html_out
    assert '<meta name="robots" content="noindex, follow">' in html_out
    lds = [json.loads(chunk.split("</script>")[0]) for chunk in html_out.split('<script type="application/ld+json">')[1:]]
    assert {x["@type"] for x in lds} == {"BreadcrumbList", "ItemList"}


def test_page_that_loses_data_is_retired_and_redirected(store):
    _cycle(store)
    _approve_latest(store)
    app.run_publish({}, store)
    pid = "alquiler--apartamento--naco"
    assert app._pages(store)[pid]["status"] == "publicada"
    rows = (store.root / "seo/data/listings.csv").read_text(encoding="utf-8").splitlines()
    kept = [rows[0]] + [r for r in rows[1:] if not (",Naco," in r and ",apartamento," in r and ",alquiler," in r)]
    (store.root / "seo/data/listings.csv").write_text("\n".join(kept) + "\n", encoding="utf-8")
    plan = app.run_plan({}, store)
    assert plan["retire"] >= 1
    res = app.run_publish({}, store)
    assert pid in res["retired"]
    out, prefix = app.site_store()
    assert json.loads(out.get(f"{prefix}redirects.json"))["/alquiler/apartamento/naco/"] == "/alquiler/apartamento/"
    stub = out.get(f"{prefix}alquiler/apartamento/naco/index.html").decode()
    assert 'http-equiv="refresh" content="0; url=https://www.portal-inmobiliario.example/alquiler/apartamento/"' in stub and "noindex" in stub
    assert "/alquiler/apartamento/naco/" not in out.get(f"{prefix}sitemap.xml").decode()


def test_new_data_keeps_published_version_until_new_one_is_approved(store):
    _cycle(store)
    _approve_latest(store)
    app.run_publish({}, store)
    pid = "alquiler--apartamento--naco"
    before = app._pages(store)[pid]
    path = store.root / "seo/data/listings.csv"
    rows = path.read_text(encoding="utf-8").splitlines()
    naco = [i for i, r in enumerate(rows) if ",Naco," in r and ",apartamento," in r and ",alquiler," in r and ",activa," in r]
    for i in naco[:3]:  # tres anuncios menos: cambian las cifras
        rows[i] = rows[i].replace(",activa,", ",cerrada,")
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    assert app.run_plan({}, store)["update"] >= 1
    p = app._pages(store)[pid]
    assert p["status"] == "publicada" and p["blocks"] == before["blocks"] and p["data"] == before["data"]
    assert p["next_data"]["active_listings"] == before["data"]["active_listings"] - 3
    app.run_generate({}, store, make_llm())
    assert app._pages(store)[pid]["draft_blocks"]
    _approve_latest(store)
    p = app._pages(store)[pid]
    assert p["data"]["active_listings"] == before["data"]["active_listings"] - 3 and "draft_blocks" not in p
    assert str(p["data"]["active_listings"]) in p["blocks"]["intro"]


# ------------------------------------------------------------------ monitoreo
def test_monitor_proposes_and_owner_applies(store):
    cfg_path = store.root / "seo/config/page_types.yaml"
    cfg_path.write_text(cfg_path.read_text(encoding="utf-8").replace("publish_per_day: 25", "publish_per_day: 100"), encoding="utf-8")
    _cycle(store)
    _approve_latest(store)
    app.run_publish({}, store)
    old = (datetime.now(UTC) - timedelta(days=120)).isoformat()
    for p in app._pages(store).values():
        if p["status"] == "publicada":
            p["published_at"] = old
            app._save_page(store, p)
    rep = app.run_monitor({}, store)
    acts = {x["page_id"]: x["action"] for x in rep["proposals"]}
    assert acts.get("venta--apartamento--piantini") == "mejorar_snippet"  # 4.100 impresiones con CTR de 1 % en el CSV de ejemplo
    assert acts.get("alquiler--apartamento--naco") == "reforzar"  # posición media 8,4
    assert "retirar" in acts.values()  # publicadas hace 120 días sin impresiones
    target = next(pid for pid, a in acts.items() if a == "retirar")
    assert owner.main(["apply", "--approver", "editora@portal.example", "--accept", f"{target}:retirar",
                       "--accept", "venta--apartamento--piantini:mejorar_snippet"]) == 0
    pages = app._pages(store)
    assert pages[target]["status"] == "retirar" and pages["venta--apartamento--piantini"]["needs_regeneration"]
    assert target in app.run_publish({}, store)["retired"]


# ------------------------------------------------------------------ lotes por nube
@pytest.mark.parametrize("cloud", ["aws", "gcp", "azure"])
def test_batch_export_import_roundtrip(store, cloud):
    app.run_plan({}, store)
    exp = app.run_batch_export({"cloud": cloud, "limit": 5}, store)
    lines = store.get(exp["input"]).decode().splitlines()
    assert len(lines) == exp["records"] == 5
    ids = [p["page_id"] for p in app._pages(store).values() if p["status"] == "planificada"][:5]
    pages = app._pages(store)
    results = {pid: blocks_for(dataset.facts(pages[pid]["data"])) for pid in ids}
    results[ids[0]] = {**results[ids[0]], "intro": results[ids[0]]["intro"] + " Rentabilidad garantizada."}
    store.put("seo/batch-io/out.jsonl", fake_batch_output(cloud, results).encode(), "application/jsonl")
    res = app.run_batch_import({"cloud": cloud, "output_key": "seo/batch-io/out.jsonl"}, store)
    assert res["rejected"] == [ids[0]] and res["imported"] == 4  # misma verificación que la generación en línea


def test_page_status_tool_validates_ids(store):
    assert "inválido" in app.page_status("../../secretos")
    assert "no encontrada" in app.page_status("venta--casa--nada")
