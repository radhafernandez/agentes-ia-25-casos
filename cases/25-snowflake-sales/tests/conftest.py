"""Cuenta de Snowflake simulada (sample_data/snow) y un modelo grabado para el resumen semanal que, en el primer intento,
inventa un total que no está en las filas y nombra un cliente que no está en la lista."""

import json
import re
import shutil
from datetime import date
from pathlib import Path

import pytest

from agentkit.providers import FakeProvider
from agentkit.storage import LocalStore

SAMPLE = Path(__file__).resolve().parents[1] / "sample_data"
AS_OF = date(2026, 11, 30)
AGENT = "VENTAS_IA.APP.ASISTENTE_VENTAS"
JOSE, ANA, PEDRO, GERENTE = "jose.perez@bebidas.example", "ana.reyes@bebidas.example", "pedro.santos@bebidas.example", "gerente.ventas@bebidas.example"


def _rows(user: str) -> list[dict]:
    return json.loads(re.search(r"<untrusted[^>]*>\s*(.*?)\s*</untrusted", user, re.S).group(1))


def make_llm():
    llm = FakeProvider()
    n = {"weekly": 0}

    def weekly(system, user):
        n["weekly"] += 1
        rows = _rows(user)
        top = rows[0]
        if n["weekly"] == 1:
            return {"resumen": f"{top['cliente']} cayó {top['variacion_pct']} %; la zona perdió 1,234 cajas en total.",
                    "prioridades": [{"cliente": "Cliente Inventado", "accion": "Visitar."}]}
        return {"resumen": f"{top['cliente']} pasó de {top['anterior']} a {top['actual']} cajas ({top['variacion_pct']} %).",
                "prioridades": [{"cliente": r["cliente"], "accion": "Visitar esta semana y revisar inventario y precio."} for r in rows[:3]]}

    llm.on_json("WeeklyNote", weekly)
    llm.n = n
    return llm


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("AGENT_CLOUD", "local")
    for v in ("SNOWFLAKE_ACCOUNT_URL", "SNOWFLAKE_ACCOUNT"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setenv("SNOW_AS_OF", AS_OF.isoformat())
    root = tmp_path / ".data"
    shutil.copytree(SAMPLE / "snow" / "config", root / "snow" / "config")
    return LocalStore(root)


@pytest.fixture
def llm():
    return make_llm()


def ident(login: str) -> dict:
    return {"oid": "oid-" + login.split("@")[0], "user": login, "token": "token-de-prueba"}
