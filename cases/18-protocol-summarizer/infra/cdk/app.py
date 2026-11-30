#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 18-protocol-summarizer.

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


class ProtocolSummarizerStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        fhir_arn = self.node.try_get_context("fhir_arn") or ""  # -c fhir_arn=... -c fhir_url=... para precalificar
        fhir_url = self.node.try_get_context("fhir_url") or ""
        base = AgentBase(
            self,
            "Agent",
            name="protocol-summarizer",
            env_name=env_name,
            agent_dir=str(ROOT),
            dockerfile="cases/18-protocol-summarizer/Dockerfile.aws",
            model_resource_arns=model_arns,
            environment={"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id, "AGENT_OCR": "textract",
                         "FHIR_SOURCE": "aws" if fhir_url else "disabled", "FHIR_BASE_URL": fhir_url},
        )
        base.runtime.add_to_role_policy(
            iam.PolicyStatement(actions=["textract:StartDocumentTextDetection", "textract:GetDocumentTextDetection"], resources=["*"])
        )
        if fhir_arn:  # precalificación: solo lectura del almacén HealthLake de la HCE
            base.runtime.add_to_role_policy(iam.PolicyStatement(
                actions=["healthlake:ReadResource", "healthlake:SearchWithGet", "healthlake:SearchWithPost"], resources=[fhir_arn]))
        pkg = Path(__file__).resolve().parents[2] / "build" / "scheduler"
        add_schedule(self, "Versions", base, payload={"action": "check_new_versions"}, cron="cron(0 10 * * ? *)", package_dir=pkg)
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
ProtocolSummarizerStack(
    app,
    f"ProtocolSummarizer-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
