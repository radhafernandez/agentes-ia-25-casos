"""Guardia del hook de Kiro (PermissionRequest): niega despliegues, cargas de secretos y cambios irreversibles.

Kiro lo ejecuta antes de pedir permiso para un comando de shell y le pasa el evento en JSON por STDIN
(tool_name, tool_input y permission.command). Si el comando está en la lista, responde deny con el motivo; la persona
lo ejecuta ella misma siguiendo el README (AGENTS.md, regla 8). No reemplaza los permisos de la nube: es una red de
seguridad para que el asistente no lo intente.
"""

from __future__ import annotations

import json
import re
import sys

BLOCKED = [
    (r"\bterraform\b.*\b(apply|destroy|import|state\s+(rm|mv|push))\b", "terraform apply, destroy o cambios de estado"),
    (r"\b(cdk|npx\s+cdk)\b.*\b(deploy|destroy|bootstrap)\b", "cdk deploy o destroy"),
    (r"\baz\b.*\b(deployment\s+\S+\s+create|group\s+delete|keyvault\s+secret\s+set|role\s+assignment\s+create)\b", "despliegues, secretos o roles en Azure"),
    (r"\bgcloud\b.*\b(deploy|secrets\s+versions\s+add|projects\s+add-iam-policy-binding|delete)\b", "despliegues, secretos o IAM en Google Cloud"),
    (r"\baws\b.*\b(secretsmanager\s+(put-secret-value|create-secret|delete-secret)|cloudformation\s+(deploy|delete-stack)|iam\s+(attach|put|create|delete)|s3\s+rm|s3\s+rb)\b", "secretos, IAM o borrados en AWS"),
    (r"\bgit\b.*\bpush\b.*(--force|-f\b)", "git push --force"),
    (r"\bmake\b.*\b(eval-live|push-aws|push-azure|deploy)\b", "eval-live o publicación de imágenes (usa credenciales y costo real)"),
    (r"\brm\s+-rf\s+(/|~|\.\s*$)", "borrado recursivo amplio"),
]


def command_of(event: dict) -> str:
    perm = event.get("permission") or {}
    if perm.get("command"):
        return str(perm["command"])
    ti = event.get("tool_input") or {}
    return str(ti.get("command") or ti.get("cmd") or ti.get("script") or "")


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except Exception:
        return 0
    cmd = command_of(event)
    for pattern, label in BLOCKED:
        if re.search(pattern, cmd, re.I):
            msg = (f"Bloqueado por AGENTS.md (regla 8): {label}. Prepare el comando y explíquelo; "
                   "una persona lo ejecuta siguiendo el README del caso.")
            print(json.dumps({"hookSpecificOutput": {"decision": {"behavior": "deny", "message": msg}}}, ensure_ascii=False))
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
