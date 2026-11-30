"""Publica un modelo candidato como vigente. Lo ejecuta el dueño del modelo con SU identidad, no el agente.

  # con la sesión de la nube del dueño (IAM Identity Center, Workforce Identity Federation o Entra ID):
  export AGENT_CLOUD=aws AGENT_BUCKET=<bucket>            # gcp: AGENT_BUCKET y GOOGLE_CLOUD_PROJECT
                                                           # azure: AZURE_STORAGE_ACCOUNT_URL y AGENT_CONTAINER
  python scripts/promote_model.py --list
  python scripts/promote_model.py --version 20261201T030000 [--justification "..."]

Controles (en app.run_promote_model): compuerta aprobada, aprobador registrado y justificación si hay alertas de segmento.
El aprobador es la identidad de la nube que ejecuta el script; --approver solo se acepta en desarrollo local.
La escritura en leads/models/current.json la da el rol de dueño del modelo (model_owner_* en leads.tf).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src")]


def main() -> int:
    from agentkit.storage import get_store
    from lead_agent import app

    ap = argparse.ArgumentParser()
    ap.add_argument("--version")
    ap.add_argument("--justification", default="")
    ap.add_argument("--approver", help="solo con AGENT_CLOUD=local")
    ap.add_argument("--list", action="store_true", help="lista los candidatos y su compuerta")
    args = ap.parse_args()
    store = get_store()
    if args.list:
        for k in sorted(store.list("leads/models/candidates/")):
            if k.endswith("/model.json"):
                m = json.loads(store.get(k))
                v = m["validation"]
                print(f"{m['version']}  AUC {v['auc']}  lift {v['lift_top_decile']}  ECE {v['ece']}  "
                      f"compuerta {'ok' if m['gate']['passed'] else 'rechazada'}  segmentos: {'; '.join(m['gate']['segment_flags']) or 'sin alertas'}")
        return 0
    if not args.version:
        ap.error("indique --version o --list")
    from agentkit.whoami import approver as get_approver

    try:
        approver = get_approver(args.approver)
    except Exception as e:
        raise SystemExit(f"no se pudo determinar el aprobador: {e}") from e
    print(json.dumps(app.run_promote_model({"version": args.version, "approver": approver, "justification": args.justification,
                                            "user": approver}, store), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
