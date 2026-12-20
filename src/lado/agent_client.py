"""The client half of an agent's hook and of its `lado mcp`: what runs on the agent's side.

The hook (lado.hook_entry) reads the CLI's event, takes a read-only agent's git fingerprint
when its arguments ask for one (`take_snapshot`), hands both to the server half
(`hook_event`), prints the answer and confirms the print (`hook_done`). The front of
`lado mcp` (lado.mcp_stdio) asks whether its token is refused (`mcp_refusal`), for its
agent's tool set (`mcp_tool_set`), in `server` mode for the SDK's answers to the client's
requests but its tool calls (`mcp_answer`) and to its tool calls (`mcp_call`, SERVER_TOOLS
and any other: one request of its own id each, the file of a write_artifact
read here by the rule of `own_file`; a long call's operation polled to its result,
LONG_TOOLS), and to record `mcp_ready` (`mcp_ready`); both send their
own unexpected errors to the error journal (`report_error`). The server half,
lado.agent_api, checks the agent token in each call, owns LADO's state and answers.

Where the server half runs is the agent's `LADO_AGENT_API` (`mode`), which its launch gives
it (lado.providers.base.agent_env): `inprocess` (or unset) calls it in this process;
`server` sends each call to `lado server` over the Agent API's socket at
`LADO_AGENT_API_ADDRESS` (`_request`), HTTP/1.1 with the protocol's headers, one connection
per request, and never falls back to this process. A hook's call there keeps the budget of
its event's class (`--class`, `_Budget`): one that needs an answer tries again while the
server is unreachable, a notification makes one attempt. A hook's event, its confirmation and
an error report the server did not take (unreachable to the end of the budget, or no answer
within it) wait in the launch's queue on disk (lado.agent_queue, `_queue`) for the server to
read; a refusal or the server's own failure is never queued. Every outcome but an answer is
one line in `hooks.log`, never with the token. The first attempt that finds no server
listening asks lado.server_start for the server of the launch's LADO_HOME, started at
most once per process (`_ask_for_server`) as no process's child (its `hooks.log` line names
the server's own pid), and the attempts go on within the same budget;
the agent's stop hook (`--stop`) asks for none. While LADO keeps the server down (`lado
update` or `lado uninstall` holds the server's lock and the update's,
lado.server_start.kept_down) an attempt that finds none listening asks for none and is the
last (`KeptDown`) for a hook, which queues at once (as `starting`: LADO brings the server
back and it applies the event with no notice); the front of `lado mcp` tries again within
its budget, as an update that moves the server keeps it down for a second or two.

This module reaches LADO's state only through those calls, so it must import none of
it (lado.state, lado.runtime, lado.tmux): the standard library, the git of
lado.fingerprint, the log of lado.error_lines and, in `server` mode only, the starter
lado.server_start.
"""

import json
import os
import secrets
import socket
import time
import traceback
from dataclasses import dataclass
from pathlib import Path

from lado import agent_queue, error_lines, fingerprint, lado_home

# The variable of the agent's environment with its launch's token (lado.agent_token).
TOKEN_VARIABLE = "LADO_AGENT_TOKEN"
# Where the server half runs (`mode`), and the Agent API's socket in `server` mode: both set
# by the agent's launch; the client never computes the address.
MODE_VARIABLE = "LADO_AGENT_API"
ADDRESS_VARIABLE = "LADO_AGENT_API_ADDRESS"
INPROCESS = "inprocess"
SERVER = "server"
MODES = (INPROCESS, SERVER)

# The headers naming the session, agent and launch every request acts for, compared by the
# server's entry with its token's (lado.server.agent_socket).
IDENTITY = ("Lado-Session", "Lado-Agent", "Lado-Instance")

# The Agent API's version (`Lado-Api-Version`); the server's entry
# (lado.server.agent_socket) serves it and the one before it.
API_VERSION = 1

# Of the time the CLI gives a hook (Provider.hook_limit), what the fingerprint leaves for
# the rest of the hook: the start of Python before main, and handing the queue over and the
# sweep after the fingerprint.
STARTUP_RESERVE = 0.5
QUEUE_RESERVE = 1.0

# The classes of hook events (lado.providers.base.event_class), as `--class` gives them.
NEEDS_ANSWER = "needs_answer"
NOTIFICATION = "notification"
# A call that needs an answer tries again while the server is unreachable for at most this
# long from the hook's start, backing off from the first delay, doubling, to the last.
RETRY_FOR = 10.0
FIRST_DELAY = 0.1
LAST_DELAY = 1.0
# Its request may wait for the answer at most this long from the hook's start: the
# session-start hook's server half waits up to 20 s for LADO's MCP tools
# (lado.hooks.MCP_READY_TIMEOUT).
ANSWER_WITHIN = 25.0
# A notification's one attempt, and the confirmation of a print, the error report's.
ONE_ATTEMPT = 2.0
NO_TIME = 0.05  # seconds left that are no attempt
# The frames of an error report's stack, its innermost ones (`POST /errors` takes no more).
STACK_MAX = 200
# The front of `lado mcp`: each call tries again while unreachable for at most this long.
MCP_RETRY_FOR = 10.0
# The MCP protocol's housekeeping, the requests a front may send before its first tool call
# (in `server` mode the server's SDK answers them, as any request but a tool call, one
# request each: `mcp_answer`): the handshake, the 2026-07-28 discovery and listen, the lists.
HOUSEKEEPING = (
    "initialize",
    "server/discover",
    "ping",
    "tools/list",
    "prompts/list",
    "resources/list",
    "resources/templates/list",
    "subscriptions/listen",
)

