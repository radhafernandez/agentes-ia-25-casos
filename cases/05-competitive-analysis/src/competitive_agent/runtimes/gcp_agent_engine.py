"""Runtime Google Cloud: ADK en Agent Engine. `root_agent` es el punto de entrada.

Local:      adk web src
Despliegue: make tf-gcp   (o: python -m competitive_agent.runtimes.gcp_agent_engine deploy)
"""

import sys

from agentkit.runtimes import build_adk_agent, deploy_agent_engine

from .. import app as case

root_agent = build_adk_agent(case.AGENT_NAME.replace("-", "_"), case.INSTRUCTIONS, case.ADK_TOOLS, case.DESCRIPTION)

if __name__ == "__main__" and len(sys.argv) > 1 and sys.argv[1] == "deploy":
    print(deploy_agent_engine(root_agent, "competitive-analysis", packages=["competitive_agent", "agentkit"]))
