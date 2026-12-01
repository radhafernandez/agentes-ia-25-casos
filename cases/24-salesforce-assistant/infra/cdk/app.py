#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 24-salesforce-assistant. Equivale a infra/terraform/aws.

Runtime de AgentCore (higiene y reporte con el usuario de integración de solo lectura), gateway en Lambda con URL de
función (identidad de cada usuario), llave KMS de la bóveda de tokens que solo usa el gateway, secretos sin valor y
tareas programadas.

cdk synth -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn1>,<arn2> \\
  -c sf_login_url=https://<dominio>.my.salesforce.com -c sf_client_id=<consumer key> \\
  -c entra_tenant_id=<inquilino> -c entra_audience=api://<host>/<client-id> [-c sf_redirect_uri=<gateway>/api/salesforce/callback] [-c sf_app_requires_secret=true]
Antes de cdk deploy: make package-scheduler-aws. Las reglas de EventBridge van en UTC.
"""

import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import Duration, RemovalPolicy
from aws_cdk import aws_ecr_assets as ecr_assets
from aws_cdk import aws_iam as iam
from aws_cdk import aws_kms as kms
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_secretsmanager as sm

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "platform" / "infra" / "cdk"))

from agent_base import AgentBase  # noqa: E402
from agent_schedule import add_schedule  # noqa: E402

EXCLUDE = ["**/.git", "**/node_modules", "**/cdk.out", "**/.venv", "**/dist", "**/build", "**/__pycache__", "**/.data"]


class SalesforceAssistantStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        ctx = self.node.try_get_context
        login = ctx("sf_login_url") or "https://CONFIGURE.my.salesforce.com"
        keep = RemovalPolicy.RETAIN if env_name == "prod" else RemovalPolicy.DESTROY

        base = AgentBase(self, "Agent", name="salesforce-assistant", env_name=env_name, agent_dir=str(ROOT),
                         dockerfile="cases/24-salesforce-assistant/Dockerfile.aws", model_resource_arns=model_arns,
                         environment={"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id, "SF_LOGIN_URL": login})
        integration = sm.Secret(self, "Integration", secret_name=f"salesforce-assistant/{env_name}/integration", encryption_key=base.key,
                                description="Client credentials del usuario de integración de solo lectura; valor con put-secret-value")
        integration.apply_removal_policy(keep)
        integration.grant_read(base.runtime.role)
        base.runtime.node.default_child.add_property_override("EnvironmentVariables.SF_INTEGRATION_SECRET_ID", integration.secret_arn)

        pkg = Path(__file__).resolve().parents[2] / "build" / "scheduler"
        add_schedule(self, "Hygiene", base, payload={"action": "hygiene"}, cron="cron(0 10 ? * MON *)", package_dir=pkg)
        add_schedule(self, "Report", base, payload={"action": "report"}, cron="cron(0 11 1 * ? *)", package_dir=pkg)

        # Política propia: la cuenta administra la llave pero no la usa; solo el gateway cifra y descifra (con contexto oid)
        admin = iam.PolicyStatement(sid="AdminWithoutUse", principals=[iam.AccountRootPrincipal()], resources=["*"], actions=[
            "kms:Create*", "kms:Describe*", "kms:Enable*", "kms:List*", "kms:Put*", "kms:Update*", "kms:Revoke*", "kms:Disable*", "kms:Get*",
            "kms:Delete*", "kms:TagResource", "kms:UntagResource", "kms:ScheduleKeyDeletion", "kms:CancelKeyDeletion", "kms:RotateKeyOnDemand"])
        tokens = kms.Key(self, "Tokens", alias=f"salesforce-assistant-{env_name}-tokens", enable_key_rotation=True, removal_policy=keep,
                         description="Refresh tokens de Salesforce del caso 24 (solo el gateway)", policy=iam.PolicyDocument(statements=[admin]))
        gateway = lambda_.DockerImageFunction(
            self, "Gateway", function_name=f"salesforce-assistant-{env_name}-gateway",
            code=lambda_.DockerImageCode.from_image_asset(str(ROOT), file="cases/24-salesforce-assistant/Dockerfile.gateway-lambda",
                                                          exclude=EXCLUDE, platform=ecr_assets.Platform.LINUX_ARM64),
            architecture=lambda_.Architecture.ARM_64, memory_size=1024, timeout=Duration.seconds(120), reserved_concurrent_executions=10,
            tracing=lambda_.Tracing.ACTIVE, environment_encryption=base.key,
            environment={"AGENT_CLOUD": "aws", "AGENT_ENV": env_name, "AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id,
                         "AGENT_BUCKET": base.bucket.bucket_name, "BEDROCK_GUARDRAIL_ID": base.guardrail.attr_guardrail_id,
                         "BEDROCK_GUARDRAIL_VERSION": base.guardrail_version.attr_version,
                         "ENTRA_TENANT_ID": ctx("entra_tenant_id") or "CONFIGURE_TENANT", "ENTRA_AUDIENCE": ctx("entra_audience") or "CONFIGURE_AUDIENCE",
                         "ALLOWED_ORIGINS": ctx("allowed_origins") or "", "SF_LOGIN_URL": login, "SF_CLIENT_ID": ctx("sf_client_id") or "CONFIGURE",
                         "SF_REDIRECT_URI": ctx("sf_redirect_uri") or "", "TOKEN_VAULT": "aws", "TOKEN_KMS_KEY_ID": tokens.key_arn})
        base.bucket.grant_read(gateway, "sf/*")
        base.bucket.grant_put(gateway, "sf/*")
        base.bucket.grant_delete(gateway, "sf/oauth-state/*")
        base.bucket.grant_delete(gateway, "sf/tokens/*")
        base.key.grant_encrypt_decrypt(gateway)
        # Solo el gateway cifra y descifra la bóveda, y siempre con el contexto oid (el runtime del agente no tiene acceso)
        tokens.add_to_resource_policy(iam.PolicyStatement(
            actions=["kms:Encrypt", "kms:Decrypt"], principals=[gateway.role], resources=["*"],
            conditions={"ForAllValues:StringEquals": {"kms:EncryptionContextKeys": ["oid"]}}))
        gateway.add_to_role_policy(iam.PolicyStatement(actions=["kms:Encrypt", "kms:Decrypt"], resources=[tokens.key_arn],
                                                       conditions={"ForAllValues:StringEquals": {"kms:EncryptionContextKeys": ["oid"]}}))
        gateway.add_to_role_policy(iam.PolicyStatement(actions=["bedrock:InvokeModel", "bedrock:Converse", "bedrock:InvokeModelWithResponseStream"], resources=model_arns))
        gateway.add_to_role_policy(iam.PolicyStatement(
            actions=["bedrock:ApplyGuardrail"], resources=[f"arn:aws:bedrock:{self.region}:{self.account}:guardrail/{base.guardrail.attr_guardrail_id}"]))
        if str(ctx("sf_app_requires_secret") or "").lower() == "true":  # External Client App con secreto además de PKCE
            user_app = sm.Secret(self, "UserApp", secret_name=f"salesforce-assistant/{env_name}/user-app", encryption_key=base.key,
                                 description="Secreto de la app de usuarios; valor con put-secret-value")
            user_app.apply_removal_policy(keep)
            user_app.grant_read(gateway)
            gateway.add_environment("SF_CLIENT_SECRET_ID", user_app.secret_arn)
        url = gateway.add_function_url(auth_type=lambda_.FunctionUrlAuthType.NONE)

        cdk.CfnOutput(self, "GatewayUrl", value=url.url)
        cdk.CfnOutput(self, "IntegrationSecretArn", value=integration.secret_arn)
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
SalesforceAssistantStack(
    app,
    f"SalesforceAssistant-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