# LADO's tools, each of whose calls the server runs in `server` mode, one request each
# (`mcp_call`), as it runs any other `tools/call` the front relays. Their calls that change
# LADO's state, by where an agent sees whether a call cut by an outage was made (`cut`); the
# others change nothing, or keep their effect and answer in one transaction
# (read_messages), and are made again.
SERVER_TOOLS = (
    "send_message",
    "read_messages",
    "ask_human",
    "recommend",
    "list_agents",
    "list_artifacts",
    "read_artifact",
    "write_artifact",
    "flow_status",
    "flow_advance",
    "list_models",
    "finish_worker",
    "spawn_worker",
    "flow_start",
    "flow_cancel",
    "start_session",
)
# Of them, the tools that resolve the agents' environment: the front sends its own with each
# call (`environ`), for a session whose agents inherit their starter's (lado.agent_env.
# acting_for); the server keeps it nowhere. flow_advance resolves it when its move ends the
# run (lado.runs._commit); start_session for the new session's agents, which start from it.
ENVIRONMENT_TOOLS = (
    "list_models",
    "finish_worker",
    "spawn_worker",
    "flow_start",
    "flow_advance",
    "start_session",
)
# The agent has no tool that lists sessions: the human sees each one in `lado ls` and the UI.
WHERE_SEEN = {
    "send_message": "with the recipient whether the message arrived",
    "ask_human": 'with the human whether the question arrived (send_message to="human")',
    "recommend": "with the human whether the recommendation shows on the question",
    "write_artifact": "list_artifacts",
    "flow_advance": "flow_status",
    "finish_worker": "list_agents",
    "spawn_worker": "list_agents",
    "flow_start": "flow_status",
    "flow_cancel": "flow_status",
    "start_session": "with the human whether the new session runs (lado ls)",
}
# The front waits for one attempt's answer this long: below Kilo's and OpenCode's default
# tool timeout of 60 s. The server finishes a call it gave up on all the same.
TOOL_ANSWER_WITHIN = 50.0
# The tools that may run long, by their deadline in seconds from the call: the server
# answers a call of one with its result within LONG_ANSWER_WITHIN, else 202 with the call's
# own id as the operation's, which the front polls (`POST /mcp/operation`) with waits of
# OPERATION_POLL at most until the result or the deadline. The server keeps a result
# KEEP_OPERATION seconds after the operation ended. Each CLI waits for LADO's tools longer
# than the longest deadline (lado.providers.base.TOOL_TIMEOUT).
LONG_TOOLS = {
    "finish_worker": 120.0,
    "spawn_worker": 120.0,
    "flow_start": 120.0,
    "flow_cancel": 120.0,
    "start_session": 120.0,
}
LONG_ANSWER_WITHIN = 2.0
OPERATION_POLL = 10.0
KEEP_OPERATION = 600.0
NOT_MADE = "LADO server is unreachable; the call was not made; it can be repeated"
IN_PROGRESS = "call in progress"  # the server's 503 to a repeat of a call it is making
STOPPING = "server stopping"  # the server's 503 while it shuts down
# The server's refusals of a poll: the call's row started by a server that died (409), and
# an id it does not keep under the launch (404).
RESTARTED_ERROR = "restarted"
UNKNOWN_ERROR = "unknown operation"
INTERNAL_ERROR = -32603  # JSON-RPC's code of a request the server did not answer
# How a call whose request may have reached the server ended (`cut`).
WENT_AWAY = "went away during"
NO_ANSWER = "no answer"
RESTARTED = "restarted during"
FAILED = "failed during"
STILL_RUNNING = "still running"
UNKNOWN_OPERATION = "unknown operation"


def cut(how: str, tool: str) -> str:
    """The text of a call of `tool` that may have been made: the server went away after its
    request (WENT_AWAY), gave no answer in time (NO_ANSWER), restarted while it made it
    (RESTARTED), or failed with an error of its own after it began (FAILED, the answer it
    keeps for a repeat); of a long call, that it still runs at the tool's deadline
    (STILL_RUNNING) or that the server no longer knows its operation (UNKNOWN_OPERATION);
    with where to check before calling it again, or for a call that changes nothing that it
    can be repeated."""
    where = WHERE_SEEN.get(tool)
    then = f"check {where} before calling it again" if where else "it can be repeated"
    if how == NO_ANSWER:
        return f"LADO server did not answer {tool} within {TOOL_ANSWER_WITHIN:g} s; {then}"
    if how == STILL_RUNNING:
        return f"LADO server is still running {tool} after {_deadline(tool):g} s; {then}"
    if how == UNKNOWN_OPERATION:
        return f"LADO server no longer knows {tool}'s operation; {then}"
    return f"LADO server {how} {tool}; {then}"


def _deadline(tool: str) -> float:
    """The seconds from its call the front polls an operation of `tool` (LONG_TOOLS)."""
    return LONG_TOOLS.get(tool, TOOL_ANSWER_WITHIN)


def server_failed(tool: str | None, failed: "Failed") -> str:
    """The agent's error of the server's failure or refusal of a request: for a call of a
    tool whose calls change LADO's state (WHERE_SEEN) that failed in the server (5xx), part
    of which may have been made, with where to check before calling it again; a refusal
    (4xx) made nothing."""
    where = WHERE_SEEN.get(tool) if failed.status >= 500 else None
    then = f"; check {where} before calling it again" if where else ""
    return f"LADO server failed: {failed}{then}"


# The rule of write_artifact's `file` (lado.artifacts), here so that the front of `lado mcp`
# reads the file on the agent's side in `server` mode by the same rule and words.
MAX_FILE = 25 * 1024 * 1024  # bytes of an artifact's record (lado.artifacts.MAX_SIZE)


class FileRefused(Exception):
    """write_artifact's `file` is refused; its text is the reason the agent gets."""


