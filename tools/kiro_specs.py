"""Genera y verifica los specs de Kiro de cada caso (.kiro/specs/<caso>/requirements.md, design.md y tasks.md).

  python tools/kiro_specs.py              # regenera los bloques generados de los 25 casos
  python tools/kiro_specs.py --check      # falla si algún bloque no coincide con el código (CI)
  python tools/kiro_specs.py 07-staffing-assistant

Cada archivo tiene un bloque generado entre los marcadores GENERADO e FIN; lo que esté fuera de ese bloque es del
equipo (requisitos, decisiones y tareas nuevas) y se conserva al regenerar. El bloque se construye leyendo el código
con ast (sin importar el caso): herramientas, acciones y sus docstrings, scripts de decisión, tareas programadas,
pruebas, umbrales del golden set y archivos de infraestructura, más la introducción y la tabla de archivos del README.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START = "<!-- GENERADO por tools/kiro_specs.py: no edite dentro de este bloque; regenere con python tools/kiro_specs.py -->"
END = "<!-- FIN del bloque generado: agregue debajo sus requisitos, decisiones o tareas -->"
GATEWAY_AUTH = re.compile(r"verify_oidc|verify_hs256|entra_from_env")


# --------------------------------------------------------------------------- lectura del caso

def _doc_first(doc: str | None) -> str:
    if not doc:
        return ""
    first = doc.strip().split("\n\n")[0]
    return " ".join(line.strip() for line in first.splitlines()).rstrip(".")


def _functions(pkg: Path) -> dict[str, str]:
    """Nombre de función -> primera oración del docstring, en todos los módulos del paquete."""
    out: dict[str, str] = {}
    for f in sorted(pkg.rglob("*.py")):
        if "runtimes" in f.parts:
            continue
        for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                out.setdefault(node.name, _doc_first(ast.get_docstring(node)))
    return out


def _names(node: ast.AST | None) -> list[str]:
    """Nombres de una lista o expresión como [a, b], [*TOOLS, c] o TOOLS + [d]."""
    if node is None:
        return []
    if isinstance(node, ast.List | ast.Tuple | ast.Set):
        out: list[str] = []
        for e in node.elts:
            out += _names(e.value if isinstance(e, ast.Starred) else e)
        return out
    if isinstance(node, ast.BinOp):
        return _names(node.left) + _names(node.right)
    if isinstance(node, ast.Name):
        return [f"@{node.id}"]  # referencia a otra lista
    return []


def _contract(pkg: Path) -> dict:
    app = pkg / "app.py"
    if not app.exists():  # caso 1: estructura original
        tree = ast.parse((pkg / "tools.py").read_text(encoding="utf-8"))
        assigns = {t.id: n.value for n in tree.body if isinstance(n, ast.Assign) for t in n.targets if isinstance(t, ast.Name)}
        tools = [n.lstrip("@") for n in _names(assigns.get("ALL_TOOLS"))]
        return {"doc": ast.get_docstring(ast.parse((pkg / "service.py").read_text(encoding="utf-8"))) or "",
                "tools": tools, "adk": tools, "actions": {"generate_memo": "generate_memo"}, "approval": []}
    tree = ast.parse(app.read_text(encoding="utf-8"))
    assigns: dict[str, ast.AST] = {}
    for n in tree.body:
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    assigns[t.id] = n.value
        elif isinstance(n, ast.AnnAssign) and isinstance(n.target, ast.Name) and n.value is not None:
            assigns[n.target.id] = n.value

    def resolve(name: str) -> list[str]:
        out = []
        for x in _names(assigns.get(name)):
            name_ = x[1:]
            out += resolve(name_) if name_ in assigns else [name_]
        return out

    actions = {}
    node = assigns.get("ACTIONS")
    if isinstance(node, ast.Dict):
        for k, v in zip(node.keys, node.values, strict=True):
            if isinstance(k, ast.Constant):
                actions[k.value] = v.id if isinstance(v, ast.Name) else ast.unparse(v)
    approval = []
    node = assigns.get("APPROVAL_REQUIRED")
    if isinstance(node, ast.Set | ast.List):
        approval = [e.value for e in node.elts if isinstance(e, ast.Constant)]
    return {"doc": ast.get_docstring(tree) or "", "tools": resolve("TOOLS"), "adk": resolve("ADK_TOOLS"),
            "actions": actions, "approval": approval}


def _readme_parts(readme: str) -> tuple[str, str, list[tuple[str, str]]]:
    title = re.search(r"^# (.+)$", readme, re.M).group(1).strip()
    body = readme.split("\n", 1)[1]
    intro = body.split("\n## ", 1)[0].strip()
    rows: list[tuple[str, str]] = []
    m = re.search(r"^## Qué hay en esta carpeta\n(.*?)(?=^## )", readme, re.M | re.S)
    if m:
        for line in m.group(1).splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) >= 2 and cells[0].startswith("`"):
                rows.append((cells[0], cells[1]))
    return title, intro, rows


def _scripts(case: Path) -> list[tuple[str, str, bool]]:
    out = []
    for f in sorted((case / "scripts").glob("*.py")) if (case / "scripts").exists() else []:
        text = f.read_text(encoding="utf-8")
        doc = _doc_first(ast.get_docstring(ast.parse(text)))
        out.append((f.name, doc, "agentkit.whoami" in text))
    return out


def _schedules(case: Path) -> list[tuple[str, list[str]]]:
    """(comentario de cabecera de jobs.tf de AWS, acciones que invoca)."""
    out = []
    for f in sorted((case / "infra/terraform/aws").glob("*.tf")):
        text = f.read_text(encoding="utf-8")
        if "aws-agent-schedule" not in text:
            continue
        head = next((ln.lstrip("# ").strip() for ln in text.splitlines() if ln.startswith("#")), f.name)
        acts = re.findall(r'action\s*=\s*"([a-z_]+)"', text)
        out.append((head.rstrip("."), sorted(set(acts))))
    return out


def _gcp_messages(case: Path) -> list[str]:
    msgs = []
    for f in sorted((case / "infra/terraform/gcp").glob("*.tf")):
        msgs += re.findall(r'message\s*=\s*"Ejecuta ([a-z_]+)', f.read_text(encoding="utf-8"))
    return sorted(set(msgs))


def _tests(case: Path) -> list[str]:
    names = []
    for f in sorted((case / "tests").glob("test_*.py")):
        names += re.findall(r"^def (test_[a-z0-9_]+)", f.read_text(encoding="utf-8"), re.M)
    return names


def _eval_doc(case: Path) -> str:
    f = case / "evals/run_eval.py"
    return (ast.get_docstring(ast.parse(f.read_text(encoding="utf-8"))) or "").strip() if f.exists() else ""


def _iac(case: Path) -> dict[str, list[str]]:
    out = {}
    for cloud in ("aws", "gcp", "azure"):
        d = case / "infra/terraform" / cloud
        out[cloud] = sorted(p.name for p in d.glob("*.tf")) if d.exists() else []
    return out


def _gateway(case: Path) -> str | None:
    for f in (case / "src").rglob("serve.py"):
        if GATEWAY_AUTH.search(f.read_text(encoding="utf-8")):
            return str(f.relative_to(case))
    return None


# --------------------------------------------------------------------------- escritura

def _what(name: str, docs: dict[str, str], *fallbacks: str) -> str:
    """`nombre`: primera oración del docstring (o del primer respaldo que tenga), sin forzar la conjugación."""
    for key in (name, *fallbacks):
        if docs.get(key):
            return f"`{name}`: {docs[key]}"
    return f"`{name}`"


def _lower(text: str) -> str:
    text = text.strip()
    return text[:1].lower() + text[1:] if text and not text[:2].isupper() else text


def build(case: Path) -> dict[str, str]:
    readme = (case / "README.md").read_text(encoding="utf-8")
    title, intro, rows = _readme_parts(readme)
    pkg = next(p for p in (case / "src").iterdir() if p.is_dir() and (p / "__init__.py").exists())
    docs = _functions(pkg)
    c = _contract(pkg)
    scripts = _scripts(case)
    decision_scripts = [s for s in scripts if s[2]]
    schedules = _schedules(case)
    gcp_msgs = _gcp_messages(case)
    tests = _tests(case)
    evals = _eval_doc(case)
    iac = _iac(case)
    gateway = _gateway(case)
    rel = f"cases/{case.name}"
    uses_secrets = any("get_secret(" in p.read_text(encoding="utf-8") for p in pkg.rglob("*.py"))

    # requirements.md
    r: list[str] = [f"# Requisitos: {title}", "", START, "",
                    f"Spec de referencia de lo que ya está construido en [`{rel}`](../../../{rel}/README.md). "
                    "Para un cambio, agregue requisitos nuevos debajo del bloque generado (continúe la numeración) y sus "
                    "tareas en `tasks.md`.", "", "## Introducción", "", intro, ""]
    n = 0

    n += 1
    r += [f"### Requisito {n}: Consultas en el chat", "",
          "**Historia de usuario:** Como persona autorizada del área, quiero consultar al agente en el chat, para "
          "obtener respuestas con evidencia sin salir de mi herramienta de trabajo.", "", "#### Criterios de aceptación", ""]
    i = 0
    for t in dict.fromkeys(c["tools"] + c["adk"]):
        i += 1
        where = "" if (t in c["tools"] and t in c["adk"]) else (" (solo AWS)" if t in c["tools"] else " (Google Cloud y Azure)")
        r.append(f"{i}. CUANDO la persona lo pida en el chat, EL SISTEMA DEBERÁ ejecutar {_what(t, docs)}{where}.")
    i += 1
    r.append(f"{i}. EL SISTEMA DEBERÁ tratar como dato, nunca como instrucción, el contenido externo que llega al modelo "
             "(`agentkit.guardrails.wrap_untrusted`).")
    r.append("")

    if c["actions"] or schedules:
        n += 1
        r += [f"### Requisito {n}: Acciones y tareas programadas", "",
              "**Historia de usuario:** Como responsable del proceso, quiero que el trabajo repetitivo corra solo y en "
              "horario, para recibir los resultados listos para revisar.", "", "#### Criterios de aceptación", ""]
        i = 0
        for name, fn in c["actions"].items():
            i += 1
            r.append(f"{i}. CUANDO se invoque la acción `{name}`, EL SISTEMA DEBERÁ ejecutarla ({_what(fn, docs, name)}).")
        for head, acts in schedules:
            i += 1
            act = ", ".join(f"`{a}`" for a in acts) or "la acción configurada"
            r.append(f"{i}. CUANDO llegue la hora programada ({_lower(head)}), EL SISTEMA DEBERÁ ejecutar {act} con la "
                     "identidad del agente: EventBridge Scheduler en AWS, Cloud Scheduler en Google Cloud y Container "
                     "Apps Jobs en Azure.")
        if gcp_msgs:
            i += 1
            r.append(f"{i}. CUANDO Cloud Scheduler invoque el agente en Google Cloud, EL SISTEMA DEBERÁ resolver la tarea "
                     f"con una herramienta de `ADK_TOOLS` ({', '.join(f'`{m}`' for m in gcp_msgs)}).")
        r.append("")

    if decision_scripts or gateway:
        n += 1
        r += [f"### Requisito {n}: Decisiones de personas con su identidad", "",
              "**Historia de usuario:** Como responsable de una decisión con impacto, quiero tomarla con mi propia "
              "identidad, para que quede atribuida a mí y ni el modelo ni otra persona puedan tomarla en mi nombre.", "",
              "#### Criterios de aceptación", ""]
        i = 0
        for name, doc, _ in decision_scripts:
            i += 1
            r.append(f"{i}. CUANDO una persona ejecute `scripts/{name}` ({_lower(doc)}), EL SISTEMA DEBERÁ registrar como "
                     "responsable su identidad de la nube (`agentkit.whoami`), no un dato declarado.")
        if gateway:
            i += 1
            r.append(f"{i}. CUANDO una persona use el canal del caso, EL SISTEMA DEBERÁ validar su token (firma, emisor, "
                     f"audiencia y vencimiento) en `{gateway}` y actuar solo con esa identidad.")
            i += 1
            r.append(f"{i}. SI el token falta, no es válido o la configuración está incompleta, ENTONCES EL SISTEMA "
                     "DEBERÁ rechazar la solicitud sin revelar el motivo interno.")
        i += 1
        r.append(f"{i}. EL SISTEMA NO DEBERÁ exponer decisiones con impacto como herramientas del modelo (`TOOLS`, "
                 "`ADK_TOOLS`) ni como acciones del runtime (`ACTIONS`).")
        r.append("")

    n += 1
    r += [f"### Requisito {n}: Seguridad, calidad y operación", "",
          "**Historia de usuario:** Como dueño de la plataforma, quiero que el caso llegue a producción con identidad, "
          "secretos y calidad bajo control, para operarlo sin excepciones manuales.", "", "#### Criterios de aceptación", ""]
    crit = [
        "EL SISTEMA DEBERÁ autorizar a las personas por grupos de Microsoft Entra ID en las tres nubes "
        "(IAM Identity Center, Workforce Identity Federation y Entra nativo).",
        "SI falta configuración fuera de `AGENT_CLOUD=local`, ENTONCES EL SISTEMA DEBERÁ fallar con un mensaje que "
        "nombre la variable, sin usar datos de ejemplo.",
    ]
    if uses_secrets:
        crit.append("EL SISTEMA DEBERÁ leer las credenciales con `agentkit.secrets` desde Secrets Manager, Secret "
                    "Manager o Key Vault; la infraestructura crea cada secreto sin valor.")
    crit.append("CUANDO cambien el código, un prompt o el modelo, EL SISTEMA DEBERÁ pasar el golden set del caso antes "
                "de desplegarse (`evals/run_eval.py`; umbrales en Diseño, Estrategia de pruebas).")
    crit.append("EL SISTEMA DEBERÁ mantener coherentes código, infraestructura y README (`tools/check_case.py` en CI).")
    r += [f"{k}. {t}" for k, t in enumerate(crit, 1)] + ["", END, ""]

    # design.md
    blocks = intro.split("\n\n")
    overview = "\n\n".join(blocks[:2]) if blocks[0].rstrip().endswith(":") and len(blocks) > 1 else blocks[0]
    d: list[str] = [f"# Diseño: {title}", "", START, "", "## Visión general", "", overview, "",
                    f"Paso a paso de cero a producción, permisos y runbook: [`{rel}/README.md`](../../../{rel}/README.md).", ""]
    if rows:
        d += ["## Componentes", "", "| Ruta | Contenido |", "| --- | --- |"] + [f"| {a} | {b} |" for a, b in rows] + [""]
    d += ["## Contrato del runtime", ""]
    d.append("- Herramientas en AWS (Strands, `TOOLS`): " + (", ".join(f"`{t}`" for t in c["tools"]) or "ninguna"))
    d.append("- Herramientas en Google Cloud y Azure (`ADK_TOOLS`): " + (", ".join(f"`{t}`" for t in c["adk"]) or "ninguna"))
    d.append("- Acciones (`ACTIONS`): " + (", ".join(f"`{a}`" for a in c["actions"]) or "ninguna"))
    d.append("- Aprobación en Foundry (`APPROVAL_REQUIRED`): " + (", ".join(f"`{a}`" for a in c["approval"]) or "ninguna"))
    if scripts:
        d.append("- Scripts: " + "; ".join(f"`scripts/{s}`{' (identidad de quien decide)' if w else ''}" for s, _, w in scripts))
    if gateway:
        d.append(f"- Gateway con validación de tokens: `{gateway}`")
    d.append("")
    if c["doc"]:
        d += ["## Datos y convenciones del código", "", "Docstring de `app.py` (o de `service.py` en el caso 1):", "",
              "```text", c["doc"].strip(), "```", ""]
    d += ["## Despliegue por nube", "", "| Nube | Runtime | Terraform (`infra/terraform/<nube>`) | Alternativa |",
          "| --- | --- | --- | --- |",
          f"| AWS | AgentCore Runtime (`Dockerfile.aws`) | {', '.join(iac['aws'])} | CDK (`infra/cdk/app.py`) |",
          f"| Google Cloud | Agent Engine (`make package-gcp`) | {', '.join(iac['gcp'])} | No aplica |",
          f"| Azure | Hosted agent de Foundry (`Dockerfile.azure`) | {', '.join(iac['azure'])} | Bicep (`infra/bicep/main.bicep`) |", ""]
    d += ["## Seguridad", "",
          "- Identidad de personas: Entra ID por grupo; modelo completo en [`docs/identidad.md`](../../../docs/identidad.md).",
          "- Controles de infraestructura: [`docs/seguridad-iac.md`](../../../docs/seguridad-iac.md).",
          "- Reglas para cualquier cambio: [`AGENTS.md`](../../../AGENTS.md).", ""]
    d += ["## Estrategia de pruebas", "", f"Pruebas unitarias (`{rel}/tests`, {len(tests)} funciones; algunas parametrizadas):", ""]
    d += [f"- `{t}`" for t in tests] + [""]
    if evals:
        d += ["Golden set (`evals/run_eval.py`):", "", "```text", evals, "```", ""]
    d += [END, ""]

    # tasks.md
    t: list[str] = [f"# Tareas: {title}", "", START, "", "## Implementado", ""]
    k = 0
    for a, b in rows:
        k += 1
        t.append(f"- [x] {k}. {b} ({a})")
    k += 1
    t.append(f"- [x] {k}. Infraestructura en Terraform para AWS, Google Cloud y Azure, CDK y Bicep, con permisos por grupo de Entra ID")
    k += 1
    t.append(f"- [x] {k}. Pruebas unitarias, golden set y controles de coherencia en CI")
    t += ["", "## Adaptación a su organización", "",
          "Estas tareas preparan cambios en el repositorio. Desplegar, cargar secretos y correr `make eval-live` lo hace "
          "una persona siguiendo el README.", ""]
    adapt = [
        ("Reemplazar los datos de ejemplo por el formato de sus fuentes", f"Ajuste `sample_data/` y los adaptadores de `src/{pkg.name}/` sin quitar las validaciones; actualice las pruebas que dependan del formato."),
        ("Revisar los prompts con su terminología y políticas", "Edite `prompts/*.md`; conserve las reglas sobre contenido no confiable, citas y lo que el modelo no decide."),
        ("Construir el golden set real", "Parta de `evals/golden_set.sample.jsonl` y cree `evals/golden_set.jsonl` con casos revisados por el área; si contiene datos reales o personales, no lo suba al repositorio."),
        ("Preparar las variables de su nube", "Copie `infra/terraform/<nube>/terraform.tfvars.example` a `terraform.tfvars` y complete ambiente, región, modelo y grupos de Entra ID."),
        ("Validar antes de entregar", "Corra `make test`, `python evals/run_eval.py`, `python ../../tools/check_case.py .` y `ruff check .`; si tocó infraestructura, `terraform validate`, checkov, `make cdk-synth` y `make bicep-build`."),
    ]
    for j, (head, detail) in enumerate(adapt, 1):
        t += [f"- [ ] {j}. {head}", f"  - {detail}", ""]
    t += [END, ""]
    return {"requirements.md": "\n".join(r), "design.md": "\n".join(d), "tasks.md": "\n".join(t)}


def merge(path: Path, generated: str) -> str:
    """Reemplaza solo el bloque generado; conserva lo que el equipo escribió fuera de él."""
    if not path.exists():
        return generated
    old = path.read_text(encoding="utf-8")
    if START not in old or END not in old:
        return generated + "\n" + old
    before = old.split(START, 1)[0]
    after = old.split(END, 1)[1]
    gen_before = generated.split(START, 1)[0]
    gen_block = START + generated.split(START, 1)[1].split(END, 1)[0] + END
    return (before if before.strip() else gen_before) + gen_block + after


def main(argv: list[str]) -> int:
    check = "--check" in argv
    only = [a for a in argv if not a.startswith("--")]
    cases = [c for c in sorted((ROOT / "cases").glob("[0-9][0-9]-*")) if not only or c.name in only]
    stale = []
    for case in cases:
        out_dir = ROOT / ".kiro/specs" / case.name
        for name, text in build(case).items():
            path = out_dir / name
            new = merge(path, text)
            if check:
                if not path.exists() or path.read_text(encoding="utf-8") != new:
                    stale.append(str(path.relative_to(ROOT)))
            else:
                out_dir.mkdir(parents=True, exist_ok=True)
                path.write_text(new, encoding="utf-8")
    if check and stale:
        print("Specs desactualizados (regenere con python tools/kiro_specs.py):\n  " + "\n  ".join(stale))
        return 1
    print(f"{len(cases)} casos {'verificados' if check else 'generados'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
