#!/usr/bin/env python3
"""Alternativa AWS CDK (Python) para el caso 02-buy-sell-agent.

cdk synth -c env=dev -c model_id=<perfil> -c fast_model_id=<perfil> -c model_arns=<arn1>,<arn2>
cdk deploy -c env=dev ...   (construye la imagen ARM64 con Docker y la publica automáticamente)
"""

import sys
from pathlib import Path

import aws_cdk as cdk

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / "platform" / "infra" / "cdk"))

from agent_base import AgentBase  # noqa: E402


class BuySellAgentStack(cdk.Stack):
    def __init__(self, scope, construct_id, *, env_name: str, model_id: str, fast_model_id: str, model_arns: list[str], **kwargs):
        super().__init__(scope, construct_id, **kwargs)
        base = AgentBase(
            self,
            "Agent",
            name="buy-sell-agent",
            env_name=env_name,
            agent_dir=str(ROOT),
            dockerfile="cases/02-buy-sell-agent/Dockerfile.aws",
            model_resource_arns=model_arns,
            environment={"AGENT_MODEL_ID": model_id, "AGENT_FAST_MODEL_ID": fast_model_id, "AGENT_PROFILE": self.node.try_get_context("profile") or "buy", "SEC_USER_AGENT": self.node.try_get_context("sec_user_agent") or "CONFIGURE contacto@empresa.com"},
        )
        cdk.CfnOutput(self, "RuntimeArn", value=base.runtime.agent_runtime_arn)

        # Escaneo programado de la cobertura (requiere make package-scheduler-aws antes de synth)
        sched_dir = Path(__file__).resolve().parents[2] / "build" / "scheduler"
        if sched_dir.is_dir():
            from aws_cdk import Duration
            from aws_cdk import aws_events as events
            from aws_cdk import aws_events_targets as targets
            from aws_cdk import aws_iam as iam
            from aws_cdk import aws_lambda as lambda_

            fn = lambda_.Function(
                self, "ScanFn", runtime=lambda_.Runtime.PYTHON_3_12, architecture=lambda_.Architecture.ARM_64,
                handler="aws_lambda_scan.handler", code=lambda_.Code.from_asset(str(sched_dir)),
                timeout=Duration.minutes(15), environment={"AGENT_RUNTIME_ARN": base.runtime.agent_runtime_arn},
            )
            fn.add_to_role_policy(iam.PolicyStatement(
                actions=["bedrock-agentcore:InvokeAgentRuntime"],
                resources=[base.runtime.agent_runtime_arn, f"{base.runtime.agent_runtime_arn}/*"],
            ))
            events.Rule(
                self, "ScanSchedule",
                schedule=events.Schedule.expression("cron(0/30 11-23 ? * MON-FRI *)"),
                targets=[targets.LambdaFunction(fn, retry_attempts=2)],
            )
        else:
            cdk.Annotations.of(self).add_warning("Sin build/scheduler: ejecute make package-scheduler-aws para incluir el escaneo programado.")
        cdk.CfnOutput(self, "BucketName", value=base.bucket.bucket_name)


app = cdk.App()
ctx = app.node.try_get_context
BuySellAgentStack(
    app,
    f"BuySellAgent-{ctx('env') or 'dev'}",
    env_name=ctx("env") or "dev",
    model_id=ctx("model_id") or "CONFIGURE_MODEL_ID",
    fast_model_id=ctx("fast_model_id") or "CONFIGURE_FAST_MODEL_ID",
    model_arns=(ctx("model_arns") or "arn:aws:bedrock:*::foundation-model/*").split(","),
    env=cdk.Environment(account=ctx("account"), region=ctx("region") or "us-east-1"),
)
app.synth()