def own_file(file: str, cwd: str, temp: str | None, home: str) -> Path:
    """`file` resolved (links followed, `..` folded), when it lies in one of the agent's
    folders: the one LADO started it in (`cwd`), or the temporary folder its launch made
    (`temp`); never in LADO_HOME (`home`), which holds lado.db and the agents' configs, even
    inside them. Checked before the file is looked at, so a refusal says nothing of what is
    outside. FileRefused otherwise."""
    given = Path(cwd, file)
    path = given.resolve()
    checked(file, path, cwd, temp, home, given)
    return path


def checked(
    file: str, path: Path, cwd: str, temp: str | None, home: str, given: Path | None = None
) -> None:
    """FileRefused unless `path`, resolved already, is in the agent's folders (`own_file`);
    the file itself is never looked at. `file` as the agent gave it, for the reason."""
    folders = [Path(cwd)] + ([Path(temp)] if temp else [])
    if not path.is_relative_to(Path(home).resolve()) and any(
        path.is_relative_to(folder.resolve()) for folder in folders
    ):
        return
    given = Path(cwd, file) if given is None else given
    resolves = f" (resolves to {path})" if path != given else ""
    temp_part = f" or your temporary folder ({temp})" if temp else ""
    into = "your temporary folder" if temp else "the folder LADO started you in"
    raise FileRefused(
        f"{file}{resolves} is outside your folders: write_artifact takes a file only from the"
        f" folder LADO started you in ({cwd}){temp_part}, never from LADO's own folder"
        f" ({home}); copy a file from elsewhere, such as a skill's template, into {into}"
        " first"
    )


def check_size(size: int, limit: int = MAX_FILE) -> None:
    if size > limit:
        raise FileRefused(f"the content is {size} bytes, the limit is {limit} bytes")


def read_file(path: Path, limit: int = MAX_FILE) -> bytes:
    """The bytes of a file `own_file` gave, its size checked before it is read."""
    if not path.exists():
        raise FileRefused(f"no file {path}")
    if not path.is_file():
        raise FileRefused(f"{path} is not a regular file")
    check_size(path.stat().st_size, limit)
    data = path.read_bytes()
    check_size(len(data), limit)  # it may have grown since
    return data


# What the client hands over of a read-only agent's repository: None (not taken),
# {"fingerprint": Fingerprint} or {"failed": why it could not be taken}.
Snapshot = dict


@dataclass(frozen=True)
class HookCall:
    """One run of a hook, as the client hands it to the server half."""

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
    # In the server: when (time.monotonic) its answer must be on the way, by `Lado-Wait`;
    # each wait of the server half ends by then. None in one process.
    wait_until: float | None = None
    # The agent's stop (`--stop`): what the server does not take waits in the queue, and no
    # server is started for it, so `lado stop` leaves none behind.
    stop: bool = False


@dataclass(frozen=True)
class Answer:
    """What the client prints for a hook, and what the server half needs to confirm it."""

    output: str
    provider: str
    where: str  # the neutral event, for the error journal
    # The ids of the messages the output hands over: its print confirms those
    # (lado.agent_api.hook_done). An older server sends none.
    messages: tuple[int, ...] = ()


def deadline(limit: float | None, began: float) -> float | None:
    """When (time.monotonic) a hook started at `began` that the CLI waits for `limit`
    seconds must be done with its fingerprint, and with its requests; None when the CLI waits
    with no limit."""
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


def mode() -> str:
    """Where the server half runs: `LADO_AGENT_API` as the launch gave it, `inprocess` when
    unset. Another value is returned as it is: a call then fails as an unreachable server's
    (`_request`), never in this process."""
    return os.environ.get(MODE_VARIABLE) or INPROCESS


# The transport of `server` mode.


class Unreachable(Exception):
    """No server answered the call: none listens, the address is missing, it is stopping
    (503), or the connection ended before its answer."""


class NotListening(Unreachable):
    """No server listens at the address: no socket there, or nothing accepts on it. The
    one outcome that starts the server (`_ask_for_server`)."""


class Starting(NotListening):
    """No server listens yet while one is starting (`_starting`): tried again within the
    budget, a notification's one attempt included."""


class Late(Unreachable):
    """The server is there and busy: it answered 503 but `server stopping` (an event not
    processed now, one in progress), or its socket did not take the connection in time."""


class NoTimeLeft(Unreachable):
    """No time was left in the budget for another attempt; `after`, the outcome of the
    attempt before it, if any (a sleep that overslept on a loaded machine)."""

    def __init__(self, after: Unreachable | None = None):
        super().__init__("no time left in the hook")
        self.after = after


class NoServer(Unreachable):
    """No server to try: the mode is not `server`'s, or the address is missing. Another
    attempt would find the same, so none is made."""


class KeptDown(NoServer):
    """No server listens and LADO keeps it down (`lado update` or `lado uninstall` holds the
    server's lock and the update's, lado.server_start.kept_down): none comes within the
    budget, so none is asked for and no attempt follows."""


KEPT_DOWN = "LADO keeps the server down (lado update or lado uninstall runs)"


class Delivered(Unreachable):
    """The request was written whole and the server may have acted on it: the connection
    ended before the answer, or the server said the request is being processed (503
    `call in progress`)."""


class Failed(Exception):
    """The server answered the call with a refusal (400, 401, 404, 409, 413) or its own
    failure (another status): `status`, and the answer's `error`."""

    def __init__(self, status: int, error: str):
        super().__init__(f"{status} {error}")
        self.status, self.error = status, error


class NoAnswer(Exception):
    """The request went out and no answer came within its timeout: the budget is spent."""


