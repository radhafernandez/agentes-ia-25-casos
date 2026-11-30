"""Decisiones del editor con SU identidad de la nube: aprobar el esquema, aprobar artículo o canales y publicar.

  # sesión del editor (IAM Identity Center, Workforce Identity Federation o Entra ID) y almacenamiento del caso:
  export AGENT_CLOUD=aws AGENT_BUCKET=<bucket>     # gcp: AGENT_BUCKET y GOOGLE_CLOUD_PROJECT
                                                    # azure: AZURE_STORAGE_ACCOUNT_URL, AGENT_CONTAINER y KEY_VAULT_URI
  python scripts/editor.py status --piece b-ransomware
  python scripts/editor.py approve-outline --piece b-ransomware
  python scripts/editor.py approve --piece b-ransomware [--legal "<abogado que aprobó afirmaciones reguladas>"]
  python scripts/editor.py approve --piece b-ransomware --scope canales
  python scripts/editor.py publish --piece b-ransomware [--status future --date 2026-12-05T09:00:00]

El aprobador es la identidad de la nube (agentkit.whoami); --approver solo con AGENT_CLOUD=local.
Permisos: el rol de editor (editor_* en infra/terraform/<nube>/writer.tf) escribe en writing/ y lee el secreto de WordPress.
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
    from writer_agent import app

    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["status", "approve-outline", "approve", "publish"])
    ap.add_argument("--piece", required=True)
    ap.add_argument("--scope", default="articulo", choices=["articulo", "canales"])
    ap.add_argument("--legal", default="")
    ap.add_argument("--status", default="draft", choices=["draft", "pending", "future"])
    ap.add_argument("--date")
    ap.add_argument("--no-disclosure", action="store_true", help="omite el aviso de uso de IA (solo si la política lo permite)")
    ap.add_argument("--approver", help="solo con AGENT_CLOUD=local")
    a = ap.parse_args(argv)
    store = get_store()
    if a.command == "status":
        st = app._state(store, a.piece)
        chk = app._get(store, f"writing/pieces/{a.piece}/checks.json", {})
        print(json.dumps({"status": st["status"], "title": st.get("title"), "findings": chk.get("findings", [])[:20]}, ensure_ascii=False, indent=2))
        return 0
    try:
        who = get_approver(a.approver)
    except Exception as e:
        raise SystemExit(f"no se pudo determinar la identidad del editor: {e}") from e
    if a.command == "approve-outline":
        out = app.run_approve_outline({"piece_id": a.piece, "approver": who}, store)
    elif a.command == "approve":
        out = app.run_approve({"piece_id": a.piece, "approver": who, "scope": a.scope, "legal_approver": a.legal}, store)
    else:
        out = app.run_publish({"piece_id": a.piece, "status": a.status, "date": a.date, "ai_disclosure": not a.no_disclosure, "user": who}, store)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
