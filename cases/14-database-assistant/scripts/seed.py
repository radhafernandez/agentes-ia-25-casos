"""Carga el esquema y los datos de ejemplo y crea los permisos del rol del agente.

AWS (Aurora, sin bastión, con RDS Data API y el secreto administrado del usuario maestro):
  python scripts/seed.py rds-data --cluster-arn <arn> --secret-arn <arn> --database distribuidora --agent-role agent_ro
GCP (Cloud SQL Python Connector con el usuario postgres; contraseña desde Secret Manager):
  DB_PASSWORD=$(gcloud secrets versions access latest --secret=<secreto>) \
  python scripts/seed.py cloudsql --instance <proyecto:region:instancia> --database distribuidora --agent-role <sa>@<proyecto>.iam
Azure o cualquier PostgreSQL (psycopg; en Azure la contraseña es un token de Entra del administrador):
  PGPASSWORD=$(az account get-access-token --resource-type oss-rdbms --query accessToken -o tsv) \
  python scripts/seed.py postgres --host <servidor>.postgres.database.azure.com --user <upn-admin> --database distribuidora \
    --agent-role <identidad> --create-role azure

Local (docker compose up -d):
  PGPASSWORD=postgres AGENT_RO_PASSWORD=agent python scripts/seed.py postgres --host localhost --sslmode disable \
    --agent-role agent_ro --create-role local

Opciones: --skip-data (solo permisos, para una base existente; adapte grants.sql a sus tablas).
"""

from __future__ import annotations

import argparse
import os
import re
import time
from pathlib import Path

DB = Path(__file__).resolve().parents[1] / "sample_data" / "db"


def statements(path: Path, role: str = "") -> list[str]:
    text = path.read_text(encoding="utf-8").replace("{{AGENT_ROLE}}", role)
    text = re.sub(r"^\s*--.*$", "", text, flags=re.M)
    return [s.strip() for s in text.split(";\n") if s.strip().rstrip(";")]


def plan(args) -> list[str]:
    stmts = [] if args.skip_data else statements(DB / "schema.sql") + statements(DB / "seed.sql") + ["ANALYZE"]
    if args.create_role == "local":
        pw = os.environ["AGENT_RO_PASSWORD"].replace("'", "''")
        stmts += [f'DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = \'{args.agent_role}\') THEN '
                  f'CREATE ROLE "{args.agent_role}" WITH LOGIN PASSWORD \'{pw}\'; END IF; END $$']
    if args.create_role == "aws":
        stmts += [f'DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = \'{args.agent_role}\') THEN '
                  f'CREATE ROLE "{args.agent_role}" WITH LOGIN; END IF; END $$', f'GRANT rds_iam TO "{args.agent_role}"']
    return stmts + statements(DB / "grants.sql", args.agent_role)


def run_dbapi(conn, stmts: list[str]) -> None:
    cur = conn.cursor()
    for s in stmts:
        cur.execute(s)
    conn.commit()
    conn.close()


def run_rds_data(args, stmts: list[str]) -> None:
    import boto3

    rds = boto3.client("rds-data")
    kw = {"resourceArn": args.cluster_arn, "secretArn": args.secret_arn, "database": args.database}
    for _ in range(10):  # Aurora Serverless puede estar reanudándose
        try:
            tx = rds.begin_transaction(**kw)["transactionId"]
            break
        except rds.exceptions.DatabaseResumingException:
            time.sleep(15)
    else:
        raise SystemExit("La base no respondió")
    try:
        for i, s in enumerate(stmts, 1):
            rds.execute_statement(sql=s, transactionId=tx, **kw)
            print(f"  {i}/{len(stmts)}", end="\r")
        rds.commit_transaction(resourceArn=args.cluster_arn, secretArn=args.secret_arn, transactionId=tx)
    except Exception:
        rds.rollback_transaction(resourceArn=args.cluster_arn, secretArn=args.secret_arn, transactionId=tx)
        raise


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("target", choices=["rds-data", "cloudsql", "postgres"])
    ap.add_argument("--database", default="distribuidora")
    ap.add_argument("--agent-role", required=True)
    ap.add_argument("--create-role", choices=["aws", "azure", "local", "none"], default=None)
    ap.add_argument("--skip-data", action="store_true")
    ap.add_argument("--cluster-arn")
    ap.add_argument("--secret-arn")
    ap.add_argument("--instance")
    ap.add_argument("--host")
    ap.add_argument("--port", type=int, default=5432)
    ap.add_argument("--user", default="postgres")
    ap.add_argument("--sslmode", default="require")
    args = ap.parse_args()
    if args.create_role is None:
        args.create_role = "aws" if args.target == "rds-data" else "none"
    stmts = plan(args)
    print(f"{len(stmts)} sentencias")
    if args.target == "rds-data":
        run_rds_data(args, stmts)
    elif args.target == "cloudsql":
        from google.cloud.sql.connector import Connector

        conn = Connector().connect(args.instance, "pg8000", user=args.user, password=os.environ["DB_PASSWORD"], db=args.database)
        run_dbapi(conn, stmts)
    else:
        import psycopg

        pw = os.environ.get("PGPASSWORD")
        if args.create_role == "azure":  # la función de Entra se ejecuta en la base postgres
            with psycopg.connect(host=args.host, port=args.port, dbname="postgres", user=args.user, password=pw, sslmode=args.sslmode) as c:
                c.execute("SELECT * FROM pgaadauth_create_principal(%s, false, false)", (args.agent_role,))
        run_dbapi(psycopg.connect(host=args.host, port=args.port, dbname=args.database, user=args.user, password=pw, sslmode=args.sslmode), stmts)
    print("\nlisto")


if __name__ == "__main__":
    main()
