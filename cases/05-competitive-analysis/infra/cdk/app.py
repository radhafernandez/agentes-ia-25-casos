#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 05-competitive-analysis.

cdk synth -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn1>,<arn2>
cdk deploy -c env=dev ...   (construye la imagen ARM64 con Docker y la publica automáticamente)
"""

import sys
from pathlib import Path

import aws_cdk as cdk

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "platform" / "infra" / "cdk"))

from agent_base import AgentBase  # noqa: E402
from agent_schedule import add_schedule  # noqa: E402


class CompetitiveAnalysisStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        base = AgentBase(
            self,
            "Agent",
            name="competitive-analysis",
            env_name=env_name,
            agent_dir=str(ROOT),
            dockerfile="cases/05-competitive-analysis/Dockerfile.aws",
            model_resource_arns=model_arns,
            environment={
                "AGENT_MODEL_ID": model_id,
                "AGENT_FAST_MODEL_ID": fast_model_id,
                "CRAWLER_USER_AGENT": self.node.try_get_context("crawler_user_agent") or "CONFIGURE (ci@empresa.com)",
                "SEC_USER_AGENT": self.node.try_get_context("sec_user_agent") or "CONFIGURE contacto@empresa.com",
                "WEB_SOURCE": self.node.try_get_context("web_source") or "http",
                "EDGAR_SOURCE": self.node.try_get_context("edgar_source") or "sec",
            },
        )
        pkg = Path(__file__).resolve().parents[2] / "build" / "scheduler"
        # Horarios en UTC (10:00 UTC = 6:00 a. m. en Santo Domingo)
        add_schedule(self, "Scan", base, payload={"action": "scan"}, cron="cron(0 10 * * ? *)", package_dir=pkg)
        add_schedule(self, "Digest", base, payload={"action": "digest", "days": 7}, cron="cron(30 11 ? * MON *)", package_dir=pkg)
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
CompetitiveAnalysisStack(
    app,
    f"CompetitiveAnalysis-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