class _Connection:
    """One HTTP/1.1 request over the Agent API's Unix socket, on a connection of its own."""

    def __init__(self, address: str, timeout: float):
        import http.client  # only in `server` mode: its import costs the in-process hook

        class Connection(http.client.HTTPConnection):
            def connect(self) -> None:
                self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.sock.settimeout(self.timeout)
                self.sock.connect(address)

        self._http = http.client
        self._connection = Connection("agent-api", timeout=timeout)

    def send(self, method: str, route: str, body: bytes | None, headers: dict) -> tuple:
        """(status, the answer's body); Unreachable before the request went out, Delivered
        when the connection ended after it was written whole and before the status line,
        NoAnswer when the answer did not come in time."""
        connection = self._connection
        try:
            try:
                connection.connect()
            except (FileNotFoundError, ConnectionRefusedError) as error:
                raise NotListening(why_unreachable(error)) from None
            except TimeoutError as error:  # something holds the socket, its backlog full
                raise Late(why_unreachable(error)) from None
            except OSError as error:
                raise Unreachable(why_unreachable(error)) from None
            ended = (self._http.RemoteDisconnected, ConnectionError)
            try:
                connection.request(method, route, body=body, headers=headers)
            except TimeoutError:
                raise NoAnswer() from None
            except ended as error:
                raise Unreachable(
                    f"the connection ended before its answer: {why_unreachable(error)}"
                ) from None
            try:
                answer = connection.getresponse()
                return answer.status, answer.read()
            except TimeoutError:
                raise NoAnswer() from None
            except ended as error:
                raise Delivered(
                    f"the connection ended before its answer: {why_unreachable(error)}"
                ) from None
        finally:
            connection.close()


def why_unreachable(error: BaseException) -> str:
    """Why a connection to the Agent API's socket failed, in the words of `hooks.log` and
    `lado doctor`."""
    if isinstance(error, FileNotFoundError):
        return "no socket at the address"
    if isinstance(error, ConnectionRefusedError):
        return "nothing listens at the address"
    if isinstance(error, TimeoutError):
        return "the connection timed out"
    return f"{type(error).__name__}: {error}"


def _request(
    method: str,
    route: str,
    body: dict | None,
    timeout: float,
    token: str | None,
    who: tuple[str, str, str],
    hook: HookCall | None = None,
    call_id: str | None = None,
) -> dict:
    """One attempt of a call to the server's `route` for `who`, the session, agent and
    launch it acts for: the answer's JSON object for 200, and for a long call's 202 (its
    operation's id). Unreachable, Failed or NoAnswer otherwise. A hook's call (`hook`)
    carries its age and its event's id, a tool call its id (`call_id`)."""
    if mode() != SERVER:
        raise NoServer(f"{MODE_VARIABLE} is {mode()}: use {INPROCESS} or {SERVER}")
    address = os.environ.get(ADDRESS_VARIABLE)
    if not address:
        raise NoServer(f"{ADDRESS_VARIABLE} is not set")
    headers = {"Lado-Api-Version": str(API_VERSION), "Lado-Wait": f"{timeout:.3f}"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    import urllib.parse  # only in `server` mode, as http.client

    for header, name in zip(IDENTITY, who, strict=True):
        headers[header] = urllib.parse.quote(name, safe="")
    if hook is not None:
        headers["Lado-Age"] = f"{max(0.0, time.monotonic() - hook.began):.3f}"
        headers["Lado-Event-Id"] = hook.event_id
    if call_id is not None:
        headers["Lado-Call-Id"] = call_id
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    status, said = _Connection(address, timeout).send(method, route, data, headers)
    try:
        answer = json.loads(said.decode())
    except ValueError:
        answer = None
    if status == 503:
        why = answer.get("error") if isinstance(answer, dict) else None
        if why == IN_PROGRESS:
            raise Delivered(f"503 {why}")
        if why == STOPPING:
            raise Unreachable(f"503 {why}")
        raise Late(f"503 {why or 'unavailable'}")
    if status not in (200, 202) or not isinstance(answer, dict):
        error = answer.get("error") if isinstance(answer, dict) else None
        if status == 409 and isinstance(answer, dict) and "versions" in answer:
            error = f"{error}: the client's {API_VERSION}, the server's {answer.get('versions')}"
        raise Failed(status, str(error or "not a JSON object"))
    return answer


@dataclass(frozen=True)
class _Budget:
    """How long one call may take (time.monotonic): `retry_until` no attempt starts after it
    (None: one attempt only), `end` no attempt waits past it."""

    end: float
    retry_until: float | None

    def left(self) -> float:
        return self.end - time.monotonic()


def _hook_budget(call: HookCall) -> _Budget:
    """A hook's budget by its class: one that needs an answer (or of the previous argv, with
    no class) tries again for RETRY_FOR at most, within the CLI's limit less the reserves,
    and waits for an answer to ANSWER_WITHIN at most; a notification makes one attempt of
    ONE_ATTEMPT at most within that limit."""
    if call.kind == NOTIFICATION:
        return _one_attempt(call)
    by = deadline(call.limit, call.began)
    retry_until = call.began + RETRY_FOR
    end = call.began + (RETRY_FOR if by is None else ANSWER_WITHIN)
    if by is not None:
        retry_until, end = min(retry_until, by), min(end, by)
    return _Budget(end, retry_until)


def _one_attempt(call: HookCall | None = None) -> _Budget:
    """One attempt of ONE_ATTEMPT at most, within a hook's limit less the reserves."""
    end = time.monotonic() + ONE_ATTEMPT
    by = deadline(call.limit, call.began) if call else None
    return _Budget(end if by is None else min(end, by), None)


def _attempts(
    budget: _Budget,
    attempt,
    starter: tuple[str, str] | None = None,
    waits_kept_down: bool = False,
) -> dict:
    """`attempt(timeout)` within `budget`: again after a growing delay while the server is
    unreachable and the budget lets another start, never sleeping past it; a budget of one
    attempt too while a server is starting (Starting), to its end. Unreachable when the last
    attempt was, or when no time was left for one (NoTimeLeft). With `starter`, an attempt
    that finds no server listening asks for one (`_ask_for_server`), without more time.
    KeptDown at once while LADO keeps the server down (`_not_listening`), but with
    `waits_kept_down`, tried again within the budget like any outage: LADO brings the
    server back after a move during an update in a second or two."""
    delay = FIRST_DELAY
    last = None
    while True:
        left = budget.left()
        if left <= NO_TIME:
            raise NoTimeLeft(last)
        try:
            return attempt(left)
        except Unreachable as unreachable:
            last = unreachable = _not_listening(unreachable, starter)
            until = budget.retry_until
            if until is None and isinstance(unreachable, Starting):
                until = budget.end
            waited = waits_kept_down and isinstance(unreachable, KeptDown)
            if until is None or (isinstance(unreachable, NoServer) and not waited):
                raise unreachable from None
            now = time.monotonic()
            if now + delay > until or now + delay + NO_TIME >= budget.end:
                raise unreachable from None
            time.sleep(delay)
            delay = min(delay * 2, LAST_DELAY)


def _not_listening(unreachable: Unreachable, starter: tuple[str, str] | None) -> Unreachable:
    """What an attempt that ended `unreachable` ends with. For no server listening: KeptDown
    while LADO keeps the server of this process's LADO_HOME down (lado.server_start.kept_down),
    else the server asked for with `starter` (`_ask_for_server`), then Starting while a
    server is starting (`_starting`), else the same."""
    if not isinstance(unreachable, NotListening):
        return unreachable
    from lado import server_start  # only in `server` mode: the in-process hook never

    folder = server_start.home()
    if folder is not None and server_start.kept_down(folder):
        return KeptDown(KEPT_DOWN)
    if starter is not None:
        _ask_for_server(*starter)
    if _starting(folder):
        return Starting(str(unreachable))
    return unreachable


def _starting(folder: Path | None) -> bool:
    """Whether a server is starting: the one this process started still runs, or the server
    lock of the LADO_HOME `folder` is held and LADO does not keep it down
    (lado.server_start.starting). Without LADO_HOME (an agent in a container) only the
    first can tell. The start's throttle is no sign: a server that died before it came up
    leaves it."""
    if _started is not None and _runs(_started):
        return True
    from lado import server_start

    return folder is not None and server_start.starting(folder)


def _runs(pid: int) -> bool:
    """Whether the process `pid` runs (the server this process started: no child of it,
    reaped by the system once it ends). A pid we may not signal is no longer that server,
    as for lado.server.run's own check."""
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, PermissionError):
        return False
    return True


