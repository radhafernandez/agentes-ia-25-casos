"""Prueba de humo del gateway desplegado: envía un contrato de ejemplo y verifica el redline devuelto.

  TOKEN=$(az account get-access-token --scope api://<host>/<client-id>/access_as_user --query accessToken -o tsv)
  python scripts/smoke_gateway.py --url https://<gateway> --token "$TOKEN" [--contract sample_data/contracts/inbox/nda-medequipos.docx]

Para obtener el token con la CLI, autorice el cliente de Azure CLI (04b07795-8ddb-461a-bbee-02f9e1bf7b46) en la app
(README, fase 3, paso 3.2). El usuario debe tener un rol "Equipo.<equipo>". Guarda el redline en dist/smoke-redline.docx.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--token", required=True)
    ap.add_argument("--contract", default=str(ROOT / "sample_data/contracts/inbox/nda-medequipos.docx"))
    ap.add_argument("--counterparty", default="MedEquipos Prueba")
    ap.add_argument("--team", default="")
    args = ap.parse_args()
    base = args.url.rstrip("/")

    health = httpx.get(f"{base}/healthz", timeout=30)
    print("healthz:", health.status_code)
    unauth = httpx.post(f"{base}/api/review", json={}, timeout=30)
    print("sin token:", unauth.status_code, "(esperado 401)")
    if unauth.status_code != 401:
        return 1

    raw = Path(args.contract).read_bytes()
    body = {"filename": Path(args.contract).name, "docx_b64": base64.b64encode(raw).decode(), "counterparty": args.counterparty,
            "team": args.team or None}
    r = httpx.post(f"{base}/api/review", json=body, headers={"Authorization": f"Bearer {args.token}"}, timeout=320)
    print("revisión:", r.status_code)
    out = r.json()
    if r.status_code != 200:
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 1
    print(json.dumps({k: out.get(k) for k in ("contract_id", "status", "contract_type", "playbook_version", "escalate", "missing", "changes")},
                     ensure_ascii=False, indent=2))
    if not out.get("redline_b64"):
        return 0 if out.get("status") == "escalado" else 1
    red = base64.b64decode(out["redline_b64"])
    dest = ROOT / "dist" / "smoke-redline.docx"
    dest.parent.mkdir(exist_ok=True)
    dest.write_bytes(red)
    sys.path.insert(0, str(ROOT / "src"))
    from docx import Document

    from redline_agent import redline

    intact = redline.resolved_text(red, accept=False) == [p.text for p in Document(io.BytesIO(raw)).paragraphs]
    print("rechazar todo devuelve el original:", intact, "| cambios controlados:", redline.count_changes(red), "|", dest)
    return 0 if intact else 1


if __name__ == "__main__":
    raise SystemExit(main())
