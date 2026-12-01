"""Decisiones del médico con SU identidad de la nube: revisar, firmar o rechazar notas SOAP.

  # sesión del médico (IAM Identity Center, Workforce Identity Federation o Entra ID) y servicios del caso:
  export AGENT_CLOUD=aws AGENT_BUCKET=<bucket> FHIR_SOURCE=aws FHIR_BASE_URL=<url>
      # gcp:   AGENT_BUCKET, GOOGLE_CLOUD_PROJECT, FHIR_SOURCE=gcp, FHIR_BASE_URL
      # azure: AZURE_STORAGE_ACCOUNT_URL, AGENT_CONTAINER, FHIR_SOURCE=azure, FHIR_BASE_URL
  python scripts/clinician.py whoami                       # identidad que debe estar en config/profesionales.json
  python scripts/clinician.py show --encounter e-001
  python scripts/clinician.py sign --encounter e-001 [--final-text-file nota.txt] [--ack-critical]
  python scripts/clinician.py reject --encounter e-001 --reason "..."

El profesional que firma sale de config/profesionales.json (identidad de la nube -> id de Practitioner en FHIR), que
mantiene el administrador clínico; el médico no puede elegir otro Practitioner. --approver solo con AGENT_CLOUD=local.
Solo firma quien atendió la consulta (practitioner_id de la nota). Permisos: rol clínico (clinician_* en
infra/terraform/<nube>/clinician.tf): lee soap/, escribe notas y bitácora, borra el audio de la consulta, lee el mapa y
crea DocumentReference, MedicationRequest y ServiceRequest en el almacén FHIR. La firma no es herramienta ni acción del agente.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src")]
MAP_KEY = "config/profesionales.json"


def practitioner_for(store, principal: str) -> str:
    """Practitioner de FHIR para la identidad de la nube (coincidencia exacta)."""
    try:
        mapping = json.loads(store.get(MAP_KEY))
    except Exception as e:
        raise PermissionError(f"sin mapa de profesionales ({MAP_KEY}): pídale al administrador clínico que lo cargue") from e
    if principal not in mapping:
        raise PermissionError(f"la identidad {principal} no está en {MAP_KEY}")
    return str(mapping[principal])


def main(argv: list[str] | None = None) -> int:
    from agentkit.storage import get_store
    from agentkit.whoami import approver as get_approver
    from soap_agent import app

    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["whoami", "show", "sign", "reject"])
    ap.add_argument("--encounter")
    ap.add_argument("--final-text-file")
    ap.add_argument("--ack-critical", action="store_true", help="confirma que revisó los hallazgos críticos")
    ap.add_argument("--reason", default="")
    ap.add_argument("--approver", help="solo con AGENT_CLOUD=local")
    a = ap.parse_args(argv)
    try:
        who = get_approver(a.approver)
    except Exception as e:
        raise SystemExit(f"no se pudo determinar la identidad del médico: {e}") from e
    if a.command == "whoami":
        print(who)
        return 0
    store = get_store()
    eid = app._id(a.encounter)
    if a.command == "show":
        rec = json.loads(store.get(f"soap/notes/{eid}/borrador.json"))
        print(json.dumps({"status": rec["status"], "practitioner_id": rec["practitioner_id"], "findings": rec["findings"],
                          "draft_text": rec["draft_text"]}, ensure_ascii=False, indent=2))
        return 0
    payload = {"encounter_id": eid, "physician_id": practitioner_for(store, who), "signed_by": who}
    if a.command == "reject":
        payload.update(decision="rechazar", reason=a.reason)
    else:
        if a.final_text_file:
            payload["final_text"] = Path(a.final_text_file).read_text(encoding="utf-8")
        payload["acknowledged_critical"] = a.ack_critical
    out = app.run_sign(payload, store)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
