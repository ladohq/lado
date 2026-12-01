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

import json
import os
import socket
import time
from dataclasses import dataclass

from lado import fingerprint

# The variable of the agent's environment with its launch's token (lado.agent_token).
TOKEN_VARIABLE = "LADO_AGENT_TOKEN"
# PROTOTYPE (LAD-339): where the server half listens, "unix:<path>" or "tcp:<host>:<port>"
# (lado.agent_api_server); unset: the server half runs in this process, as before.
API_VARIABLE = "LADO_AGENT_API"
CONNECT_TIMEOUT = 5.0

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
    if remote():
        try:
            answer = _post("/v0/hook/event", token, {"call": _hook_json(call)})["answer"]
        except Exception as error:  # a hook must never break the agent
            _unreachable("hook_event", error)
            return None
        return Answer(**answer) if answer else None
    from lado import agent_api

    return agent_api.hook_event(token, call)


def hook_done(
    token: str | None, call: HookCall, answer: Answer | None, failure: BaseException | None
) -> None:
    """Tell the server half the answer was printed (`failure` None), or that the client
    failed with `failure`, after or before an answer."""
    if remote():
        body = {
            "call": _hook_json(call),
            "answer": answer.__dict__ if answer else None,
            "failure": f"{type(failure).__name__}: {failure}" if failure else None,
        }
        try:
            _post("/v0/hook/done", token, body)
        except Exception as error:
            _unreachable("hook_done", error)
        return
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
    if remote():
        return _post("/v0/mcp/refusal", token, {"call": call.__dict__})["refusal"]
    from lado import agent_api

    return agent_api.mcp_refusal(token, call)


def mcp_tool_set(token: str | None, call: McpCall) -> str:
    """The tool set of `call`'s agent (lado.mcp_stdio.tool_set); Refused for a refused
    token."""
    if remote():
        try:
            return _post("/v0/mcp/tool_set", token, {"call": call.__dict__})["tool_set"]
        except _HttpError as error:
            if error.code == 403:
                raise Refused(error.body.get("refused", "")) from None
            raise
    from lado import agent_api

    return agent_api.mcp_tool_set(token, call)


def mcp_ready(token: str | None, call: McpCall) -> None:
    """Record that `call`'s launch listed LADO's tools."""
    if remote():
        _post("/v0/mcp/ready", token, {"call": call.__dict__})
        return
    from lado import agent_api

    agent_api.mcp_ready(token, call)


# PROTOTYPE (LAD-339): the calls over the server's socket (lado.agent_api_server).


def remote() -> str | None:
    return os.environ.get(API_VARIABLE) or None


def connect(timeout: float = CONNECT_TIMEOUT) -> socket.socket:
    """A connection to the server half named by API_VARIABLE."""
    where = os.environ[API_VARIABLE]
    kind, _, rest = where.partition(":")
    if kind == "unix":
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        sock.connect(rest)
    elif kind == "tcp":
        host, port = rest.rsplit(":", 1)
        sock = socket.create_connection((host, int(port)), timeout)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    else:
        raise ValueError(f"{API_VARIABLE}={where}: neither unix:<path> nor tcp:<host>:<port>")
    return sock


class _HttpError(Exception):
    def __init__(self, code: int, body: dict):
        super().__init__(f"HTTP {code}: {body}")
        self.code, self.body = code, body


def request_head(path: str, token: str | None, length: int, extra: str = "") -> bytes:
    auth = f"Authorization: Bearer {token}\r\n" if token else ""
    return (
        f"POST {path} HTTP/1.1\r\nHost: lado\r\n{auth}Content-Type: application/json\r\n"
        f"Content-Length: {length}\r\n{extra}\r\n"
    ).encode()


def read_head(reader) -> tuple[int, dict[str, str]]:
    status = reader.readline().decode("latin-1")
    if not status:
        raise ConnectionError("the server half closed the connection")
    code = int(status.split()[1])
    headers = {}
    while (line := reader.readline()) not in (b"\r\n", b"\n", b""):
        name, _, value = line.decode("latin-1").partition(":")
        headers[name.strip().lower()] = value.strip()
    return code, headers


# Seconds the server half may take for one call: a session-start hook waits up to
# hooks.MCP_READY_TIMEOUT (20 s) for the MCP server, and a tool may start a session.
CALL_TIMEOUT = 120.0


def _post(path: str, token: str | None, body: dict) -> dict:
    """One call; a connection each (no keep-alive: the hook's process makes two at most)."""
    data = json.dumps(body).encode()
    with connect() as sock:
        sock.settimeout(CALL_TIMEOUT)
        sock.sendall(request_head(path, token, len(data), "Connection: close\r\n") + data)
        with sock.makefile("rb") as reader:
            code, headers = read_head(reader)
            length = int(headers.get("content-length", "0"))
            answer = json.loads(reader.read(length) or b"{}")
    if code != 200:
        raise _HttpError(code, answer)
    return answer


def _hook_json(call: HookCall) -> dict:
    return {
        "native": call.native,
        "session": call.session,
        "agent": call.agent,
        "instance": call.instance,
        "payload": call.payload,
        "age": time.monotonic() - call.began,
        "snapshot": call.snapshot,
    }


def _unreachable(what: str, error: BaseException) -> None:
    """The hook goes on without the server half: said on stderr, which the CLI may show."""
    import sys

    print(f"lado hook: {what}: the Agent API is unreachable: {error}", file=sys.stderr)
