"""Ciclo completo en local, sin nube ni modelo real (modelo grabado de tests/conftest.py).

  make local-cycle        # o: AGENT_CLOUD=local python scripts/local_cycle.py

Plan -> generación con controles -> lote con muestra -> aprobación del dueño (identidad local explícita) ->
publicación dentro del cupo -> monitoreo con el CSV de ejemplo. El sitio queda en .data/seo/site/.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]
os.environ.setdefault("AGENT_CLOUD", "local")


def main() -> int:
    import owner  # scripts/ está en sys.path al ejecutar este archivo

    from agentkit.storage import get_store
    from seo_agent import app
    from tests.conftest import make_llm

    store = get_store()
    if not store.list("seo/config/"):
        raise SystemExit("Copie sample_data/seo a .data/seo (make local-cycle lo hace)")
    print("plan:", json.dumps(app.run_plan({"user": "local"}, store), ensure_ascii=False))
    gen = app.run_generate({"user": "local"}, store, make_llm())
    print("generación:", json.dumps(gen, ensure_ascii=False))
    owner.main(["review", "--batch", gen["batch"]])
    owner.main(["approve", "--batch", gen["batch"], "--approver", "duenio-local@portal.example"])
    print("publicación:", json.dumps(app.run_publish({"user": "local"}, store), ensure_ascii=False))
    rep = app.run_monitor({}, store)
    print("monitoreo:", json.dumps({k: rep[k] for k in ("live", "with_impressions_pct", "control_group")}, ensure_ascii=False),
          f"propuestas: {len(rep['proposals'])}")
    print("sitio:", Path(".data/seo/site").resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
