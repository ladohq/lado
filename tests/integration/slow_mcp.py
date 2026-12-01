"""`lado mcp` (lado.mcp_stdio.main) whose list_agents takes 20 s: run by
tests/integration/test_mcp_start.py instead of the module, to end its client's input while a
tool call runs. It writes HELD to stderr when the call has begun."""

import sys
import time

HELD = "slow_mcp: list_agents held"


def main() -> int:
    from lado import mcp_stdio, state

    real = state.status_since

    def status_since(session):  # list_agents' first read
        print(HELD, file=sys.stderr, flush=True)
        time.sleep(20)
        return real(session)

    state.status_since = status_since
    return mcp_stdio.main()


if __name__ == "__main__":
    sys.exit(main())
