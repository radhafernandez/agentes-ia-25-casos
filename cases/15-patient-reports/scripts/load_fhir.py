"""Carga los bundles sintéticos en el almacén FHIR de la nube (AWS HealthLake, Cloud Healthcare API o Azure Health Data Services).

  FHIR_SOURCE=aws   FHIR_BASE_URL=$(terraform -chdir=infra/terraform/aws output -raw fhir_base_url)   python scripts/load_fhir.py
  FHIR_SOURCE=gcp   FHIR_BASE_URL=$(terraform -chdir=infra/terraform/gcp output -raw fhir_base_url)   python scripts/load_fhir.py
  FHIR_SOURCE=azure FHIR_BASE_URL=$(terraform -chdir=infra/terraform/azure output -raw fhir_base_url) python scripts/load_fhir.py
Usa las credenciales locales (perfil de AWS, gcloud auth application-default login, az login) con permiso de escritura FHIR.
--batch envía los bundles como batch en lugar de transaction (si el servicio no admite transacciones con PUT).
Solo datos sintéticos: nunca cargue datos reales de pacientes en entornos de desarrollo.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agentkit.storage import LocalStore  # noqa: E402
from report_agent.fhir import get_client  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--batch", action="store_true")
    args = ap.parse_args()
    client = get_client(LocalStore(ROOT / "sample_data"))
    files = sorted((ROOT / "sample_data" / "reports" / "fhir" / "bundles").glob("*.json"), key=lambda p: (not p.name.startswith("pract"), p.name))
    for f in files:
        b = json.loads(f.read_text(encoding="utf-8"))
        if args.batch:
            b["type"] = "batch"
        resp = client.transaction(b)
        bad = [e["response"] for e in resp.get("entry", []) if not str(e.get("response", {}).get("status", "200")).startswith("2")]
        print(f"{f.name}: {len(b['entry'])} recursos{'; errores: ' + json.dumps(bad)[:300] if bad else ''}")


if __name__ == "__main__":
    main()
