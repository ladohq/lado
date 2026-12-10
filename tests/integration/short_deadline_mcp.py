"""`lado mcp` (lado.mcp_stdio.main) whose finish_worker polls its operation for SHORT_DEADLINE
seconds instead of agent_client.LONG_TOOLS's: run by tests/integration/test_mcp_tool_calls.py
instead of the module, to reach a long call's deadline within a test."""

import os
import sys

VARIABLE = "SHORT_DEADLINE"


def main() -> int:
    from lado import agent_client, mcp_stdio

    agent_client.LONG_TOOLS["finish_worker"] = float(os.environ[VARIABLE])
    return mcp_stdio.main()


if __name__ == "__main__":
    sys.exit(main())
