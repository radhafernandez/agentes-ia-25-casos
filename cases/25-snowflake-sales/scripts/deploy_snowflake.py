"""Despliega los objetos de Snowflake del caso 25 en orden, de forma idempotente.

  pip install -e ".[deploy]"
  python scripts/deploy_snowflake.py --account <org-cuenta> --user <admin> [--authenticator externalbrowser] \\
      --datos-ejemplo                                   # sandbox: carga sample_data/snow (tablas, acceso, documentos)
      --entra-tenant <id> --snowflake-app-uri api://<recurso-snowflake>   # 07: External OAuth con Entra ID
      --wif aws --wif-valor arn:aws:iam::<cuenta>:role/<rol-del-runtime> # 08: usuario de servicio (gcp: uniqueId; azure: object id)
      [--wif-adicional foundry=<object id>]            # Azure: identidad del proyecto de Foundry para el hosted agent
  python scripts/deploy_snowflake.py --dry-run ...     # imprime el SQL sin conectarse

Pasos: 01_base, 02_tablas, 03_seguridad, 04_documentos, carga de documentos, 05_busqueda, vista semántica (YAML),
06_agente, 07_entra_oauth (si hay --entra-tenant), 08_servicio (si hay --wif), 09_monitoreo. Con --solo indique una
lista (por ejemplo --solo docs,semantica,agente) para volver a correr solo esos pasos.
Quien ejecuta necesita ACCOUNTADMIN (monitor de recursos, integración de seguridad, usuario de servicio y vistas de
ACCOUNT_USAGE); el resto corre como VENTAS_IA_OWNER.
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SQL = ROOT / "snowflake"
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_$]*$")
STEPS = ["base", "tablas", "seguridad", "documentos", "docs", "busqueda", "semantica", "agente", "entra", "servicio", "monitoreo"]
FILES = {"base": "01_base.sql", "tablas": "02_tablas.sql", "seguridad": "03_seguridad.sql", "documentos": "04_documentos.sql",
         "busqueda": "05_busqueda.sql", "agente": "06_agente.sql", "entra": "07_entra_oauth.sql", "servicio": "08_servicio.sql",
         "monitoreo": "09_monitoreo.sql"}
TOLERATED = ("already", "ya existe", "is attached", "already exists")


def split_sql(text: str) -> list[str]:
    """Divide en sentencias por ';' fuera de comillas simples y bloques $$ ... $$; quita comentarios de línea."""
    out, buf, i, quote, dollar = [], [], 0, False, False
    while i < len(text):
        ch = text[i]
        if not quote and not dollar and text.startswith("--", i):
            j = text.find("\n", i)
            i = len(text) if j < 0 else j
            continue
        if not quote and text.startswith("$$", i):
            dollar = not dollar
            buf.append("$$")
            i += 2
            continue
        if not dollar and ch == "'":
            quote = not quote
        if ch == ";" and not quote and not dollar:
            stmt = "".join(buf).strip()
            if stmt:
                out.append(stmt)
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        out.append(tail)
    return out


def workload_identity(kind: str, value: str, tenant: str = "") -> str:
    kind = kind.lower()
    if kind == "aws":
        if not re.fullmatch(r"arn:aws:(iam|sts)::\d{12}:(role|user|assumed-role)/[\w+=,.@/-]+", value):
            raise ValueError("--wif-valor debe ser el ARN del rol del runtime (salida runtime_role_arn de Terraform)")
        return f"TYPE = AWS ARN = '{value}'"
    if kind == "gcp":
        if not re.fullmatch(r"\d{10,30}", value):
            raise ValueError("--wif-valor debe ser el uniqueId numérico de la cuenta de servicio (gcloud iam service-accounts describe)")
        return f"TYPE = GCP SUBJECT = '{value}'"
    if kind == "azure":
        if not re.fullmatch(r"[0-9a-fA-F-]{36}", value) or not re.fullmatch(r"[0-9a-fA-F-]{36}", tenant or ""):
            raise ValueError("--wif-valor debe ser el object id (principal id) de la identidad administrada y --entra-tenant el inquilino")
        return f"TYPE = AZURE ISSUER = 'https://login.microsoftonline.com/{tenant}/v2.0' SUBJECT = '{value}'"
    raise ValueError("--wif debe ser aws, gcp o azure")


def render(text: str, values: dict) -> str:
    for k, v in values.items():
        if k.startswith("_"):
            continue
        text = text.replace("{{" + k + "}}", str(v))
    left = re.findall(r"\{\{(\w+)\}\}", text)
    if left:
        raise ValueError(f"faltan valores para: {', '.join(sorted(set(left)))}")
    return text


def values_from(args) -> dict:
    for name in ("db", "wh"):
        if not IDENT.match(getattr(args, name)):
            raise ValueError(f"--{name} inválido")
    if not re.fullmatch(r"[a-z0-9.-]+|auto", args.orchestration_model):
        raise ValueError("--orchestration-model inválido")
    v = {"DB": args.db, "WH": args.wh, "CREDIT_QUOTA": int(args.credit_quota), "ORCHESTRATION_MODEL": args.orchestration_model}
    if args.entra_tenant:
        if not re.fullmatch(r"[0-9a-fA-F-]{36}", args.entra_tenant) or not re.fullmatch(r"api://[\w./-]+|[0-9a-fA-F-]{36}", args.snowflake_app_uri or ""):
            raise ValueError("--entra-tenant debe ser un GUID y --snowflake-app-uri el Application ID URI del recurso (api://...)")
        v |= {"ENTRA_TENANT_ID": args.entra_tenant, "SNOWFLAKE_APP_ID_URI": args.snowflake_app_uri}
    if args.wif:
        v["WORKLOAD_IDENTITY"] = workload_identity(args.wif, args.wif_valor or "", args.entra_tenant or "")
    extra = []
    for item in args.wif_adicional:
        name, _, value = item.partition("=")
        if not args.wif or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,40}", name) or name.upper() == "DEFAULT":
            raise ValueError("--wif-adicional requiere --wif y la forma nombre=valor (nombre sin espacios, distinto de DEFAULT)")
        extra.append(f"ALTER USER SVC_ASISTENTE_VENTAS ADD WORKLOAD IDENTITY {name} {workload_identity(args.wif, value, args.entra_tenant or '')}")
    v["_EXTRA_WIF"] = extra
    return v


def plan(args) -> list[str]:
    steps = [s.strip() for s in args.solo.split(",")] if args.solo else [s for s in STEPS if s not in ("entra", "servicio")]
    if not args.solo:
        if args.entra_tenant:
            steps.insert(steps.index("monitoreo"), "entra")
        if args.wif:
            steps.insert(steps.index("monitoreo"), "servicio")
    bad = [s for s in steps if s not in STEPS]
    if bad:
        raise ValueError(f"pasos desconocidos: {bad}; use {STEPS}")
    return steps


def _csv(path: Path) -> tuple[list[str], list[list]]:
    with path.open(encoding="utf-8") as f:
        rows = list(csv.reader(f))
    return rows[0], rows[1:]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--account", default="")
    ap.add_argument("--user", default="")
    ap.add_argument("--authenticator", default="externalbrowser")
    ap.add_argument("--db", default="VENTAS_IA")
    ap.add_argument("--wh", default="WH_ASISTENTE_VENTAS")
    ap.add_argument("--credit-quota", default=50, type=int, help="créditos por mes del monitor de recursos")
    ap.add_argument("--orchestration-model", default="auto")
    ap.add_argument("--datos-ejemplo", action="store_true", help="carga sample_data/snow (solo sandbox)")
    ap.add_argument("--docs", default=str(ROOT / "sample_data/snow/docs"), help="carpeta con documentos .md")
    ap.add_argument("--entra-tenant", default="")
    ap.add_argument("--snowflake-app-uri", default="")
    ap.add_argument("--wif", default="", choices=["", "aws", "gcp", "azure"])
    ap.add_argument("--wif-valor", default="")
    ap.add_argument("--wif-adicional", action="append", default=[],
                    help="nombre=valor: otra identidad de la misma nube para SVC_ASISTENTE_VENTAS (p. ej. foundry=<object id> en Azure)")
    ap.add_argument("--solo", default="")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    values, steps = values_from(args), plan(args)
    if args.db != "VENTAS_IA" and "semantica" in steps:
        print("Aviso: la configuración del gateway (asistente.yaml) debe usar la misma base:", args.db)

    runner = Runner(None if args.dry_run else _connect(args))
    for step in steps:
        print(f"-- paso: {step}", file=sys.stderr)
        if step in FILES:
            for stmt in split_sql(render((SQL / FILES[step]).read_text(encoding="utf-8"), values)):
                runner.run(stmt)
            if step == "servicio":
                runner.run("USE ROLE ACCOUNTADMIN")
                for stmt in values["_EXTRA_WIF"]:
                    runner.run(stmt)
        elif step == "docs":
            runner.run("USE ROLE VENTAS_IA_OWNER")
            for path in sorted(Path(args.docs).glob("*.md")):
                text = path.read_text(encoding="utf-8")
                title = (text.splitlines() or [path.stem])[0].lstrip("# ").strip()[:300]
                runner.run(f"DELETE FROM {args.db}.DOCS.DOCS_RAW WHERE doc_id = %(id)s", {"id": path.stem})
                runner.run(f"INSERT INTO {args.db}.DOCS.DOCS_RAW (doc_id, titulo, ruta, contenido) VALUES (%(id)s, %(t)s, %(r)s, %(c)s)",
                           {"id": path.stem, "t": title, "r": f"docs/{path.name}", "c": text})
        elif step == "semantica":
            yml = render((SQL / "semantica/ventas.yaml").read_text(encoding="utf-8"), values)
            runner.run("USE ROLE VENTAS_IA_OWNER")
            runner.run("CALL SYSTEM$CREATE_SEMANTIC_VIEW_FROM_YAML(%(schema)s, %(yaml)s)", {"schema": f"{args.db}.SEMANTICA", "yaml": yml})
        if step == "seguridad" and args.datos_ejemplo:
            load_sample(runner, args.db, args.wh)
    runner.close()
    print("Listo. Siguiente: snowflake/README.md, sección 4 (usuarios del piloto) y pruebas por rol.", file=sys.stderr)
    return 0


def _connect(args):
    import snowflake.connector

    return snowflake.connector.connect(account=args.account, user=args.user, authenticator=args.authenticator, role="ACCOUNTADMIN",
                                       application="agentes-ia-caso-25-deploy")


class Runner:
    """Ejecuta sentencias; sin conexión (--dry-run) las imprime. Tolera políticas ya aplicadas (ALTER TABLE)."""

    def __init__(self, conn):
        self.conn, self.statements = conn, []

    def run(self, stmt: str, params: dict | None = None) -> None:
        self.statements.append(stmt)
        if self.conn is None:
            print(stmt.rstrip() + ";\n")
            return
        cur = self.conn.cursor()
        try:
            cur.execute(stmt, params) if params is not None else cur.execute(stmt)
        except Exception as e:
            if not (stmt.upper().startswith(("ALTER TABLE", "ALTER USER")) and any(t in str(e).lower() for t in TOLERATED)):
                raise
            print(f"  ya aplicado: {stmt.splitlines()[0][:90]}", file=sys.stderr)
        finally:
            cur.close()

    def many(self, stmt: str, rows: list[dict]) -> None:
        self.statements.append(stmt)
        if self.conn is None:
            print(f"{stmt};  -- {len(rows)} filas\n")
            return
        cur = self.conn.cursor()
        try:
            cur.executemany(stmt, rows)
        finally:
            cur.close()

    def close(self) -> None:
        if self.conn is not None:
            self.conn.close()


def load_sample(runner: Runner, db: str, wh: str) -> None:
    """Datos ficticios para un sandbox. Reemplaza el contenido de las tablas."""
    base = ROOT / "sample_data/snow"
    runner.run("USE ROLE VENTAS_IA_OWNER")
    runner.run(f"USE WAREHOUSE {wh}")
    tables = {"DATOS.TERRITORIOS": "datos/territorios.csv", "DATOS.CLIENTES": "datos/clientes.csv", "DATOS.PRODUCTOS": "datos/productos.csv",
              "DATOS.VENTAS": "datos/ventas.csv", "DATOS.CUOTAS": "datos/cuotas.csv", "DATOS.SELL_OUT": "datos/sell_out.csv",
              "SEGURIDAD.ACCESO_TERRITORIO": "seguridad/acceso_territorio.csv", "SEGURIDAD.ACCESO_TOTAL": "seguridad/acceso_total.csv"}
    for table, rel in tables.items():
        cols, rows = _csv(base / rel)
        runner.run(f"TRUNCATE TABLE IF EXISTS {db}.{table}")
        stmt = f"INSERT INTO {db}.{table} ({', '.join(cols)}) VALUES ({', '.join(f'%({c})s' for c in cols)})"
        for i in range(0, len(rows), 2000):
            runner.many(stmt, [dict(zip(cols, r, strict=True)) for r in rows[i:i + 2000]])


if __name__ == "__main__":
    raise SystemExit(main())
