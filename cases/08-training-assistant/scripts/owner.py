"""Decisión del dueño del contenido con SU identidad de la nube: revisar el estado y publicar un curso.

  # sesión del dueño (IAM Identity Center, Workforce Identity Federation o Entra ID) y almacenamiento del caso:
  export AGENT_CLOUD=aws AGENT_BUCKET=<bucket>     # gcp: AGENT_BUCKET y GOOGLE_CLOUD_PROJECT
                                                    # azure: AZURE_STORAGE_ACCOUNT_URL y AGENT_CONTAINER
  python scripts/owner.py status --course reclamos-tarjetas
  python scripts/owner.py publish --course reclamos-tarjetas

El aprobador es la identidad de la nube (agentkit.whoami); --approver solo con AGENT_CLOUD=local.
Permisos: la política o el rol de dueño del contenido (owner_* en infra/terraform/<nube>/access.tf) lee y escribe en
training/courses/. El agente no puede publicar: run_publish no es herramienta ni acción del runtime.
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
    from training_agent import app

    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["status", "publish"])
    ap.add_argument("--course", required=True)
    ap.add_argument("--approver", help="solo con AGENT_CLOUD=local")
    a = ap.parse_args(argv)
    store = get_store()
    cid = app._id(a.course, "course_id")
    raw = json.loads(store.get(f"training/courses/{cid}/course.json"))
    if a.command == "status":
        try:
            approval = json.loads(store.get(f"training/courses/{cid}/aprobacion.json"))
        except Exception:
            approval = {}
        print(json.dumps({"status": raw.get("status"), "approved_by": raw.get("approved_by"), "summary": approval.get("summary"),
                          "risk_flags": approval.get("risk_flags", [])[:20], "manual": f"training/courses/{cid}/manual.docx"},
                         ensure_ascii=False, indent=2))
        return 0
    try:
        who = get_approver(a.approver)
    except Exception as e:
        raise SystemExit(f"no se pudo determinar la identidad del dueño del contenido: {e}") from e
    print(json.dumps(app.run_publish({"course_id": cid, "approver": who}, store), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
