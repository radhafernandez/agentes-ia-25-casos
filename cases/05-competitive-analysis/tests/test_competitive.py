import io
import json

import pytest
from openpyxl import load_workbook

from agentkit.sec import StoreEdgarSource
from competitive_agent import app, pipeline
from competitive_agent.schemas import PricePoint, SignalType
from competitive_agent.watch import StoreFetcher, digest_of, load_watchlist, parse_feed

from .conftest import NOW, TS2, make_llm, two_scans


def test_baseline_then_changes(store):
    llm = make_llm()
    first, second = two_scans(store, llm)
    assert first["signals"] == 0 and len(first["baseline"]) == 4  # 3 páginas y el RSS
    assert second["price_changes"] == 5 and second["unchanged"] == 0
    assert second["alerts"] and "np-2026-11-06" in second["alerts"][0]["doc_id"]
    sig = pipeline.load_signals(store, NOW.replace(day=1))
    by_type = {}
    for s in sig:
        by_type.setdefault(s.type, []).append(s)
    assert len(by_type[SignalType.price_change]) == 5  # calculadas en código, no las del modelo
    assert all("pasó de" in s.summary or "nuevo" in s.summary for s in by_type[SignalType.price_change])
    nova = [s for s in sig if s.competitor == "NovaPay Inc."]
    assert nova and all(s.impact == "medio" for s in nova)  # competidor indirecto
    assert {s.type for s in sig if s.competitor == "Banco Horizonte"} >= {SignalType.new_product, SignalType.partnership, SignalType.leadership}


def test_unchanged_pages_do_not_call_model(store):
    llm = make_llm()
    app.run_scan({"ts": "20261101T120000Z"}, store, llm, StoreFetcher(store, "web/fixtures/index-v1.json"))
    calls = len(llm.calls)
    out = app.run_scan({"ts": "20261102T120000Z"}, store, llm, StoreFetcher(store, "web/fixtures/index-v1.json"))
    assert out["unchanged"] == 3 and len(llm.calls) == calls


def test_price_value_must_appear_in_quote(store):
    llm = make_llm()
    orig = llm._json_fn["PageExtraction"]

    def tampered(s, u):
        out = orig(s, u)
        for p in out["prices"]:
            if p["product"] == "Pro plan":
                p["value"] = 59
        return out

    llm.on_json("PageExtraction", tampered)
    _, second = two_scans(store, llm)
    assert any("Pro plan" in b.get("price", "") for b in second["invalid"])


def test_digest_drops_unsupported_claims(store):
    llm = make_llm()
    two_scans(store, llm)
    out = app.run_digest({"days": 7, "refresh_benchmark": False}, store, llm, now=NOW)
    assert out["unverified"] == 1 and out["highlights"] == 1
    rep = json.loads(store.get("digests/2026-11-10/digest.json"))
    assert "59" not in json.dumps(rep["highlights"])
    wb = load_workbook(io.BytesIO(store.get("digests/2026-11-10/digest.xlsx")))
    assert wb["Precios"].max_row == 6 and str(wb["Precios"]["G2"].value).startswith("=IF(")


def test_benchmark_from_xbrl(store):
    out = app.run_benchmark({}, store, StoreEdgarSource(store))
    assert out["NovaPay Inc."]["revenue"] == 1_840_000_000
    data = json.loads(store.get("benchmark/novapay.json"))
    assert data["values"]["revenue_yoy"] == pytest.approx(1840 / 1510 - 1, abs=1e-6)


def test_price_changes_logic():
    def pp(product, value):
        return PricePoint.model_validate({"product": product, "metric": "precio", "value": value, "unit": "USD/mes",
                                          "citation": {"doc_id": "d", "page": 1, "quote": f"USD {value}"}})

    ch = pipeline.price_changes("X", [pp("Pro", 79), pp("Old", 10)], [pp("Pro", 69), pp("New", 199)])
    assert {(c.product, c.old, c.new) for c in ch} == {("Pro", 79, 69), ("New", None, 199), ("Old", 10, None)}


def test_value_in_quote_accepts_single_digits():
    assert pipeline.value_in_quote(5, "Cuenta Go: 5% anual") and not pipeline.value_in_quote(6, "5% anual")


def test_feed_parser_rejects_entities():
    bomb = '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><rss><channel><item><title>&a;</title></item></channel></rss>'
    from defusedxml import EntitiesForbidden

    with pytest.raises(EntitiesForbidden):
        parse_feed(bomb)


def test_watchlist_validation_and_hash_noise():
    with pytest.raises(ValueError):
        load_watchlist(b"competitors:\n  - name: X\n    sources:\n      - {url: 'https://x.example', kind: secreto}\n")
    assert digest_of("Tasa  4%\n\n") == digest_of("Tasa 4%")
    assert TS2.endswith("Z")
