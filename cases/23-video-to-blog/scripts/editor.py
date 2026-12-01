"""Decisiones del editor, con SU identidad de la nube.

  export AGENT_CLOUD=aws AGENT_BUCKET=<bucket>     # gcp: AGENT_BUCKET y GOOGLE_CLOUD_PROJECT
                                                    # azure: AZURE_STORAGE_ACCOUNT_URL y AGENT_CONTAINER
  python scripts/editor.py pending                                  # videos por revisar, por validar o listos
  python scripts/editor.py review --video ep48                      # artículo, citas con minuto, hallazgos y fotogramas
  python scripts/editor.py guest --video ep48 --speaker "Ana Lucía Pérez" [--reject q3] --evidence "correo del 2 de dic."
  python scripts/editor.py redo --video ep48 --note "Más énfasis en costos"
  python scripts/editor.py approve --video ep48 [--frame 00060.jpg ...] [--confirm-no-people]
  python scripts/editor.py publish --video ep48 [--status pending]  # WordPress: borrador o pendiente
  python scripts/editor.py withdraw --video ep48 [--speaker "Nombre"]

El aprobador es la identidad de la nube (agentkit.whoami); --approver solo con AGENT_CLOUD=local. Permisos: rol editor
en infra/terraform/<nube>/video.tf. publish lee WP_CREDENTIALS con la identidad del editor (WP_CREDENTIALS_SECRET_ID).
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
    from video_agent import app, media

    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=["pending", "review", "guest", "redo", "approve", "publish", "withdraw"])
    ap.add_argument("--video")
    ap.add_argument("--speaker")
    ap.add_argument("--reject", action="append", default=[], help="id de cita rechazada por el invitado (q1, q2...)")
    ap.add_argument("--evidence", default="", help="dónde consta la respuesta del invitado (correo, fecha)")
    ap.add_argument("--note", default="")
    ap.add_argument("--frame", action="append", default=[])
    ap.add_argument("--confirm-no-people", action="store_true", help="los fotogramas elegidos no muestran a participantes sin autorización de imagen")
    ap.add_argument("--status", default="draft", choices=["draft", "pending"])
    ap.add_argument("--approver", help="solo con AGENT_CLOUD=local")
    a = ap.parse_args(argv)
    store = get_store()
    if a.command == "pending":
        for k in sorted(store.list("video/state/")):
            st = app._get(store, k)
            if st and st["status"] in ("revisar", "validacion_invitados", "borrador", "aprobado"):
                print(f"{st['video_id']}: {st['status']}")
        return 0
    if a.command == "review":
        d = app._get(store, f"video/drafts/{a.video}.json")
        ar = d["article"]
        print(f"# {ar['title']}  (versión {d['version']}, {d['words']} palabras)\n{ar['meta_description']}\n")
        for i, s in enumerate(ar["sections"]):
            print(f"## {s['heading']}")
            for p in s["paragraphs"]:
                print(f"{p['text']}  [segmentos {p['sources']}]\n")
            for q in [q for q in ar["quotes"] if q["after_section"] == i]:
                print(f"> «{q['text']}» {q['speaker']}, minuto {media.ts(q['start_s'])} ({q['id']}, validación: {q['review']})\n")
        print("Hablantes:", json.dumps(d["speakers"], ensure_ascii=False))
        print("Hallazgos:", json.dumps(d["issues"], ensure_ascii=False, indent=1))
        print("Notas:", json.dumps(d["notes"], ensure_ascii=False, indent=1))
        print("Fotogramas:", ", ".join(f"{f['file']} ({f['alt']})" for f in d["frames"]))
        if not d["image_consent_all"]:
            print("ATENCIÓN: hay participantes sin autorización de imagen. Elija solo fotogramas en los que no aparezcan.")
        print("Derivados con hallazgos:", json.dumps(d["derivative_issues"], ensure_ascii=False))
        return 0
    try:
        who = get_approver(a.approver)
    except Exception as e:
        raise SystemExit(f"no se pudo determinar la identidad del editor: {e}") from e
    payload = {"approver": who, "video_id": a.video}
    if a.command == "guest":
        res = app.run_guest({**payload, "speaker": a.speaker, "rejected": a.reject, "evidence": a.evidence}, store)
    elif a.command == "redo":
        res = app.run_redo({**payload, "note": a.note}, store)
    elif a.command == "approve":
        res = app.run_approve({**payload, "frames": a.frame, "confirm_no_people": a.confirm_no_people}, store)
    elif a.command == "publish":
        res = app.run_publish({**payload, "status": a.status}, store)
    else:
        res = app.run_withdraw({**payload, "speaker": a.speaker}, store)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
