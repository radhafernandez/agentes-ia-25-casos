"""Datos de ejemplo + modelo grabado (replay) que redacta desde los datos del prompt, con errores realistas."""

import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"
PLURAL = {"apartamento": "apartamentos", "casa": "casas", "local": "locales comerciales", "oficina": "oficinas"}

INTRO = [
    "En esta página encontrará {n} {pl} en {op} en {sector}, con precios que van de USD {p10:,} a USD {p90:,}.",
    "Reunimos {n} {pl} disponibles para {op} en {sector}; la mayoría cuesta entre USD {p10:,} y USD {p90:,}.",
    "¿Busca {pl} en {op} en {sector}? Hoy hay {n} opciones activas, desde USD {p10:,} hasta USD {p90:,} en el rango habitual.",
    "{sector} cuenta ahora con {n} {pl} en {op}. El rango típico de precios está entre USD {p10:,} y USD {p90:,}.",
]
MARKET = [
    "El precio mediano es de USD {med:,} y el metro cuadrado ronda USD {pm2}. Las unidades típicas tienen {m2} m2. {amen}",
    "La mitad de las propiedades cuesta menos de USD {med:,}. Por metro cuadrado, la mediana es USD {pm2}, con superficies cercanas a {m2} m2. {amen}",
    "Con un tamaño mediano de {m2} m2, el valor por metro cuadrado se sitúa en USD {pm2} y el precio central en USD {med:,}. {amen}",
]
AMEN = ["Entre los servicios, {a} aparece en el {s} % de los anuncios.", "Destaca {a}, presente en el {s} % de las propiedades.",
        "El servicio más común es {a} ({s} %).", "{a} figura en el {s} % de las publicaciones."]


def _facts(user: str) -> dict:
    return json.loads(re.search(r"source=\"inventario\">\s*(\{.*?\})\s*</untrusted", user, re.S).group(1))


def _pick(options, key, salt):
    return options[int(hashlib.sha256((key + salt).encode()).hexdigest(), 16) % len(options)]


def blocks_for(f: dict, attempt: int = 1) -> dict:
    """Un modelo real reformula al reintentar; aquí el intento cambia la variante elegida."""
    key = f"{f['operation']}{f['type']}{f['sector']}{attempt if attempt > 1 else ''}"
    a = f["top_amenities"][0]
    amen = _pick(AMEN, key, "a").format(a=a["name"], s=a["share_pct"])
    v = dict(n=f["active_listings"], pl=PLURAL[f["type"]], op=f["operation"], sector=f["sector"], p10=f["price_p10_usd"],
             p90=f["price_p90_usd"], med=f["price_median_usd"], pm2=f["price_per_m2_median_usd"], m2=f["m2_median"], amen=amen)
    return {"intro": _pick(INTRO, key, "i").format(**v), "market_summary": _pick(MARKET, key, "m").format(**v)}


def make_llm(bad_sector: str = "Piantini", hopeless_sector: str = "Gazcue"):
    llm = FakeProvider()
    attempts: dict = {}

    def blocks(system, user):
        f = _facts(user)
        k = (f["type"], f["operation"], f["sector"])
        attempts[k] = attempts.get(k, 0) + 1
        out = blocks_for(f, attempts[k])
        if f["sector"] == bad_sector and f["type"] == "apartamento" and attempts[k] == 1:
            out["intro"] += " Es el mejor sector de la ciudad, mejor que Naco, con precios desde USD 300,000."
        if f["sector"] == hopeless_sector and f["type"] == "apartamento":
            out["market_summary"] += " Los precios subieron 12 % este año."  # cifra inventada en ambos intentos
        return out

    llm.on_json("PageBlocks", blocks)
    llm.on_json("IntentClusters", lambda s, u: {"clusters": [
        {"name": "Costo de vida por sector", "queries": ["cuanto cuesta vivir en piantini", "precio del metro cuadrado en bella vista", "consulta inventada"],
         "page_type_idea": "guía de precios por sector", "data_needed": "precio por m2 histórico por sector (inventario propio)"},
        {"name": "Información general", "queries": ["requisitos para alquilar un apartamento en republica dominicana", "inmobiliarias en santo domingo"],
         "page_type_idea": "artículo editorial", "data_needed": "sin datos propios: no apto para páginas programáticas"}]})
    llm.attempts = attempts
    return llm


def fake_batch_output(cloud: str, results: dict[str, dict]) -> str:
    """Salida de un lote con la forma real de cada nube (Bedrock, Gemini batch, Foundry Batch)."""
    lines = []
    for pid, blocks in results.items():
        text = json.dumps(blocks, ensure_ascii=False)
        if cloud == "aws":
            rec = {"recordId": pid, "modelOutput": {"content": [{"type": "text", "text": text}]}}
        elif cloud == "gcp":
            rec = {"request": {"contents": [{"role": "user", "parts": [{"text": f"PAGE_ID: {pid}\nDATOS..."}]}]},
                   "response": {"candidates": [{"content": {"parts": [{"text": text}]}}]}}
        else:
            rec = {"custom_id": pid, "response": {"status_code": 200, "body": {"choices": [{"message": {"content": text}}]}}}
        lines.append(json.dumps(rec, ensure_ascii=False))
    lines.append(json.dumps({"recordId": "x", "error": "throttled"}))  # línea con error: se omite
    return "\n".join(lines) + "\n"


@pytest.fixture
def store(tmp_path, monkeypatch):
    for v in ("SITE_BUCKET", "GSC_SITE_URL", "GSC_CREDENTIALS"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("AGENT_CLOUD", "local")
    root = tmp_path / ".data"  # raíz de get_store() en modo local, la misma que usan scripts/owner.py y el sitio
    shutil.copytree(SAMPLE, root, dirs_exist_ok=True)
    monkeypatch.chdir(tmp_path)
    return LocalStore(root)
