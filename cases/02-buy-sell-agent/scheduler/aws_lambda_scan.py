"""Lambda disparada por EventBridge Scheduler: invoca el runtime de AgentCore con scan_coverage.

Empaquetado: make package-scheduler-aws (incluye una versión de boto3 con bedrock-agentcore).
"""

import json
import os
import uuid

import boto3

client = boto3.client("bedrock-agentcore")


def handler(event, context):
    session = (uuid.uuid4().hex + uuid.uuid4().hex)[:40]
    response = client.invoke_agent_runtime(
        agentRuntimeArn=os.environ["AGENT_RUNTIME_ARN"],
        runtimeSessionId=session,
        payload=json.dumps({"action": "scan_coverage"}).encode(),
    )
    body = response["response"].read().decode("utf-8")
    print(body[:4000])
    return {"statusCode": 200, "body": body[:4000]}
