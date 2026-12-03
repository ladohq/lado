"""The client half of an agent's hook and of its `lado mcp`: what runs on the agent's side.

`lado hook` (lado.hooks.main) reads the CLI's event, takes a read-only agent's git
fingerprint when its arguments ask for one (`take_snapshot`), hands both to the server half
(`hook_event`), prints the answer and confirms the print (`hook_done`). The front of
`lado mcp` (lado.mcp_stdio) asks whether its token is refused (`mcp_refusal`), for its
agent's tool set (`mcp_tool_set`) and to record `mcp_ready` (`mcp_ready`). The server half,
lado.agent_api, checks the agent token in each call, owns LADO's state and answers.

This module reaches LADO's state only through those calls, so it must import none of
it (lado.state, lado.runtime, lado.tmux): the standard library and the git of
lado.fingerprint. The calls' one implementation is the server half in the same process.
"""

import time
from dataclasses import dataclass

from lado import fingerprint

# The variable of the agent's environment with its launch's token (lado.agent_token).
TOKEN_VARIABLE = "LADO_AGENT_TOKEN"

# The Agent API's version (`Lado-Api-Version`); the server's entry
# (lado.server.agent_socket) serves it and the one before it.
API_VERSION = 1

# Of the time the CLI gives a hook (Provider.hook_limit), what the fingerprint leaves for
# the rest of the hook: the start of Python before main, and handing the queue over and the
# sweep after the fingerprint.
STARTUP_RESERVE = 0.5
QUEUE_RESERVE = 1.0

# What the client hands over of a read-only agent's repository: None (not taken),
# {"fingerprint": Fingerprint} or {"failed": why it could not be taken}.
Snapshot = dict


@dataclass(frozen=True)
class HookCall:
    """One run of `lado hook`, as the client hands it to the server half."""

    native: str  # the CLI's own event
    session: str
    agent: str
    instance: str
    payload: str  # what the CLI wrote to the hook's stdin
    began: float  # time.monotonic() at the hook's start: the CLI's limit runs from it
    started: float  # time.time() at the hook's start
    snapshot: Snapshot | None = None
    event_id: str = ""  # 32 hex digits, one per hook run (`Lado-Event-Id`)
    kind: str | None = None  # the event's class (`--class`); None for the previous argv
    limit: float | None = None  # the seconds the CLI waits for the hook (`--limit`)


@dataclass(frozen=True)
class Answer:
    """What the client prints for a hook, and what the server half needs to confirm it."""

    output: str
    provider: str
    where: str  # the neutral event, for the error journal


def deadline(limit: float | None, began: float) -> float | None:
    """When (time.monotonic) a hook started at `began` that the CLI waits for `limit`
    seconds must be done with its fingerprint; None when the CLI waits with no limit."""
    return None if limit is None else began + limit - STARTUP_RESERVE - QUEUE_RESERVE


def budget(by: float | None) -> float:
    """The seconds a fingerprint may take now, to be done `by` (deadline)."""
    if by is None:
        return fingerprint.BUDGET
    return min(fingerprint.BUDGET, by - time.monotonic())


def snapshot(cwd: str, repo: str, by: float | None) -> Snapshot:
    """The fingerprint of the agent's repository at `cwd` with the session's `repo`, to be
    done `by`, or why it could not be taken. Any error is a reason, so that the server half
    still handles the turn and tells the failed check."""
    left = budget(by)
    if left < fingerprint.MIN_BUDGET:
        return {"failed": "no time left in the hook"}
    try:
        return {"fingerprint": fingerprint.take(cwd, repo, left)}
    except fingerprint.FingerprintError as error:
        return {"failed": str(error)}
    except Exception as error:  # e.g. git's output not in the locale's encoding
        return {"failed": f"{type(error).__name__}: {error}"}


def take_snapshot(cwd: str, repo: str, limit: float | None, began: float) -> Snapshot:
    """`snapshot` within the `limit` the CLI gives a hook started at `began`."""
    return snapshot(cwd, repo, deadline(limit, began))


def hook_event(token: str | None, call: HookCall) -> Answer | None:
    """The server half's answer to `call`; None when there is nothing to print. Never
    raises: the server half logs its own errors."""
    from lado import agent_api

    return agent_api.hook_event(token, call)


def hook_done(
    token: str | None, call: HookCall, answer: Answer | None, failure: BaseException | None
) -> None:
    """Tell the server half the answer was printed (`failure` None), or that the client
    failed with `failure`, after or before an answer."""
    from lado import agent_api

    agent_api.hook_done(token, call, answer, failure)


@dataclass(frozen=True)
class McpCall:
    """Who `lado mcp` serves, as its front hands it to the server half."""

    session: str
    agent: str
    instance: str  # LADO_INSTANCE, "" when unset


class Refused(Exception):
    """The server half refused the agent token; its text is the fixed reason."""


def mcp_refusal(token: str | None, call: McpCall) -> str | None:
    """Why the server half refuses to serve `call` by `token`, or None to go on."""
    from lado import agent_api

    return agent_api.mcp_refusal(token, call)


def mcp_tool_set(token: str | None, call: McpCall) -> str:
    """The tool set of `call`'s agent (lado.mcp_stdio.tool_set); Refused for a refused
    token."""
    from lado import agent_api

    return agent_api.mcp_tool_set(token, call)


def mcp_ready(token: str | None, call: McpCall) -> None:
    """Record that `call`'s launch listed LADO's tools."""
    from lado import agent_api

    agent_api.mcp_ready(token, call)