# Whether this process started the server, or failed to: at most once per process, so a
# hook's event and its confirmation, or the front of `lado mcp`'s calls, start at most one.
# An ask that started nothing (the lock held, the throttle) leaves it to a later attempt.
_server_asked = False
# The pid of the server this process started, while it may be starting (`_starting`).
_started: int | None = None


def _ask_for_server(who: str, logged: str) -> None:
    """Start `lado server` of this process's LADO_HOME for `who` (lado.server_start), at
    most once per process; a line in hooks.log under `logged` when it started one or could
    not. Never raises."""
    global _server_asked, _started
    if _server_asked:
        return
    try:
        from lado import server_start  # only in `server` mode: the in-process hook never

        started = server_start.start(who)
        if started is not None:
            _server_asked, _started = True, started.pid
            _log(f"{logged}: started lado server (pid {started.pid})")
    except Exception as error:
        _server_asked = True
        _log(f"{logged}: could not start lado server: {type(error).__name__}: {error}")


def _log(text: str) -> None:
    error_lines.bounded_append(lado_home.path() / "hooks.log", f"{text}\n")


def _outcome(who: str, route: str, error: Exception, queued: str = "") -> None:
    """The call's line in hooks.log for an outcome that is no answer, ending with what
    became of it in the queue (`queued`, `_queue`'s)."""
    if isinstance(error, NoAnswer):
        what = "no answer within the hook's budget"
    elif isinstance(error, Failed):
        what = f"refused {error}" if error.status in (400, 401, 404, 409, 413) else f"{error}"
    else:
        what = f"unreachable: {error}"
    _log(f"{who}: agent-api {route}: {what}{queued}")


def _cause(error: Exception) -> str:
    """Why the server did not take a call that ended with `error` (lado.agent_queue's
    causes): its last attempt's outcome. No answer in time, a busy server's 503 or a
    connection not taken in time is LATE; nothing listening while a server is starting, or
    while LADO keeps it down and brings it back itself (KeptDown), is STARTING; no time left
    takes the attempt's before it; anything else is UNREACHABLE."""
    if isinstance(error, NoTimeLeft):
        return agent_queue.UNREACHABLE if error.after is None else _cause(error.after)
    if isinstance(error, (NoAnswer, Late)):
        return agent_queue.LATE
    if isinstance(error, (Starting, KeptDown)):
        return agent_queue.STARTING
    return agent_queue.UNREACHABLE


def _queue(
    kind: str,
    token: str | None,
    who: tuple[str, str, str],
    event_id: str,
    age: float,
    fields: dict,
    cause: str = agent_queue.UNREACHABLE,
) -> str:
    """Put what the server did not take into the launch's queue (lado.agent_queue): an entry
    of `kind` for `who`, the session, agent and launch, with the event's id, the seconds
    since the hook's start (`age`) and why it waits (`cause`). Returns the end of the call's
    hooks.log line: whether it was queued, with its cause but an outage's, and why not.
    Never raises."""
    folder = os.environ.get(agent_queue.VARIABLE)
    if not folder:
        return "; not queued: no queue folder"  # a launch from before the queue
    if not token:
        return "; not queued: no agent token"  # the server would refuse it
    session, agent, instance = who
    entry = {
        "format": agent_queue.FORMAT,
        "api": API_VERSION,
        "kind": kind,
        "session": session,
        "agent": agent,
        "instance": instance,
        "token": token,
        "id": event_id,
        "written": time.time(),
        "age": round(max(0.0, age), 3),
        "cause": cause,
        **fields,
    }
    try:
        if not agent_queue.write(folder, entry):
            return "; not queued: over the queue's caps"
    except Exception as error:  # a full disk, a folder gone: the hook goes on
        return f"; not queued: {type(error).__name__}: {error}"
    return "; queued" if cause == agent_queue.UNREACHABLE else f"; queued ({cause})"


