#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 08-training-assistant.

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


class TrainingAssistantStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        base = AgentBase(
            self,
            "Agent",
            name="training-assistant",
            env_name=env_name,
            agent_dir=str(ROOT),
            dockerfile="cases/08-training-assistant/Dockerfile.aws",
            model_resource_arns=model_arns,
            environment={"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id,
                         "LMS_HOMEPAGE": self.node.try_get_context("lms_homepage") or "https://lms.example.com"},
        )
        course = self.node.try_get_context("report_course_id") or "reclamos-tarjetas"
        add_schedule(self, "WeeklyReport", base, payload={"action": "report", "course_id": course}, cron="cron(0 11 ? * MON *)",
                     package_dir=Path(__file__).resolve().parents[2] / "build" / "scheduler")
        # Dueño del contenido: publica con scripts/owner.py y su identidad (el agente no puede publicar)
        owner = iam.ManagedPolicy(self, "OwnerPolicy", managed_policy_name=f"training-assistant-{env_name}-owner", statements=[
            iam.PolicyStatement(sid="ReadCourses", actions=["s3:GetObject"],
                                resources=[base.bucket.arn_for_objects(p) for p in ("training/courses/*", "training/reports/*")]),
            iam.PolicyStatement(sid="ListCourses", actions=["s3:ListBucket"], resources=[base.bucket.bucket_arn],
                                conditions={"StringLike": {"s3:prefix": ["training/courses/*", "training/reports/*"]}}),
            iam.PolicyStatement(sid="PublishCourse", actions=["s3:PutObject"], resources=[base.bucket.arn_for_objects("training/courses/*/course.json")]),
            iam.PolicyStatement(sid="Kms", actions=["kms:Decrypt", "kms:GenerateDataKey"], resources=[base.key.key_arn]),
        ])
        cdk.CfnOutput(self, "OwnerPolicyName", value=owner.managed_policy_name)
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
TrainingAssistantStack(
    app,
    f"TrainingAssistant-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
