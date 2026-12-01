#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 1.

cdk synth -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn1>,<arn2>
cdk deploy -c env=dev ...   (construye la imagen ARM64 con Docker y la publica automáticamente)
"""

import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import aws_secretsmanager as sm

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "platform" / "infra" / "cdk"))

from agent_base import AgentBase  # noqa: E402


class InvestmentMemoStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        base = AgentBase(
            self,
            "Agent",
            name="investment-memo",
            env_name=env_name,
            agent_dir=str(ROOT),
            dockerfile="cases/01-investment-memo/Dockerfile.aws",
            model_resource_arns=model_arns,
            environment={"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id},
        )
        # Datos de mercado (opcional): -c market_mcp_url=https://... crea el secreto del token, sin valor (put-secret-value)
        if market_url := self.node.try_get_context("market_mcp_url"):
            token = sm.Secret(self, "MarketToken", secret_name=f"investment-memo/{env_name}/market-mcp-token", encryption_key=base.key,
                              description="Token del servidor MCP de datos de mercado")
            token.grant_read(base.runtime.role)
            cfn = base.runtime.node.default_child
            cfn.add_property_override("EnvironmentVariables.MARKET_MCP_URL", market_url)
            cfn.add_property_override("EnvironmentVariables.MARKET_MCP_TOKEN_SECRET_ID", token.secret_arn)
            cdk.CfnOutput(self, "MarketSecretArn", value=token.secret_arn)
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
InvestmentMemoStack(
    app,
    f"InvestmentMemo-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