def _hook_who(call: HookCall) -> str:
    return f"{call.native} {call.session}/{call.agent}"


def _call_hook(
    route: str, body: dict, token: str | None, call: HookCall, budget: _Budget, queued: tuple
):
    """The answer of a hook's call within `budget`; None, logged, for any other outcome.
    What the server did not take goes to the queue as `queued`, (kind, its fields)."""
    try:
        return _attempts(
            budget,
            lambda timeout: _request("POST", route, body, timeout, token, _who(call), call),
            None if call.stop else (f"hook:{call.session}/{call.agent}", _hook_who(call)),
        )
    except (Unreachable, Failed, NoAnswer) as error:
        lost = ""
        if not isinstance(error, Failed):
            kind, fields = queued
            age = time.monotonic() - call.began
            lost = _queue(kind, token, _who(call), call.event_id, age, fields, _cause(error))
        _outcome(_hook_who(call), route, error, lost)
        return None


def _who(call: "HookCall | McpCall") -> tuple[str, str, str]:
    return call.session, call.agent, call.instance


def _reported(call: "HookCall | McpCall") -> dict:
    """report_error's names of the call's agent."""
    return {"session": call.session, "agent": call.agent, "instance": call.instance}


def _failure_text(error: BaseException) -> str:
    return "".join(traceback.format_exception_only(type(error), error)).strip()


def hook_event(token: str | None, call: HookCall) -> Answer | None:
    """The server half's answer to `call`; None when there is nothing to print. Never
    raises: the server half logs its own errors, and the client its own."""
    if mode() == INPROCESS:
        from lado import agent_api

        return agent_api.hook_event(token, call)
    try:
        body = {"native": call.native, "payload": call.payload, "snapshot": call.snapshot}
        queued = (agent_queue.EVENT, {**body, "class": call.kind})
        said = _call_hook("/hook/event", body, token, call, _hook_budget(call), queued)
        answer = said.get("answer") if said else None
        if not isinstance(answer, dict):
            return None
        messages = tuple(m for m in answer.get("messages") or () if isinstance(m, int))
        return Answer(answer["output"], answer["provider"], answer["where"], messages)
    except Exception as error:  # the client's own mistake: journaled by the server
        report_error(f"hook:{call.native}", error, **_reported(call))
        return None


def hook_done(
    token: str | None, call: HookCall, answer: Answer | None, failure: BaseException | None
) -> None:
    """Tell the server half the answer was printed (`failure` None), or that the client
    failed with `failure`, after or before an answer. In `server` mode a failure before any
    answer is the client's own error, sent to the error journal (`report_error`); the
    confirmation is one attempt, as a notification's. Never raises."""
    if mode() == INPROCESS:
        from lado import agent_api

        agent_api.hook_done(token, call, answer, failure)
        return
    try:
        if answer is None:
            if failure is not None:
                report_error(f"hook:{call.native}", failure, **_reported(call))
            return
        said = {"provider": answer.provider, "where": answer.where}
        body = {
            "native": call.native,
            "answer": said,
            "failure": _failure_text(failure) if failure is not None else None,
        }
        queued = (agent_queue.PRINTED, body)
        _call_hook("/hook/done", body, token, call, _one_attempt(call), queued)
    except Exception:  # a hook must never break the agent
        _log(f"{_hook_who(call)}\n{traceback.format_exc()}")


def report_error(
    where: str,
    error: BaseException,
    provider: str | None = None,
    session: str | None = None,
    agent: str | None = None,
    instance: str | None = None,
) -> None:
    """An unexpected exception of the client of `session`'s `agent` of launch `instance`: in
    `server` mode sent to the server's error journal (`POST /errors`, one attempt), which
    takes the session and the agent from the token; in this process a line of
    lado.telemetry's journal. Never raises."""
    try:
        if mode() == INPROCESS:
            from lado import telemetry

            telemetry.record(where, error, provider=provider, session=session, agent=agent)
            return
        import lado

        scrubbed = error_lines.scrub(where, error, provider)
        body = {
            **scrubbed,
            "stack": scrubbed["stack"][-STACK_MAX:],  # the server takes no more
            "lado": lado.__version__,
            "message": str(error),
            "traceback": "".join(
                traceback.format_exception(type(error), error, error.__traceback__)
            ),
        }
        token = os.environ.get(TOKEN_VARIABLE)
        who = (session or "", agent or "", instance or "")
        try:
            _attempts(
                _one_attempt(),
                lambda timeout: _request("POST", "/errors", body, timeout, token, who),
            )
        except (Unreachable, Failed, NoAnswer) as failed:
            lost = ""
            if not isinstance(failed, Failed):
                fields = {"error": body}
                lost = _queue(
                    agent_queue.ERROR,
                    token,
                    who,
                    secrets.token_hex(16),
                    0.0,
                    fields,
                    _cause(failed),
                )
            _outcome(f"{where} {session}/{agent}", "/errors", failed, lost)
    except Exception:
        _log(f"{where} {session}/{agent}: reporting an error\n{traceback.format_exc()}")


@dataclass(frozen=True)
class McpCall:
    """Who `lado mcp` serves, as its front hands it to the server half."""

    session: str
    agent: str
    instance: str  # LADO_INSTANCE, "" when unset


