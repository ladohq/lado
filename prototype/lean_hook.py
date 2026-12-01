"""PROTOTYPE (LAD-339): `lado hook` as a client of the Agent API alone, to measure what the
hook's process costs when it imports lado.agent_client only, not lado.cli and lado.hooks.

Usage: lean_hook.py <event> <session> <agent> <instance>; the CLI's event on stdin."""

import dataclasses
import os
import sys
import time

began, started = time.monotonic(), time.time()
from lado import agent_client  # noqa: E402


def main(event: str, session: str, agent: str, instance: str) -> int:
    token = os.environ.get(agent_client.TOKEN_VARIABLE)
    call = agent_client.HookCall(event, session, agent, instance, "", began, started)
    call = dataclasses.replace(call, payload=sys.stdin.read())
    answer = agent_client.hook_event(token, call)
    if answer:
        print(answer.output, flush=True)
        agent_client.hook_done(token, call, answer, None)
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:5]))
