#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 25-snowflake-sales. Equivale a infra/terraform/aws.

Runtime de AgentCore (resumen semanal, uso y consultas de BI con el usuario de servicio de Snowflake por WIF, sin
secretos), gateway en Lambda con URL de función que reenvía el token de Entra ID de cada persona a Cortex Agents,
secreto de los flujos de Teams (solo el gateway) y tareas programadas.

cdk synth -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn1>,<arn2> \\
  -c snowflake_account=<org>-<cuenta> -c entra_tenant_id=<inquilino> -c snowflake_app_id_uri=api://<recurso-snowflake>
Antes de cdk deploy: make package-scheduler-aws. Las reglas de EventBridge van en UTC. Después, cree el usuario de
servicio de Snowflake con la salida RuntimeRoleArn (scripts/deploy_snowflake.py --wif aws --wif-valor <arn>).
"""

import re
import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import Duration, RemovalPolicy
from aws_cdk import aws_ecr_assets as ecr_assets
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_secretsmanager as sm

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "platform" / "infra" / "cdk"))

from agent_base import AgentBase  # noqa: E402
from agent_schedule import add_schedule  # noqa: E402

EXCLUDE = ["**/.git", "**/node_modules", "**/cdk.out", "**/.venv", "**/dist", "**/build", "**/__pycache__", "**/.data"]


class SnowflakeSalesStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        ctx = self.node.try_get_context
        account = ctx("snowflake_account") or "CONFIGURE-CUENTA"
        if not re.fullmatch(r"[A-Za-z0-9_-]+", account):
            raise ValueError("snowflake_account debe ser <org>-<cuenta>")
        warehouse = ctx("snowflake_warehouse") or "WH_ASISTENTE_VENTAS"
        keep = RemovalPolicy.RETAIN if env_name == "prod" else RemovalPolicy.DESTROY

        base = AgentBase(self, "Agent", name="snowflake-sales", env_name=env_name, agent_dir=str(ROOT),
                         dockerfile="cases/25-snowflake-sales/Dockerfile.aws", model_resource_arns=model_arns,
                         environment={"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id, "SNOWFLAKE_ACCOUNT": account,
                                      "SNOWFLAKE_WIF_PROVIDER": "AWS", "SNOWFLAKE_USER": "SVC_ASISTENTE_VENTAS",
                                      "SNOWFLAKE_WAREHOUSE": warehouse, "SNOWFLAKE_ROLE": "VENTAS_SERVICIO"})

        pkg = Path(__file__).resolve().parents[2] / "build" / "scheduler"
        add_schedule(self, "Weekly", base, payload={"action": "weekly"}, cron="cron(0 10 ? * MON *)", package_dir=pkg)
        add_schedule(self, "Usage", base, payload={"action": "usage"}, cron="cron(0 11 1 * ? *)", package_dir=pkg)

        teams = sm.Secret(self, "TeamsWebhooks", secret_name=f"snowflake-sales/{env_name}/teams-webhooks", encryption_key=base.key,
                          description="URLs de los flujos de Teams por canal (JSON); solo el gateway las lee")
        teams.apply_removal_policy(keep)
        gateway = lambda_.DockerImageFunction(
            self, "Gateway", function_name=f"snowflake-sales-{env_name}-gateway",
            code=lambda_.DockerImageCode.from_image_asset(str(ROOT), file="cases/25-snowflake-sales/Dockerfile.gateway-lambda",
                                                          exclude=EXCLUDE, platform=ecr_assets.Platform.LINUX_ARM64),
            architecture=lambda_.Architecture.ARM_64, memory_size=512, timeout=Duration.seconds(120), reserved_concurrent_executions=10,
            tracing=lambda_.Tracing.ACTIVE, environment_encryption=base.key,
            environment={"AGENT_CLOUD": "aws", "AGENT_ENV": env_name, "AGENT_BUCKET": base.bucket.bucket_name,
                         "ENTRA_TENANT_ID": ctx("entra_tenant_id") or "CONFIGURE_TENANT",
                         "ENTRA_AUDIENCE": ctx("snowflake_app_id_uri") or "CONFIGURE_SNOWFLAKE_APP_ID_URI",
                         "SNOWFLAKE_SCOPE": ctx("snowflake_scope") or "session:role-any",
                         "SNOWFLAKE_ACCOUNT_URL": f"https://{account.lower()}.snowflakecomputing.com",
                         "ALLOWED_ORIGINS": ctx("allowed_origins") or "", "TEAMS_WEBHOOKS_SECRET_ID": teams.secret_arn})
        base.bucket.grant_read(gateway, "snow/*")
        for prefix in ("requests", "audit", "feedback", "actions"):
            base.bucket.grant_put(gateway, f"snow/{prefix}/*")
        base.key.grant_encrypt_decrypt(gateway)
        teams.grant_read(gateway)
        url = gateway.add_function_url(auth_type=lambda_.FunctionUrlAuthType.NONE)

        cdk.CfnOutput(self, "GatewayUrl", value=url.url)
        cdk.CfnOutput(self, "RuntimeRoleArn", value=base.runtime.role.role_arn, description="Usuario de servicio de Snowflake (WIF)")
        cdk.CfnOutput(self, "TeamsWebhooksSecretArn", value=teams.secret_arn)
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
SnowflakeSalesStack(
    app,
    f"SnowflakeSales-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
