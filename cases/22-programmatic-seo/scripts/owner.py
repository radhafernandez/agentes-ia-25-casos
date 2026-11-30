"""Decisiones del dueño editorial del directorio, con SU identidad de la nube.

  export AGENT_CLOUD=aws AGENT_BUCKET=<bucket>     # gcp: AGENT_BUCKET y GOOGLE_CLOUD_PROJECT
                                                    # azure: AZURE_STORAGE_ACCOUNT_URL y AGENT_CONTAINER
  python scripts/owner.py batches                                   # lotes pendientes y su muestra
  python scripts/owner.py review --batch 20261201T060000            # imprime la muestra para revisarla
  python scripts/owner.py approve --batch 20261201T060000 [--reject <page_id> ...]
  python scripts/owner.py proposals                                 # propuestas del último monitoreo
  python scripts/owner.py apply --accept <page_id>:retirar [--accept <page_id>:mejorar_snippet ...]

Si se rechaza más del 20 % de la muestra, el lote completo se rechaza. El aprobador es la identidad de la nube
(agentkit.whoami); --approver solo con AGENT_CLOUD=local. Permisos: rol owner_* en infra/terraform/<nube>/seo.tf.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src")]


def main(argv: list[str] | None = None) -> int:
    from agentkit.storage import get_store
    from agentkit.whoami import approver as get_approver
    from seo_agent import app

    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["batches", "review", "approve", "proposals", "apply"])
    ap.add_argument("--batch")
    ap.add_argument("--reject", action="append", default=[])
    ap.add_argument("--accept", action="append", default=[], help="page_id:acción")
    ap.add_argument("--approver", help="solo con AGENT_CLOUD=local")
    a = ap.parse_args(argv)
    store = get_store()
    if a.command == "batches":
        for k in sorted(store.list("seo/batches/")):
            b = app._get(store, k)
            if b and b["status"] == "pendiente_revision":
                print(f"{b['batch_id']}: {len(b['pages'])} páginas, muestra: {', '.join(b['sample'])}")
        return 0
    if a.command == "review":
        b = app._get(store, f"seo/batches/{a.batch}.json")
        for pid in b["sample"]:
            p = app._get(store, f"seo/pages/{pid}.json")
            print(json.dumps({"page_id": pid, "url": p["url"], "datos": {k: v for k, v in p["data"].items() if k != "listing_ids"},
                              "bloques": p["blocks"]}, ensure_ascii=False, indent=2))
        return 0
    if a.command == "proposals":
        reports = sorted(k for k in store.list("seo/reports/") if k.endswith("monitoreo.json"))
        print(json.dumps(app._get(store, reports[-1])["proposals"] if reports else [], ensure_ascii=False, indent=2))
        return 0
    try:
        who = get_approver(a.approver)
    except Exception as e:
        raise SystemExit(f"no se pudo determinar la identidad del dueño editorial: {e}") from e
    if a.command == "approve":
        out = app.run_approve_batch({"batch_id": a.batch, "approver": who, "rejected": a.reject}, store)
    else:
        accept = [{"page_id": x.split(":")[0], "action": x.split(":")[1]} for x in a.accept]
        out = app.run_apply_proposals({"approver": who, "accept": accept}, store)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