class Refused(Exception):
    """The server half refused the agent token; its text is the fixed reason."""


# The tool set the start's `mcp_refusal` got in `server` mode, for the first `mcp_tool_set`:
# the start makes one request.
_tool_sets: dict[tuple[str | None, McpCall], str] = {}


def _mcp_call(method: str, route: str, body: dict | None, token: str | None, call: McpCall):
    """A call of the front of `lado mcp` in `server` mode: tried again while unreachable for
    MCP_RETRY_FOR at most, also while LADO keeps the server down (an update that moves it:
    the front starting then must not end without its tools). Unreachable, Failed or
    NoAnswer, logged, otherwise."""
    start = time.monotonic()
    budget = _Budget(start + MCP_RETRY_FOR, start + MCP_RETRY_FOR)
    try:
        return _attempts(
            budget,
            lambda timeout: _request(method, route, body, timeout, token, _who(call)),
            (f"mcp:{call.session}/{call.agent}", f"mcp {call.session}/{call.agent}"),
            waits_kept_down=True,
        )
    except (Unreachable, Failed, NoAnswer) as error:
        _outcome(f"mcp {call.session}/{call.agent}", route, error)
        raise


def mcp_refusal(token: str | None, call: McpCall) -> str | None:
    """Why the server half refuses to serve `call` by `token`, or None to go on. In
    `server` mode Unreachable after MCP_RETRY_FOR, or Failed, for a server that cannot say."""
    if mode() == INPROCESS:
        from lado import agent_api

        return agent_api.mcp_refusal(token, call)
    try:
        said = _mcp_call("GET", "/mcp/tools", None, token, call)
    except Failed as failed:
        if failed.status == 401:
            return failed.error
        raise
    _tools_said(token, call, said)
    return None


def _tools_said(token: str | None, call: McpCall, said: dict) -> str:
    """Keep what `GET /mcp/tools` said: the tool set for the first `mcp_tool_set` after the
    start, the agent's folders for its files (`mcp_call`)."""
    tools = _tool_sets[(token, call)] = str(said.get("tool_set"))
    folders = said.get("folders")
    if isinstance(folders, dict):
        _folders[(token, call)] = folders
    return tools


def mcp_tool_set(token: str | None, call: McpCall) -> str:
    """The tool set of `call`'s agent (lado.agent_api.tool_set), the cache key's part
    (lado.mcp_stdio.cache_key); Refused for a refused token."""
    if mode() == INPROCESS:
        from lado import agent_api

        return agent_api.mcp_tool_set(token, call)
    if (known := _tool_sets.pop((token, call), None)) is not None:
        return known
    _ask_tools(token, call)
    return _tool_sets.pop((token, call))


def _ask_tools(token: str | None, call: McpCall) -> None:
    """`GET /mcp/tools` again, kept by `_tools_said`; Refused for a refused token."""
    try:
        said = _mcp_call("GET", "/mcp/tools", None, token, call)
    except Failed as failed:
        if failed.status == 401:
            raise Refused(failed.error) from None
        raise
    _tools_said(token, call, said)


# The agent's folders `GET /mcp/tools` gave in `server` mode (`cwd`, `temp`, `home`), for the
# file of a write_artifact call; kept for the process, as a launch keeps its folders.
_folders: dict[tuple[str | None, McpCall], dict] = {}


class CallFailed(Exception):
    """A tool call the server did not answer: its text is the JSON-RPC error the agent
    gets (NOT_MADE, `cut`'s)."""


def _folders_of(token: str | None, call: McpCall) -> dict | None:
    """The agent's folders; None when the server knows none (no agent row, a database of
    another schema), where the tool says why."""
    if mode() == INPROCESS:
        from lado import agent_api

        return agent_api.mcp_folders(token, call)
    if (known := _folders.get((token, call))) is not None:
        return known
    _ask_tools(token, call)
    _tool_sets.pop((token, call), None)
    return _folders.get((token, call))


def call_file(token: str | None, call: McpCall, request: dict) -> dict | None:
    """What the front sends of a write_artifact call's `file`, read on the agent's side by
    the rule of lado.artifacts: {"path": the resolved path, "data": its bytes in base64},
    or {"error": why it is refused}, which the server gives as the tool's error; None for
    any other call."""
    params = request.get("params")
    params = params if isinstance(params, dict) else {}
    arguments = params.get("arguments")
    if params.get("name") != "write_artifact" or not isinstance(arguments, dict):
        return None
    file = arguments.get("file")
    if not isinstance(file, str):
        return None  # the tool says what is wrong with it
    import base64  # only for a file: its import costs the front's start

    folders = _folders_of(token, call)
    if folders is None:  # the call goes all the same: the tool names the cause first
        return {"error": f"{file}: LADO knows no folders of yours"}
    try:
        path = own_file(file, folders["cwd"], folders.get("temp"), folders["home"])
        data = read_file(path, MAX_FILE)
    except FileRefused as refused:
        return {"error": str(refused)}
    return {"path": str(path), "data": base64.b64encode(data).decode()}


