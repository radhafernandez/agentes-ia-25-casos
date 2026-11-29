"""Ejecuta una acción de un caso fuera del runtime conversacional (trabajos programados o manuales).

python -m agentkit.jobs <paquete> <acción> ['{"clave": "valor"}']
Ejemplo: python -m agentkit.jobs filings_agent batch_extract
"""

from __future__ import annotations

import importlib
import json
import sys


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    package, action = argv[0], argv[1]
    payload = json.loads(argv[2]) if len(argv) > 2 else {}
    app = importlib.import_module(f"{package}.app")
    if action not in app.ACTIONS:
        print(f"Acción desconocida: {action}. Disponibles: {sorted(app.ACTIONS)}")
        return 2
    print(json.dumps(app.ACTIONS[action](payload), ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
