#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 10-ai-slackbot.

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


class AiSlackbotStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        base = AgentBase(
            self,
            "Agent",
            name="ai-slackbot",
            env_name=env_name,
            agent_dir=str(ROOT),
            dockerfile="cases/10-ai-slackbot/Dockerfile.aws",
            model_resource_arns=model_arns,
            environment={"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id},
        )
        # Gateway de Slack: Lambda con imagen de contenedor y URL de función (la app verifica la firma de Slack)
        secret = sm.Secret(self, "SlackSecret", secret_name=f"ai-slackbot/{env_name}/slack", encryption_key=base.key,
                           description="bot_token y signing_secret de la app de Slack",
                           secret_object_value={"bot_token": cdk.SecretValue.unsafe_plain_text("CAMBIAR"),
                                                "signing_secret": cdk.SecretValue.unsafe_plain_text("CAMBIAR")})
        gateway = lambda_.DockerImageFunction(
            self, "Gateway", function_name=f"ai-slackbot-{env_name}-gateway",
            code=lambda_.DockerImageCode.from_image_asset(str(ROOT), file="cases/10-ai-slackbot/Dockerfile.gateway-lambda",
                                                          exclude=["**/.git", "**/node_modules", "**/cdk.out", "**/.venv", "**/dist", "**/build", "**/__pycache__"],
                                                          platform=ecr_assets.Platform.LINUX_ARM64),
            architecture=lambda_.Architecture.ARM_64, memory_size=1024, timeout=Duration.seconds(120), reserved_concurrent_executions=20,
            tracing=lambda_.Tracing.ACTIVE, environment_encryption=base.key,
            environment={"AGENT_CLOUD": "aws", "AGENT_ENV": env_name, "AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id,
                         "AGENT_BUCKET": base.bucket.bucket_name, "BEDROCK_GUARDRAIL_ID": base.guardrail.attr_guardrail_id,
                         "BEDROCK_GUARDRAIL_VERSION": base.guardrail_version.attr_version, "SLACK_SECRET_ARN": secret.secret_arn},
        )
        secret.grant_read(gateway)
        base.bucket.grant_read_write(gateway, "slackbot/*")
        base.key.grant_encrypt_decrypt(gateway)
        gateway.add_to_role_policy(iam.PolicyStatement(actions=["bedrock:InvokeModel", "bedrock:Converse", "bedrock:InvokeModelWithResponseStream"], resources=model_arns))
        gateway.add_to_role_policy(iam.PolicyStatement(actions=["bedrock:ApplyGuardrail"], resources=["*"]))
        # Bolt reinvoca la función de forma asíncrona para los listeners diferidos
        gateway.add_to_role_policy(iam.PolicyStatement(actions=["lambda:InvokeFunction", "lambda:GetFunction"],
                                                       resources=[f"arn:aws:lambda:{self.region}:{self.account}:function:ai-slackbot-{env_name}-gateway"]))
        url = gateway.add_function_url(auth_type=lambda_.FunctionUrlAuthType.NONE)
        cdk.CfnOutput(self, "SlackEventsUrl", value=f"{url.url}slack/events")
        cdk.CfnOutput(self, "SlackSecretArn", value=secret.secret_arn)
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
AiSlackbotStack(
    app,
    f"AiSlackbot-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
