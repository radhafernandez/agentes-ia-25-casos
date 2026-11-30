"""Ejecución programada de una acción del agente en CDK: regla de EventBridge -> Lambda -> AgentCore Runtime.

Uso (en el app.py del caso, después de crear AgentBase):
    from agent_schedule import add_schedule
    add_schedule(self, "Batch", base, payload={"action": "batch_extract"}, cron="cron(0 12 ? * MON-FRI *)",
                 package_dir=CASE_DIR / "build" / "scheduler")
Si package_dir no existe (no se ejecutó make package-scheduler-aws), agrega una advertencia y no crea nada.
"""

from __future__ import annotations

import json
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import Duration
from aws_cdk import aws_events as events
from aws_cdk import aws_events_targets as targets
from aws_cdk import aws_iam as iam
from aws_cdk import aws_lambda as lambda_
from aws_cdk import aws_sqs as sqs


def add_schedule(scope, construct_id: str, base, *, payload: dict, cron: str, package_dir: Path, timeout_minutes: int = 15):
    if getattr(base, "jwt_enabled", False):
        raise ValueError("La tarea programada invoca el runtime con SigV4: con autorizador JWT no funciona. "
                         "Use IAM Identity Center para las personas (docs/identidad.md) y quite oidc_discovery_url.")
    package_dir = Path(package_dir)
    if not package_dir.is_dir():
        cdk.Annotations.of(scope).add_warning(f"Sin {package_dir}: ejecute make package-scheduler-aws para incluir {construct_id}.")
        return None
    arn = base.runtime.agent_runtime_arn
    dlq = sqs.Queue(scope, f"{construct_id}Dlq", encryption=sqs.QueueEncryption.KMS, encryption_master_key=base.key,
                    retention_period=Duration.days(14))
    fn = lambda_.Function(
        scope, f"{construct_id}Fn", runtime=lambda_.Runtime.PYTHON_3_12, architecture=lambda_.Architecture.ARM_64,
        handler="aws_lambda_invoke.handler", code=lambda_.Code.from_asset(str(package_dir)),
        timeout=Duration.minutes(timeout_minutes), environment={"AGENT_RUNTIME_ARN": arn, "PAYLOAD": json.dumps(payload)},
        environment_encryption=base.key, dead_letter_queue=dlq, reserved_concurrent_executions=1, tracing=lambda_.Tracing.ACTIVE,
    )
    fn.add_to_role_policy(iam.PolicyStatement(actions=["bedrock-agentcore:InvokeAgentRuntime"], resources=[arn, f"{arn}/*"]))
    events.Rule(scope, f"{construct_id}Rule", schedule=events.Schedule.expression(cron),
                targets=[targets.LambdaFunction(fn, retry_attempts=2)])
    return fn
