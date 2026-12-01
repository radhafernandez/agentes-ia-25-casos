"""Validación que Kiro corre al terminar cada turno (hook Stop): solo sobre los casos que cambiaron.

  python tools/kiro_check.py            # casos con cambios sin commit (git status)
  python tools/kiro_check.py 07-staffing-assistant

Por caso: pytest, golden set simulado, tools/check_case.py y ruff. Si cambió la plataforma, sus pruebas. Siempre:
specs de Kiro al día (tools/kiro_specs.py --check). No usa credenciales de nube ni red.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def changed_cases() -> tuple[list[str], bool]:
    out = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout
    cases, platform = set(), False
    for line in out.splitlines():
        path = line[3:].split(" -> ")[-1]
        parts = path.split("/")
        if parts[0] == "cases" and len(parts) > 1 and (ROOT / "cases" / parts[1]).is_dir():
            cases.add(parts[1])
        elif parts[0] == "platform":
            platform = True
    return sorted(cases), platform


def run(cmd: list[str], cwd: Path) -> bool:
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    status = "ok" if r.returncode == 0 else "FALLA"
    print(f"[{status}] {cwd.relative_to(ROOT) if cwd != ROOT else '.'}: {' '.join(cmd)}")
    if r.returncode:
        print((r.stdout + r.stderr)[-3000:])
    return r.returncode == 0


def main(argv: list[str]) -> int:
    cases, platform = (argv, False) if argv else changed_cases()
    py = sys.executable
    ok = True
    if platform:
        ok &= run([py, "-m", "pytest", "-q", "platform/agentkit"], ROOT)
    for case in cases:
        d = ROOT / "cases" / case
        ok &= run([py, "-m", "pytest", "-q"], d)
        ok &= run([py, "evals/run_eval.py"], d)
        ok &= run([py, str(ROOT / "tools/check_case.py"), "."], d)
        ok &= run(["ruff", "check", "."], d)
    ok &= run([py, "tools/kiro_specs.py", "--check"], ROOT)
    if not cases and not platform:
        print("Sin cambios en casos ni en la plataforma.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
