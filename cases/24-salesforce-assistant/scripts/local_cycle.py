"""Ciclo completo en local, sin Salesforce ni modelo real (org de ejemplo y modelo grabado).

  make local-cycle        # o: AGENT_CLOUD=local python scripts/local_cycle.py

Jorge conecta su cuenta (OAuth simulado, refresh token cifrado en la bóveda local) -> brief de Cementos del Este (el
código descarta una cifra inventada y un caso que no existe) -> notas de llamada -> propuesta con evidencia literal ->
Jorge confirma solo algunos campos (se escriben con su usuario y quedan en auditoría) -> nota con instrucciones
inyectadas (el código no deja pasar los cambios críticos) -> pregunta en lenguaje natural (SOQL validado, solo sus
registros) -> higiene semanal con el usuario de integración de solo lectura -> informe de Marta y reporte mensual.
"""

from __future__ import annotations

import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
os.environ.setdefault("AGENT_CLOUD", "local")
os.environ.setdefault("TOKEN_VAULT", "local")


def show(title: str, obj) -> None:
    print(f"\n== {title}\n{json.dumps(obj, ensure_ascii=False, indent=1, default=str)[:1500]}")


def main() -> int:
    if os.environ.get("SF_LOGIN_URL") or os.environ["AGENT_CLOUD"] != "local":
        raise SystemExit("local_cycle usa la org de ejemplo: ejecútelo con AGENT_CLOUD=local y sin SF_LOGIN_URL")
    if not os.environ.get("TOKEN_VAULT_LOCAL_KEY"):
        from cryptography.fernet import Fernet

        os.environ["TOKEN_VAULT_LOCAL_KEY"] = Fernet.generate_key().decode()

    from agentkit.storage import get_store
    from sf_agent import app, serve
    from tests.conftest import ACC_CEMENTOS, JORGE, MARTA, OPP_CEMENTOS, OPP_CIBAO, make_llm, note

    store = get_store()
    if not store.list("sf/config/"):
        raise SystemExit("Copie sample_data/sf a .data/sf (make local-cycle lo hace)")
    llm = make_llm()
    jorge = {"oid": "oid-jorge-local", "user": "jorge@industrial.example"}

    start = serve.connect(jorge, store, {"local_sf_user_id": JORGE})
    query = dict(p.split("=", 1) for p in start["authorize_url"].split("?", 1)[1].split("&"))
    assert serve.callback({k: [v] for k, v in query.items()}, store)
    sf, me = serve.user_client(store, jorge)
    show("conexión", {"sf_user_id": me["sf_user_id"], "bóveda": store.list("sf/tokens/")})

    b = app.brief(ACC_CEMENTOS, sf, store, llm)
    show("brief (el primer intento traía una cifra y un caso sin respaldo; el código pidió corregir)",
         {"summary": b["brief"]["summary"], "intentos": llm.n["brief"], "sin_respaldo_descartado": b["dropped_issues"]})

    out = app.post_call(OPP_CEMENTOS, note("cementos-compresores.txt"), sf, me, store, llm)
    p = out["proposal"]
    show("propuesta", {"changes": [(c["field"], c["current"], c["new"], c["critical"]) for c in p["changes"]], "rejected": p["rejected"],
                       "tasks": [t["subject"] for t in p["tasks"]]})
    res = app.confirm(p["id"], ["Amount", "NextStep"], [0], sf, me, store)
    serve._persist_fake(store, sf)
    show("confirmación (escrito con el usuario de Jorge)", res)

    inj = app.post_call(OPP_CIBAO, note("cibao-secadoras.txt"), sf, me, store, llm)["proposal"]
    show("nota con instrucciones inyectadas", {"señales": inj["injection_signals"], "changes": [c["field"] for c in inj["changes"]],
                                               "rejected": inj["rejected"]})
    app.reject(inj["id"], "nota de origen dudoso", me, store)

    show("pregunta", app.ask("¿Cuánto suma mi pipeline abierto por etapa?", sf, me, store, llm))

    rep = app.run_hygiene({}, store, llm)
    show("higiene semanal (usuario de integración, solo lectura)", {k: rep[k] for k in ("open", "by_rule") if k in rep})
    show("informe de Marta", app.hygiene_for(MARTA, store))
    show("reporte del mes en curso (la tarea del día 1 reporta el mes cerrado)", app.run_report({"month": f"{datetime.now(UTC):%Y-%m}"}, store, llm))
    print("\nAuditoría:", len(store.list("sf/audit/")), "eventos en .data/sf/audit/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