def mcp_call(token: str | None, call: McpCall, request: dict, initialize: dict | None) -> dict:
    """The JSON-RPC message LADO's MCP SDK answers the client's `tools/call` `request` (of a
    tool in SERVER_TOOLS, or any other name, which the SDK refuses) with, a handshake
    client's `initialize` params with it; the file of
    a write_artifact call read here (`call_file`), and for a tool of ENVIRONMENT_TOOLS this
    process's environment. Refused for a refused token. In `server`
    mode one request of its own id (`Lado-Call-Id`, the same in each attempt) to `lado
    server`, which makes the call: tried again while the server is unreachable for
    MCP_RETRY_FOR at most, each attempt waiting TOOL_ANSWER_WITHIN for the answer; then
    CallFailed with NOT_MADE when no attempt's request was written whole, else with `cut`'s
    text. A long call (LONG_TOOLS) the server answers with its operation is polled to its
    result (`_polled`). Failed, logged, for the server's refusal or failure."""
    began = time.monotonic()
    try:
        file = call_file(token, call, request)
    except (Unreachable, NoAnswer):  # no folders: nothing of the call went out
        raise CallFailed(NOT_MADE) from None
    call_id = secrets.token_hex(16)
    tool = request["params"]["name"]
    environ = dict(os.environ) if tool in ENVIRONMENT_TOOLS else None
    if mode() == INPROCESS:
        from lado import agent_api

        return agent_api.mcp_call(token, call, call_id, request, initialize, file, environ=environ)
    body = {"request": request, "initialize": initialize, "file": file}
    if environ is not None:
        body["environ"] = environ
    who = f"mcp {call.session}/{call.agent}"
    retry_until = time.monotonic() + MCP_RETRY_FOR
    delivered, delay = False, FIRST_DELAY
    while True:
        try:
            said = _request(
                "POST", "/mcp/call", body, TOOL_ANSWER_WITHIN, token, _who(call), None, call_id
            )
        except NoAnswer as error:
            _outcome(who, "/mcp/call", error)
            raise CallFailed(cut(NO_ANSWER, tool)) from None
        except Failed as failed:
            _outcome(who, "/mcp/call", failed)
            if failed.status == 401:
                raise Refused(failed.error) from None
            raise
        except Unreachable as unreachable:
            delivered = delivered or isinstance(unreachable, Delivered)
            unreachable = _not_listening(unreachable, (f"mcp:{call.session}/{call.agent}", who))
            if isinstance(unreachable, NoServer) or time.monotonic() + delay > retry_until:
                _outcome(who, "/mcp/call", unreachable)
                raise CallFailed(cut(WENT_AWAY, tool) if delivered else NOT_MADE) from None
            time.sleep(delay)
            delay = min(delay * 2, LAST_DELAY)
            continue
        if "message" not in said and "operation" in said:
            said = _polled(token, call, call_id, tool, began)
        message = said.get("message")
        if not isinstance(message, dict):
            raise Failed(200, "no message")
        return message


def _polled(token: str | None, call: McpCall, call_id: str, tool: str, began: float) -> dict:
    """The server's answer to the long call `call_id` of `tool` that began at `began`
    (time.monotonic), polled (`POST /mcp/operation`) with waits of OPERATION_POLL at most
    until its result or the tool's deadline; one with no answer in its wait is polled
    again. Unreachable, tried again as a call is for MCP_RETRY_FOR. CallFailed with `cut`'s
    text when the deadline passed (STILL_RUNNING), the server restarted during the call
    (RESTARTED), no longer knows it (UNKNOWN_OPERATION) or went away (WENT_AWAY); each a
    line in hooks.log. Failed, logged, for another refusal or failure."""
    who = f"mcp {call.session}/{call.agent}"
    route = "/mcp/operation"
    deadline = began + _deadline(tool)
    away_until, delay = None, FIRST_DELAY
    while True:
        left = deadline - time.monotonic()
        if left <= NO_TIME:
            _log(f"{who}: agent-api {route}: still running after {_deadline(tool):g} s")
            raise CallFailed(cut(STILL_RUNNING, tool))
        try:
            said = _request(
                "POST", route, None, min(OPERATION_POLL, left), token, _who(call), None, call_id
            )
        except NoAnswer:
            continue  # the server is slow to say it still runs: the deadline decides
        except Failed as failed:
            _outcome(who, route, failed)
            if failed.status == 401:
                raise Refused(failed.error) from None
            if failed.status == 409 and failed.error == RESTARTED_ERROR:
                raise CallFailed(cut(RESTARTED, tool)) from None
            if failed.status == 404 and failed.error == UNKNOWN_ERROR:
                raise CallFailed(cut(UNKNOWN_OPERATION, tool)) from None
            raise
        except Unreachable as unreachable:
            unreachable = _not_listening(unreachable, (f"mcp:{call.session}/{call.agent}", who))
            now = time.monotonic()
            away_until = away_until or now + MCP_RETRY_FOR
            if isinstance(unreachable, NoServer) or now + delay > min(away_until, deadline):
                _outcome(who, route, unreachable)
                raise CallFailed(cut(WENT_AWAY, tool)) from None
            time.sleep(delay)
            delay = min(delay * 2, LAST_DELAY)
            continue
        away_until, delay = None, FIRST_DELAY
        if "message" in said or "operation" not in said:
            return said


def mcp_answer(
    token: str | None, call: McpCall, request: dict, initialize: dict | None
) -> list[dict]:
    """The messages LADO's MCP SDK sends for the client's `request` but a tool call (the
    housekeeping, HOUSEKEEPING, or any other), a handshake client's `initialize` params with
    it; Refused for a refused
    token. In `server` mode the server's SDK answers; Unreachable, Failed or NoAnswer as the
    front's other calls."""
    if mode() == INPROCESS:
        from lado import agent_api

        return agent_api.mcp_answer(token, call, request, initialize)
    body = {"request": request, "initialize": initialize}
    try:
        said = _mcp_call("POST", "/mcp/answer", body, token, call)
    except Failed as failed:
        if failed.status == 401:
            raise Refused(failed.error) from None
        raise
    messages = said.get("messages")
    if not isinstance(messages, list) or not all(isinstance(m, dict) for m in messages):
        raise Failed(200, "no messages")
    return messages


def mcp_ready(token: str | None, call: McpCall) -> None:
    """Record that `call`'s launch listed LADO's tools."""
    if mode() == INPROCESS:
        from lado import agent_api

        agent_api.mcp_ready(token, call)
        return
    _mcp_call("POST", "/mcp/ready", {}, token, call)
