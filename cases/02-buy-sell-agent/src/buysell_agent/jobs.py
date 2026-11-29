"""Punto de entrada para trabajos programados (Azure Container Apps Job o ejecución manual).

python -m buysell_agent.jobs scan
"""

import json
import sys

from .app import scan_coverage

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "scan":
        print(json.dumps(scan_coverage(), ensure_ascii=False))
    else:
        print("Uso: python -m buysell_agent.jobs scan")
        sys.exit(2)
