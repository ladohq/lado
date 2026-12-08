"""`lado mcp` (lado.mcp_stdio.main) whose list_agents takes 20 s: run by
tests/integration/test_mcp_start.py instead of the module, to end its client's input while a
tool call runs. It writes HELD to stderr when the call has begun: in this process in the
default mode, or as its request to `lado server` in `server` mode."""

import sys
import time

HELD = "slow_mcp: list_agents held"


def _held(real):
    def held(*args, **kwargs):
        print(HELD, file=sys.stderr, flush=True)
        time.sleep(20)
        return real(*args, **kwargs)

    return held


def main() -> int:
    from lado import agent_client, mcp_stdio, state

    state.status_since = _held(state.status_since)  # list_agents' first read
    agent_client.mcp_call = _held(agent_client.mcp_call)
    return mcp_stdio.main()


if __name__ == "__main__":
    sys.exit(main())
