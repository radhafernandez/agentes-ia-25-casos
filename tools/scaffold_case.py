#!/usr/bin/env python3
"""Genera la estructura estándar de un caso: infraestructura (Terraform x3 con access.tf para grupos de Entra ID, CDK, Bicep),
runtimes por nube, Dockerfiles, Makefile, requirements y .env.example.

La lógica propia del caso (app.py, esquemas, pipeline, prompts, pruebas, evals, README)
se escribe después en src/<paquete>/.

Uso:
  python tools/scaffold_case.py --num 02 --slug buy-sell-agent --pkg buysell_agent \
      --title "Buy vs. Sell Side Agent" [--extra-deps '"httpx>=0.27"'] [--extra-env 'SEC_USER_AGENT=...']
"""

from __future__ import annotations

import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "tools" / "case_template"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--num", required=True)
    ap.add_argument("--slug", required=True)
    ap.add_argument("--pkg", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--extra-deps", default="", help='Dependencias extra, ej. \'"httpx>=0.27", "rapidfuzz"\'')
    ap.add_argument("--extra-env", action="append", default=[], help="Líneas extra para .env.example")
    ap.add_argument("--force", action="store_true")
    args = ap.parse_args()

    case = f"{args.num}-{args.slug}"
    if len(args.slug) > 20:
        print(f"Aviso: el slug '{args.slug}' supera 20 caracteres; use un nombre corto en module.base (Azure) y en agent-base.bicep.")
    target = ROOT / "cases" / case
    values = {
        "{{CASE}}": case,
        "{{NUM}}": str(int(args.num)),
        "{{SLUG}}": args.slug,
        "{{SLUG_US}}": args.slug.replace("-", "_"),
        "{{CLASS}}": "".join(p.capitalize() for p in args.slug.split("-")),
        "{{PKG}}": args.pkg,
        "{{TITLE}}": args.title,
        "{{EXTRA_DEPS}}": (", " + args.extra_deps) if args.extra_deps else "",
        "{{EXTRA_ENV}}": "\n".join(f"# {line}" for line in args.extra_env),
    }
    written = 0
    for tmpl in TEMPLATE.rglob("*.tmpl"):
        rel = tmpl.relative_to(TEMPLATE).as_posix()[: -len(".tmpl")]
        rel = rel.replace("src/PKG", f"src/{args.pkg}").replace("env.example", ".env.example")
        out = target / rel
        if out.exists() and not args.force:
            continue
        text = tmpl.read_text(encoding="utf-8")
        for k, v in values.items():
            text = text.replace(k, v)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        written += 1
    # Las dependencias extra también van a los requirements de cada nube (imágenes y Agent Engine)
    extras = [d.strip().strip('"') for d in args.extra_deps.split(",")] if args.extra_deps else []
    for req in target.glob("requirements-*.txt"):
        lines = req.read_text(encoding="utf-8").splitlines()
        names = {line.split(">")[0].split("=")[0].split("[")[0].strip().lower() for line in lines}
        missing = [d for d in extras if d.split(">")[0].split("=")[0].split("[")[0].strip().lower() not in names]
        if missing:
            req.write_text("\n".join(lines + missing) + "\n", encoding="utf-8")
    for d in ("prompts", "evals", "tests", "sample_data"):
        (target / d).mkdir(exist_ok=True)
    (target / "src" / args.pkg / "__init__.py").touch()
    (target / "tests" / "__init__.py").touch()
    print(f"{case}: {written} archivos generados")


if __name__ == "__main__":
    main()
