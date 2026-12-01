"""Decisión del líder del SOC con SU identidad de la nube sobre las acciones de contención propuestas.

  # sesión del líder (IAM Identity Center, Workforce Identity Federation o Entra ID) y almacenamiento del caso:
  export AGENT_CLOUD=aws AGENT_BUCKET=<bucket>     # gcp: AGENT_BUCKET y GOOGLE_CLOUD_PROJECT
                                                    # azure: AZURE_STORAGE_ACCOUNT_URL y AGENT_CONTAINER
  python scripts/soc_lead.py pending
  python scripts/soc_lead.py show --incident INC-0123456789
  python scripts/soc_lead.py approve --incident INC-0123456789 [--comment "aislar solo el equipo"]
  python scripts/soc_lead.py reject --incident INC-0123456789 --comment "falso positivo"

El agente nunca ejecuta contención y no puede aprobar: esta decisión queda en security/incidents/<id>/aprobacion.json
con la identidad real del líder (agentkit.whoami; --approver solo con AGENT_CLOUD=local). El playbook de SOAR (Fase 3)
ejecuta solo solicitudes con decision = approved.
Permisos: política o rol de líder del SOC (soc_lead_* en infra/terraform/<nube>/soc_lead.tf).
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
    from infosec_agent import app

    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["pending", "show", "approve", "reject"])
    ap.add_argument("--incident")
    ap.add_argument("--comment", default=None)
    ap.add_argument("--approver", help="solo con AGENT_CLOUD=local")
    a = ap.parse_args(argv)
    store = get_store()
    if a.command == "pending":
        out = []
        for key in store.list("security/incidents/"):
            if key.endswith("/aprobacion.json"):
                req = ApprovalRequest.model_validate_json(store.get(key))
                if req.decision == Decision.pending:
                    out.append({"incident": key.split("/")[2], "summary": req.summary, "actions": req.risk_flags})
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    if not a.incident or not app._INC.match(a.incident):
        raise SystemExit("indique --incident INC-xxxxxxxxxx")
    key = f"security/incidents/{a.incident}/aprobacion.json"
    req = ApprovalRequest.model_validate_json(store.get(key))
    if a.command == "show":
        print(json.dumps({"request": json.loads(req.model_dump_json()), "analysis": json.loads(store.get(f"security/incidents/{a.incident}/analisis.json"))},
                         ensure_ascii=False, indent=2))
        return 0
    if a.command == "reject" and not a.comment:
        raise SystemExit("el rechazo requiere --comment con el motivo")
    try:
        who = get_approver(a.approver)
    except Exception as e:
        raise SystemExit(f"no se pudo determinar la identidad del líder del SOC: {e}") from e
    req = req.decide(Decision.approved if a.command == "approve" else Decision.rejected, by=who, comment=a.comment)
    store.put(key, req.model_dump_json(indent=2).encode(), "application/json")
    print(json.dumps({"incident": a.incident, "decision": req.decision.value, "decided_by": who}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
