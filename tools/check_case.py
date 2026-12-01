"""Controles de consistencia de un caso (corre en CI después de las pruebas).

python tools/check_case.py cases/<caso>

Encuentra defectos que las pruebas unitarias no ven porque están entre archivos:
  1. Contrato del runtime: atributos obligatorios del módulo app.
  2. Decisiones con impacto: nada de APPROVAL_REQUIRED en TOOLS, ADK_TOOLS ni ACTIONS.
  3. Tareas programadas: cada acción que invocan AWS (payload) y Azure (agentkit.jobs) existe en ACTIONS, y cada
     herramienta que el mensaje de Cloud Scheduler pide ("Ejecuta <herramienta>") está en ADK_TOOLS.
  4. Imágenes (instalan agentkit sin extras): si el código valida tokens (agentkit.auth), requirements-<nube>.txt instala
     pyjwt; si lee secretos con agentkit.secrets, Azure instala azure-keyvault-secrets y Google Cloud,
     google-cloud-secret-manager cuando su infraestructura define un *_SECRET_ID.
  5. README: los comandos make citados existen en el Makefile y los scripts citados existen.
"""

from __future__ import annotations

import importlib
import os
import re
import sys
from pathlib import Path

REQUIRED = ["AGENT_NAME", "DESCRIPTION", "INSTRUCTIONS", "TOOLS", "ADK_TOOLS", "ACTIONS", "APPROVAL_REQUIRED", "prepare_session"]


def _name(f) -> str:
    return getattr(f, "__name__", None) or getattr(f, "name", None) or str(f)


def check(case: Path) -> list[str]:
    errors: list[str] = []
    src = case / "src"
    pkgs = [p for p in src.iterdir() if p.is_dir() and (p / "app.py").exists()] if src.exists() else []
    readme = (case / "README.md").read_text(encoding="utf-8")
    makefile = (case / "Makefile").read_text(encoding="utf-8") if (case / "Makefile").exists() else ""
    targets = set(re.findall(r"^([A-Za-z0-9_.-]+):", makefile, re.M))
    for t in sorted(set(re.findall(r"\bmake ([a-z][a-z0-9_-]+)", readme)) - targets):
        errors.append(f"README cita 'make {t}' y el Makefile no lo tiene")
    for s in sorted(set(re.findall(r"\b(scripts/[A-Za-z0-9_./-]+\.(?:py|sh|sql))", readme))):
        if not (case / s).exists():
            errors.append(f"README cita {s} y no existe")

    infra = case / "infra"
    iac = {p: p.read_text(encoding="utf-8") for p in infra.rglob("*") if p.is_file() and p.suffix in (".tf", ".bicep", ".py")} if infra.exists() else {}
    code = "\n".join(p.read_text(encoding="utf-8") for p in src.rglob("*.py")) if src.exists() else ""
    if re.search(r"auth\.verify_(oidc|hs256)|from agentkit\.auth import|import jwt\b", code):
        for cloud in ("aws", "gcp", "azure"):
            req = case / f"requirements-{cloud}.txt"
            if req.exists() and not re.search(r"^pyjwt", req.read_text(encoding="utf-8"), re.I | re.M):
                errors.append(f"{req.name}: el código valida tokens y la imagen no instala pyjwt[crypto]")

    if re.search(r"agentkit\.secrets|get_secret\(", code):
        gcp_iac = "\n".join(t for p, t in iac.items() if "/gcp/" in str(p))
        for cloud, pkg, needed in (("azure", "azure-keyvault-secrets", True), ("gcp", "google-cloud-secret-manager", "_SECRET_ID" in gcp_iac)):
            req = case / f"requirements-{cloud}.txt"
            if needed and req.exists() and pkg not in req.read_text(encoding="utf-8"):
                errors.append(f"{req.name}: el código lee secretos con agentkit.secrets y la imagen no instala {pkg}")

    if not pkgs:
        return errors
    os.environ.setdefault("AGENT_CLOUD", "local")
    sys.path[:0] = [str(src)]
    cwd = os.getcwd()
    os.chdir(case)
    try:
        app = importlib.import_module(f"{pkgs[0].name}.app")
    finally:
        os.chdir(cwd)
    errors += [f"app.{a} no existe" for a in REQUIRED if not hasattr(app, a)]
    tools = {_name(t) for t in getattr(app, "TOOLS", [])}
    adk = {_name(t) for t in getattr(app, "ADK_TOOLS", [])}
    actions = getattr(app, "ACTIONS", {})
    exposed = tools | adk | set(actions) | {_name(f) for f in actions.values()}
    for name in sorted(set(getattr(app, "APPROVAL_REQUIRED", set())) & exposed):
        errors.append(f"{name} requiere aprobación humana y está expuesta como herramienta o acción")

    for path, text in iac.items():
        rel = path.relative_to(case)
        for a in re.findall(r'(?:action\s*=\s*"|"action"\s*:\s*"|\\"action\\"\s*:\s*\\")([a-z_]+)', text):
            if a not in actions and a != "chat":
                errors.append(f"{rel}: la tarea programada invoca la acción {a} y ACTIONS no la tiene")
        for a in re.findall(r"""agentkit\.jobs['"],\s*['"][a-z_]+['"],\s*['"]([a-z_]+)['"]""", text):
            if a not in actions:
                errors.append(f"{rel}: el trabajo ejecuta la acción {a} y ACTIONS no la tiene")
        if "/gcp/" in str(path):
            for msg in re.findall(r'message\s*=\s*"Ejecuta ([^"]+)"', text):
                word = re.match(r"(?:la acción )?([a-z_]+)", msg)
                if word and word.group(1) not in adk:
                    errors.append(f"{rel}: Cloud Scheduler pide '{word.group(1)}' y no es herramienta de ADK_TOOLS")
    return errors


if __name__ == "__main__":
    case_dir = Path(sys.argv[1]).resolve()
    errs = check(case_dir)
    for e in errs:
        print(f"{case_dir.name}: {e}")
    print(f"{case_dir.name}: {'OK' if not errs else f'{len(errs)} problemas'}")
    sys.exit(1 if errs else 0)
