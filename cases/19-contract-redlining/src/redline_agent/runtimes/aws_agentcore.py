"""Runtime AWS: Strands Agents sobre Amazon Bedrock AgentCore Runtime (puerto 8080).

Payload: {"action": "<acción de app.ACTIONS>", ...} o {"action": "chat", "prompt": "...", ...}
Local:   PYTHONPATH=src python -m redline_agent.runtimes.aws_agentcore
"""

from agentkit.runtimes import build_strands_agent, make_agentcore_app
from agentkit.telemetry import setup

from .. import app as case

setup("contract-redlining-aws")


def _chat(payload: dict):
    case.prepare_session(payload)
    return build_strands_agent(case.INSTRUCTIONS, case.TOOLS, trace={"case": "19-contract-redlining"})


app = make_agentcore_app(case.ACTIONS, _chat)

if __name__ == "__main__":
    app.run()
