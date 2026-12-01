"""Ciclo completo en local, sin nube ni modelo real (transcripción y modelo grabados).

  make local-cycle        # o: AGENT_CLOUD=local python scripts/local_cycle.py

Video sintético -> audio -> transcripción grabada con diarización -> hablantes con evidencia -> capítulos -> artículo
con citas verificadas (el primer intento trae errores que el código detecta) -> fotogramas -> derivados -> validación
de la invitada -> aprobación del editor (identidad local explícita). El paquete queda en .data/video/out/ep48/.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT), str(ROOT / "scripts")]
os.environ.setdefault("AGENT_CLOUD", "local")


def main() -> int:
    import editor

    from agentkit.storage import get_store
    from tests.conftest import make_llm
    from video_agent import app, media

    store = get_store()
    if not store.list("video/config/"):
        raise SystemExit("Copie sample_data/video a .data/video (make local-cycle lo hace)")
    video = Path(".data/video/inbox/ep48.mp4")
    if not video.exists():
        media.synthetic_video(video, 436)
    print("proceso:", json.dumps(app.run_process({"user": "local"}, store, make_llm()), ensure_ascii=False))
    print("estado:", json.dumps(app.run_status({"video_id": "ep48"}, store), ensure_ascii=False, default=str))
    who = ["--approver", "editora-local@conversaciones.example"]
    editor.main(["guest", "--video", "ep48", "--speaker", "Ana Lucía Pérez", "--evidence", "respuesta por correo", *who])
    d = app._get(store, "video/drafts/ep48.json")
    editor.main(["approve", "--video", "ep48", "--frame", d["frames"][0]["file"], "--confirm-no-people", *who])
    print("paquete:", ", ".join(sorted(store.list("video/out/ep48/"))))
    print("reporte:", json.dumps(app.run_report({}, store), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
