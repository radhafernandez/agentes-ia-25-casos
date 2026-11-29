"""Lambda genérica disparada por EventBridge Scheduler: invoca un runtime de AgentCore con un payload fijo.

Variables: AGENT_RUNTIME_ARN, PAYLOAD (JSON, ej. {"action": "batch_extract"}).
Empaquetado (desde la carpeta del caso): make package-scheduler-aws
"""

import json
import os
import uuid

import boto3

client = boto3.client("bedrock-agentcore")


def handler(event, context):
    payload = json.loads(os.environ.get("PAYLOAD", "{}"))
    if isinstance(event, dict) and event.get("payload_override"):
        payload.update(event["payload_override"])
    session = (uuid.uuid4().hex + uuid.uuid4().hex)[:40]
    response = client.invoke_agent_runtime(
        agentRuntimeArn=os.environ["AGENT_RUNTIME_ARN"],
        runtimeSessionId=session,
        payload=json.dumps(payload).encode(),
    )
    body = response["response"].read().decode("utf-8")
    print(body[:4000])
    return {"statusCode": 200, "body": body[:4000]}
