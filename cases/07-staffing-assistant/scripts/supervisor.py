"""Decisión del supervisor de operaciones con SU identidad de la nube sobre el horario propuesto.

  # sesión del supervisor (IAM Identity Center, Workforce Identity Federation o Entra ID) y almacenamiento del caso:
  export AGENT_CLOUD=aws AGENT_BUCKET=<bucket>     # gcp: AGENT_BUCKET y GOOGLE_CLOUD_PROJECT
                                                    # azure: AZURE_STORAGE_ACCOUNT_URL y AGENT_CONTAINER
  python scripts/supervisor.py pending
  python scripts/supervisor.py show --week 2026-12-07
  python scripts/supervisor.py approve --week 2026-12-07 [--comment "..."]
  python scripts/supervisor.py reject --week 2026-12-07 --comment "falta cubrir Santiago el sábado"

Al aprobar se congela el horario (aprobado.json con su hash) y se generan las notificaciones contra el último horario
aprobado (notificaciones_aprobadas.json); el envío de la Fase 3 lee solo ese archivo. El aprobador es la identidad de la
nube (agentkit.whoami; --approver solo con AGENT_CLOUD=local). Permisos: política o rol de supervisor
(supervisor_* en infra/terraform/<nube>/supervisor.tf). El agente no puede aprobar.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src")]


def main(argv: list[str] | None = None) -> int:
    from agentkit.hitl import ApprovalRequest, Decision
    from agentkit.storage import get_store
    from agentkit.whoami import approver as get_approver
    from staffing_agent import app

    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["pending", "show", "approve", "reject"])
    ap.add_argument("--week", help="lunes AAAA-MM-DD")
    ap.add_argument("--comment", default=None)
    ap.add_argument("--approver", help="solo con AGENT_CLOUD=local")
    a = ap.parse_args(argv)
    store = get_store()
    if a.command == "pending":
        out = []
        for key in store.list("staffing/schedules/"):
            if key.endswith("/aprobacion.json"):
                req = ApprovalRequest.model_validate_json(store.get(key))
                if req.decision == Decision.pending:
                    out.append({"week_start": key.split("/")[2], "summary": req.summary, "flags": req.risk_flags[:10]})
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    if not a.week:
        raise SystemExit("indique --week AAAA-MM-DD (lunes)")
    ws = app._week(a.week)
    if a.command == "show":
        req = ApprovalRequest.model_validate_json(store.get(f"staffing/schedules/{ws}/aprobacion.json"))
        preview = json.loads(store.get(f"staffing/schedules/{ws}/notificaciones.json"))
        print(json.dumps({"summary": req.summary, "flags": req.risk_flags, "approval": app.approval_status(store, ws),
                          "workbook": f"staffing/schedules/{ws}/horario.xlsx", "notifications_preview": len(preview)},
                         ensure_ascii=False, indent=2))
        return 0
    if a.command == "reject" and not a.comment:
        raise SystemExit("el rechazo requiere --comment con el motivo")
    try:
        who = get_approver(a.approver)
    except Exception as e:
        raise SystemExit(f"no se pudo determinar la identidad del supervisor: {e}") from e
    out = app.decide_schedule(store, ws, a.command == "approve", who, a.comment)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
