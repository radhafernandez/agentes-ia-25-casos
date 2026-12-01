#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 07-staffing-assistant.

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


class StaffingAssistantStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        base = AgentBase(
            self,
            "Agent",
            name="staffing-assistant",
            env_name=env_name,
            agent_dir=str(ROOT),
            dockerfile="cases/07-staffing-assistant/Dockerfile.aws",
            model_resource_arns=model_arns,
            environment={"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id},
        )
        # Jueves 18:00 UTC: horario de la semana siguiente (pendiente de aprobación)
        add_schedule(self, "WeeklyPlan", base, payload={"action": "plan_week", "week_start": "next"}, cron="cron(0 18 ? * THU *)",
                     package_dir=Path(__file__).resolve().parents[2] / "build" / "scheduler")
        # Supervisor de operaciones: aprueba o rechaza el horario con scripts/supervisor.py y su identidad (el agente no puede)
        sup = iam.ManagedPolicy(self, "SupervisorPolicy", managed_policy_name=f"staffing-assistant-{env_name}-supervisor", statements=[
            iam.PolicyStatement(sid="ReadSchedules", actions=["s3:GetObject"], resources=[base.bucket.arn_for_objects("staffing/schedules/*")]),
            iam.PolicyStatement(sid="ListSchedules", actions=["s3:ListBucket"], resources=[base.bucket.bucket_arn],
                                conditions={"StringLike": {"s3:prefix": ["staffing/schedules/*"]}}),
            iam.PolicyStatement(sid="Decide", actions=["s3:PutObject"], resources=[
                base.bucket.arn_for_objects(f"staffing/schedules/*/{f}") for f in ("aprobacion.json", "aprobado.json", "notificaciones_aprobadas.json")]),
            iam.PolicyStatement(sid="Kms", actions=["kms:Decrypt", "kms:GenerateDataKey"], resources=[base.key.key_arn]),
        ])
        cdk.CfnOutput(self, "SupervisorPolicyName", value=sup.managed_policy_name)
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
StaffingAssistantStack(
    app,
    f"StaffingAssistant-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
