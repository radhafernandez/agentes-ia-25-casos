"""Genera dist/manifest.xml del complemento de Word a partir de addin/manifest.template.xml.

  python scripts/make_manifest.py --gateway-url https://redline.example.com --client-id 00000000-0000-0000-0000-000000000000
El Id del complemento es estable (UUID5 del client-id) para que las actualizaciones no creen un complemento nuevo.
"""

from __future__ import annotations

import argparse
import re
import uuid
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]


def render(gateway_url: str, client_id: str, provider: str = "Área Legal", support_url: str = "") -> str:
    url = gateway_url.rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise SystemExit("--gateway-url debe ser https://<host>")
    if not re.fullmatch(r"[0-9a-fA-F-]{36}", client_id):
        raise SystemExit("--client-id debe ser el Application (client) ID de Entra")
    values = {"GATEWAY_URL": url, "GATEWAY_HOST": parsed.netloc, "CLIENT_ID": client_id,
              "ADDIN_ID": str(uuid.uuid5(uuid.NAMESPACE_URL, f"redline-addin:{client_id}")),
              "PROVIDER": provider, "SUPPORT_URL": support_url or url + "/healthz"}
    text = (ROOT / "addin" / "manifest.template.xml").read_text(encoding="utf-8")
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", v)
    if "{{" in text:
        raise SystemExit("quedaron marcadores sin reemplazar")
    return text


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--gateway-url", required=True)
    ap.add_argument("--client-id", required=True)
    ap.add_argument("--provider", default="Área Legal")
    ap.add_argument("--support-url", default="")
    args = ap.parse_args()
    out = ROOT / "dist" / "manifest.xml"
    out.parent.mkdir(exist_ok=True)
    out.write_text(render(args.gateway_url, args.client_id, args.provider, args.support_url), encoding="utf-8")
    print(out)
