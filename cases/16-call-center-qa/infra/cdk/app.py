#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 16-call-center-qa.

Runtime de AgentCore, rol de acceso a datos para Transcribe Call Analytics (solo grabaciones y transcripciones del caso),
permisos del runtime para iniciar trabajos y los programas nocturno y semanal. Equivale a infra/terraform/aws.

cdk synth -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn1>,<arn2> [-c language=es-US]
"""

import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import aws_iam as iam

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "platform" / "infra" / "cdk"))

from agent_base import AgentBase  # noqa: E402
from agent_schedule import add_schedule  # noqa: E402


class CallCenterQaStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        lang = self.node.try_get_context("language") or "es-US"
        base = AgentBase(
            self,
            "Agent",
            name="call-center-qa",
            env_name=env_name,
            agent_dir=str(ROOT),
            dockerfile="cases/16-call-center-qa/Dockerfile.aws",
            model_resource_arns=model_arns,
            environment={"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id, "QA_TRANSCRIBE": "aws", "QA_LANGUAGE": lang},
        )
        role = iam.Role(self, "TranscribeRole", assumed_by=iam.ServicePrincipal("transcribe.amazonaws.com"),
                        description="Transcribe Call Analytics: lee grabaciones y escribe transcripciones del caso 16")
        role.add_to_policy(iam.PolicyStatement(actions=["s3:GetObject"], resources=[base.bucket.arn_for_objects("qa/inbox/voice/*")]))
        role.add_to_policy(iam.PolicyStatement(actions=["s3:PutObject"], resources=[base.bucket.arn_for_objects("qa/raw/aws/*")]))
        role.add_to_policy(iam.PolicyStatement(actions=["s3:ListBucket"], resources=[base.bucket.bucket_arn]))
        base.key.grant_encrypt_decrypt(role)
        base.runtime.add_to_role_policy(iam.PolicyStatement(actions=["transcribe:StartCallAnalyticsJob", "transcribe:GetCallAnalyticsJob"], resources=["*"]))
        base.runtime.add_to_role_policy(iam.PolicyStatement(actions=["iam:PassRole"], resources=[role.role_arn]))
        cfn = base.runtime.node.default_child
        for k, v in {"TRANSCRIBE_ROLE_ARN": role.role_arn, "TRANSCRIBE_KMS_KEY_ID": base.key.key_arn,
                     "QA_AUDIO_URI_PREFIX": f"s3://{base.bucket.bucket_name}", "QA_RAW_URI_PREFIX": f"s3://{base.bucket.bucket_name}"}.items():
            cfn.add_property_override(f"EnvironmentVariables.{k}", v)
        pkg = Path(__file__).resolve().parents[2] / "build" / "scheduler"
        add_schedule(self, "Nightly", base, payload={"action": "nightly"}, cron="cron(0 2 * * ? *)", package_dir=pkg)
        add_schedule(self, "Weekly", base, payload={"action": "weekly_report"}, cron="cron(0 11 ? * MON *)", package_dir=pkg)
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
CallCenterQaStack(
    app,
    f"CallCenterQa-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
