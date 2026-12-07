"""The hook's light entry: the process an agent CLI starts for each of its hook events.

LADO writes every hook argv to run this module with its own Python
(lado.providers.base.hook_argv): `<event> --session S --agent A --instance I --class C
[--limit SECONDS] [--read-only CWD REPO] [--stop]`. It imports lado.agent_client and the standard
library only, never lado.cli, whose import was most of a hook's time. `lado hook` through
lado.cli, the argv of agents launched by an earlier LADO, calls the same `main`.
"""

import argparse
import dataclasses
import os
import secrets
import sys
import time

from lado import agent_client


def main(
    event: str,
    session: str,
    agent: str,
    instance: str,
    read_only: tuple[str, str] | None = None,
    limit: float | None = None,
    kind: str | None = None,
    stop: bool = False,
) -> int:
    """The client half of the hook for a native `event` of class `kind` (None for a hook of
    the previous argv): read the CLI's event, take the fingerprint of a read-only agent's
    folder and repository (`read_only`) within the CLI's `limit` for the hook, hand them to
    the server half (lado.agent_client), print its answer and confirm the print. The hook
    exits 0 whatever happens: errors are logged, and what the server half handed over for an
    output that was never printed waits to be typed in. The agent's stop (`stop`) starts no
    server."""
    began = time.monotonic()  # first: the CLI's limit for the hook runs from its start
    started = time.time()
    token = os.environ.get(agent_client.TOKEN_VARIABLE)
    call = agent_client.HookCall(
        event,
        session,
        agent,
        instance,
        "",
        began,
        started,
        event_id=secrets.token_hex(16),  # the same in every attempt and in its confirmation
        kind=kind,
        limit=limit,
        stop=stop,
    )
    answer = None
    try:
        payload = sys.stdin.read()
        snapshot = agent_client.take_snapshot(*read_only, limit, began) if read_only else None
        call = dataclasses.replace(call, payload=payload, snapshot=snapshot)
        answer = agent_client.hook_event(token, call)
        if answer:
            print(answer.output, flush=True)
    except Exception as exc:
        agent_client.hook_done(token, call, answer, exc)
        return 0
    if answer:
        agent_client.hook_done(token, call, answer, None)
    return 0


def parser() -> argparse.ArgumentParser:
    """The hook's arguments, as hook_argv writes them."""
    parser = argparse.ArgumentParser(prog="lado hook")
    parser.add_argument("event")
    parser.add_argument("--session", required=True)
    parser.add_argument("--agent", required=True)
    parser.add_argument("--instance", required=True)
    # The event's class (lado.providers.base.event_class): the client's budget.
    parser.add_argument("--class", dest="kind")
    # The seconds the CLI waits for the hook (Provider.hook_limit), when it limits it.
    parser.add_argument("--limit", type=float)
    # A read-only agent's turn hooks: what the hook's client needs for its fingerprint.
    parser.add_argument("--read-only", nargs=2, metavar=("CWD", "REPO"))
    # The agent's stop: its event waits in the queue and starts no server.
    parser.add_argument("--stop", action="store_true")
    return parser


def run(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    read_only = tuple(args.read_only) if args.read_only else None
    return main(
        args.event,
        args.session,
        args.agent,
        args.instance,
        read_only,
        args.limit,
        args.kind,
        args.stop,
    )


if __name__ == "__main__":
    # The module's own copy, not a second one under __main__.
    from lado import hook_entry

    sys.exit(hook_entry.run())
