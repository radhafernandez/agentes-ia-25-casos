"""Runtime Azure: Microsoft Agent Framework servido como hosted agent de Foundry (puerto 8088).

Local: az login && PYTHONPATH=src python -m competitive_agent.runtimes.azure_foundry
"""

from agentkit.runtimes import build_foundry_agent, serve_foundry
from agentkit.telemetry import setup

from .. import app as case

setup("competitive-analysis-azure")


def build_agent():
    return build_foundry_agent(case.AGENT_NAME, case.INSTRUCTIONS, case.ADK_TOOLS, approval_required=case.APPROVAL_REQUIRED)


if __name__ == "__main__":
    serve_foundry(build_agent())
