#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 11-support-chatbot.

cdk synth -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn1>,<arn2>
cdk deploy -c env=dev ...   (construye la imagen ARM64 con Docker y la publica automáticamente)
"""

import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import Duration
from aws_cdk import aws_ecr_assets as ecr_assets
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_secretsmanager as sm

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "platform" / "infra" / "cdk"))

from agent_base import AgentBase  # noqa: E402
from agent_schedule import add_schedule  # noqa: E402


class SupportChatbotStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        base = AgentBase(
            self,
            "Agent",
            name="support-chatbot",
            env_name=env_name,
            agent_dir=str(ROOT),
            dockerfile="cases/11-support-chatbot/Dockerfile.aws",
            model_resource_arns=model_arns,
            environment={"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id},
        )
        # Gateway web del chatbot: Lambda con imagen de contenedor y URL de función (JWT verificado en la app; WAF en CloudFront)
        secret = sm.Secret(self, "AppSecret", secret_name=f"support-chatbot/{env_name}/app", encryption_key=base.key,
                           description="jwt_secret y backend_api_key",
                           secret_object_value={"jwt_secret": cdk.SecretValue.unsafe_plain_text("CAMBIAR"),
                                                "backend_api_key": cdk.SecretValue.unsafe_plain_text("")})
        gateway = lambda_.DockerImageFunction(
            self, "Gateway", function_name=f"support-chatbot-{env_name}-gateway",
            code=lambda_.DockerImageCode.from_image_asset(str(ROOT), file="cases/11-support-chatbot/Dockerfile.gateway-lambda",
                                                          exclude=["**/.git", "**/node_modules", "**/cdk.out", "**/.venv", "**/dist", "**/build", "**/__pycache__"],
                                                          platform=ecr_assets.Platform.LINUX_ARM64),
            architecture=lambda_.Architecture.ARM_64, memory_size=1024, timeout=Duration.seconds(120), reserved_concurrent_executions=20,
            tracing=lambda_.Tracing.ACTIVE, environment_encryption=base.key,
            environment={"AGENT_CLOUD": "aws", "AGENT_ENV": env_name, "AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id,
                         "AGENT_BUCKET": base.bucket.bucket_name, "BEDROCK_GUARDRAIL_ID": base.guardrail.attr_guardrail_id,
                         "BEDROCK_GUARDRAIL_VERSION": base.guardrail_version.attr_version, "SUPPORT_SECRET_ARN": secret.secret_arn,
                         "ALLOWED_ORIGINS": self.node.try_get_context("allowed_origins") or "",
                         "BACKEND_URL": self.node.try_get_context("backend_url") or "",
                         "JWT_JWKS_URL": self.node.try_get_context("jwt_jwks_url") or "",
                         "JWT_ISSUER": self.node.try_get_context("jwt_issuer") or "",
                         "JWT_AUDIENCE": self.node.try_get_context("jwt_audience") or ""},
        )
        secret.grant_read(gateway)
        base.bucket.grant_read_write(gateway, "support/*")
        base.key.grant_encrypt_decrypt(gateway)
        gateway.add_to_role_policy(iam.PolicyStatement(actions=["bedrock:InvokeModel", "bedrock:Converse", "bedrock:InvokeModelWithResponseStream"], resources=model_arns))
        gateway.add_to_role_policy(iam.PolicyStatement(actions=["bedrock:ApplyGuardrail"], resources=["*"]))
        url = gateway.add_function_url(auth_type=lambda_.FunctionUrlAuthType.NONE)
        cdk.CfnOutput(self, "ChatUrl", value=url.url)
        cdk.CfnOutput(self, "AppSecretArn", value=secret.secret_arn)
        add_schedule(self, "DailyReport", base, payload={"action": "report", "yesterday": True}, cron="cron(0 6 * * ? *)",
                     package_dir=Path(__file__).resolve().parents[2] / "build" / "scheduler")
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
SupportChatbotStack(
    app,
    f"SupportChatbot-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
