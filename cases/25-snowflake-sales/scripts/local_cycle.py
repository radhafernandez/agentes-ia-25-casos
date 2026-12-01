"""Ciclo completo en local, sin Snowflake ni modelo real (cuenta simulada y modelo grabado).

  make local-cycle        # o: AGENT_CLOUD=local python scripts/local_cycle.py

José (vendedor, Santo Domingo Norte), Ana (supervisora de Metro) y el gerente nacional hacen la misma pregunta y cada
uno ve sus territorios -> el margen sale nulo para el vendedor (enmascaramiento) -> una respuesta trae una cifra que no
está en los resultados y queda marcada -> José la reporta a BI y comparte una respuesta verificada en Teams (simulado)
-> el resumen semanal de cada supervisor (el modelo inventa un total en el primer intento y el código lo corrige) ->
reporte de uso con las preguntas incorrectas para BI -> candidatas a consulta verificada.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
os.environ.setdefault("AGENT_CLOUD", "local")
AS_OF = date(2026, 11, 30)


def show(title: str, obj) -> None:
    print(f"\n== {title}\n{json.dumps(obj, ensure_ascii=False, indent=1, default=str)[:1400]}")


def main() -> int:
    if os.environ.get("SNOWFLAKE_ACCOUNT_URL") or os.environ.get("SNOWFLAKE_ACCOUNT") or os.environ["AGENT_CLOUD"] != "local":
        raise SystemExit("local_cycle usa la cuenta simulada: ejecútelo con AGENT_CLOUD=local y sin SNOWFLAKE_ACCOUNT_URL")
    from agentkit.storage import get_store
    from snow_agent import app
    from snow_agent.snowflake import FakeSnowflake
    from tests.conftest import ANA, GERENTE, JOSE, make_llm

    store = get_store()
    if not store.list("snow/config/"):
        raise SystemExit("Copie sample_data/snow/config a .data/snow/config (make local-cycle lo hace)")

    def who(login):
        return FakeSnowflake(ROOT / "sample_data", login, AS_OF), {"oid": "oid-" + login.split("@")[0], "user": login}

    q = "¿Cómo va el cumplimiento de cuota de este mes por territorio?"
    for login in (JOSE, ANA, GERENTE):
        c, i = who(login)
        out = app.ask(q, c, i, store)
        show(f"{login.split('@')[0]}: {q}", {"verificada": out["verified"], "filas": out["tables"][0]["rows"]})
    c, i = who(JOSE)
    show("margen para un vendedor (enmascarado)", app.ask("Margen por zona del mes pasado", c, i, store)["answer"])
    bad = app.ask("¿Cuál fue la venta neta total el mes pasado?", c, i, store)
    show("respuesta con una cifra sin respaldo", {k: bad[k] for k in ("answer", "verified", "unverified_numbers")})
    app.feedback(bad["request_id"], False, "La comparación con el mes anterior no está en los datos", "", i, store)
    good = app.ask("¿Qué clientes bajaron más su volumen en las últimas cuatro semanas?", c, i, store)
    p = app.propose_share(good["request_id"], "ventas-metro", i, store)["proposal"]
    show("compartida en Teams tras confirmar", app.confirm_share(p["id"], i, store, post=lambda ch, payload: None))
    show("política (Cortex Search)", app.ask("¿Cuánto descuento adicional puedo dar sin aprobación?", c, i, store)["answer"])

    llm = make_llm()
    show("resumen semanal (usuario de servicio)", app.run_weekly({"as_of": AS_OF.isoformat()}, store, llm))
    show("resumen de Ana", {k: app.weekly_for(ANA, store)[k] for k in ("clientes", "nota", "nota_verificada")})
    show("uso del mes en curso (la tarea del día 1 reporta el mes cerrado)", app.run_usage({"month": f"{datetime.now(UTC):%Y-%m}"}, store))
    subprocess.run([sys.executable, str(ROOT / "scripts/feedback_to_verified.py"), "--data-root", str(Path(".data").resolve())], check=True)
    print("\nAuditoría:", len(store.list("snow/audit/")), "eventos en .data/snow/audit/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
