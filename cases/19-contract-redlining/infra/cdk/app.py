#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 19-contract-redlining.

cdk synth -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn1>,<arn2> \\
  -c entra_tenant_id=<inquilino> -c entra_audience=api://<host>/<client-id> [-c escalation_webhook_url=<url>]
cdk deploy -c env=dev ...   (construye las imágenes ARM64 del agente y del gateway con Docker y las publica)
"""

import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import Duration
from aws_cdk import aws_ecr_assets as ecr_assets
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "platform" / "infra" / "cdk"))

from agent_base import AgentBase  # noqa: E402

EXCLUDE = ["**/.git", "**/node_modules", "**/cdk.out", "**/.venv", "**/dist", "**/build", "**/__pycache__"]


class ContractRedliningStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        ctx = self.node.try_get_context
        author = ctx("redline_author") or "Asistente de contratos (IA)"
        webhook = ctx("escalation_webhook_url") or ""
        base = AgentBase(
            self,
            "Agent",
            name="contract-redlining",
            env_name=env_name,
            agent_dir=str(ROOT),
            dockerfile="cases/19-contract-redlining/Dockerfile.aws",
            model_resource_arns=model_arns,
            environment={"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id, "REDLINE_AUTHOR": author,
                         "ESCALATION_WEBHOOK_URL": webhook},
        )
        # Gateway del complemento de Word: sin secretos; JWT de Entra ID validado en la aplicación (WAF en CloudFront en producción)
        gateway = lambda_.DockerImageFunction(
            self, "Gateway", function_name=f"contract-redlining-{env_name}-gateway",
            code=lambda_.DockerImageCode.from_image_asset(str(ROOT), file="cases/19-contract-redlining/Dockerfile.gateway-lambda",
                                                          exclude=EXCLUDE, platform=ecr_assets.Platform.LINUX_ARM64),
            architecture=lambda_.Architecture.ARM_64, memory_size=1536, timeout=Duration.seconds(300), reserved_concurrent_executions=10,
            tracing=lambda_.Tracing.ACTIVE, environment_encryption=base.key,
            environment={"AGENT_CLOUD": "aws", "AGENT_ENV": env_name, "AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id,
                         "AGENT_BUCKET": base.bucket.bucket_name, "BEDROCK_GUARDRAIL_ID": base.guardrail.attr_guardrail_id,
                         "BEDROCK_GUARDRAIL_VERSION": base.guardrail_version.attr_version,
                         "ENTRA_TENANT_ID": ctx("entra_tenant_id") or "CONFIGURE_TENANT", "ENTRA_AUDIENCE": ctx("entra_audience") or "CONFIGURE_AUDIENCE",
                         "ALLOWED_ORIGINS": ctx("allowed_origins") or "", "GATEWAY_MAX_BYTES": "4194304",
                         "REDLINE_AUTHOR": author, "ESCALATION_WEBHOOK_URL": webhook},
        )
        base.bucket.grant_read_write(gateway, "contracts/*")
        base.key.grant_encrypt_decrypt(gateway)
        gateway.add_to_role_policy(iam.PolicyStatement(actions=["bedrock:InvokeModel", "bedrock:Converse", "bedrock:InvokeModelWithResponseStream"], resources=model_arns))
        gateway.add_to_role_policy(iam.PolicyStatement(
            actions=["bedrock:ApplyGuardrail"],
            resources=[f"arn:aws:bedrock:{self.region}:{self.account}:guardrail/{base.guardrail.attr_guardrail_id}"]))
        url = gateway.add_function_url(auth_type=lambda_.FunctionUrlAuthType.NONE)
        cdk.CfnOutput(self, "GatewayUrl", value=url.url)
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
ContractRedliningStack(
    app,
    f"ContractRedlining-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
