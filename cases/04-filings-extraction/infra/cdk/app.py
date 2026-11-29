#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 04-filings-extraction.

cdk synth -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn1>,<arn2>
cdk deploy -c env=dev ...   (construye la imagen ARM64 con Docker y la publica automáticamente)
"""

import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import aws_iam as iam

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "platform" / "infra" / "cdk"))

from agent_base import AgentBase  # noqa: E402
from agent_schedule import add_schedule  # noqa: E402


class FilingsExtractionStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        base = AgentBase(
            self,
            "Agent",
            name="filings-extraction",
            env_name=env_name,
            agent_dir=str(ROOT),
            dockerfile="cases/04-filings-extraction/Dockerfile.aws",
            model_resource_arns=model_arns,
            environment={
                "AGENT_MODEL_ID": model_id,
                "AGENT_FAST_MODEL_ID": fast_model_id,
                "AGENT_OCR": "textract",
                "SEC_USER_AGENT": self.node.try_get_context("sec_user_agent") or "CONFIGURE contacto@empresa.com",
                "EDGAR_SOURCE": self.node.try_get_context("edgar_source") or "sec",
            },
        )
        base.runtime.add_to_role_policy(
            iam.PolicyStatement(actions=["textract:StartDocumentTextDetection", "textract:GetDocumentTextDetection"], resources=["*"])
        )
        # Lote diario de filings (requiere make package-scheduler-aws antes de synth)
        add_schedule(self, "Batch", base, payload={"action": "batch_extract"}, cron="cron(0 23 ? * MON-FRI *)",
                     package_dir=Path(__file__).resolve().parents[2] / "build" / "scheduler")
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
FilingsExtractionStack(
    app,
    f"FilingsExtraction-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
