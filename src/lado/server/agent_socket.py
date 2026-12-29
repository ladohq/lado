"""The Agent API's entry in `lado server`: a Unix socket of its own beside the UI's port.

The socket is `/tmp/lado-<uid>/api-<h>.sock` (`socket_path`), one per LADO_HOME, its
parent always /tmp: never the starter's TMPDIR, never resolved, so its length is the same on
every machine. The folder `lado-<uid>` passes the check the agents' temporary folders get
(lado.providers.base.own_folder); the socket is 600 in it.

`Entry` is one listener and its socket file: the standard library's threading Unix-socket
server, a thread per connection and no lock or pool shared by connections, so one session's
slow or stuck connection never holds up another's.

The routes: the hook's `POST /hook/event` and `POST /hook/done`, the front of `lado mcp`'s
`GET /mcp/tools`, `POST /mcp/answer`, `POST /mcp/call`, `POST /mcp/operation` and `POST
/mcp/ready`, and `POST /errors`, a client's unexpected error for this server's error journal
(lado.telemetry.record_client). A hook event is processed once per launch and
`Lado-Event-Id`, a tool call once per launch and `Lado-Call-Id`: a repeat gets the answer
kept with it, and one that comes while it is processed waits for it within its own
`Lado-Wait` (`_once`). A long call runs on a thread of its own and answers 202 with its id
when not done within 2 s; `POST /mcp/operation` polls it (`_mcp_operation`).

The server opens the entry before the UI's port (lado.server.run.serve), tells it it is
stopping at the start of its shutdown (`Entry.stopping`: 503 to every request from then on)
and closes it at its end.

`Entry.listen_tcp` opens a TCP listener beside the socket, on loopback or a private IPv4
address only, with the same handler and stopping; no path of LADO calls it, only the tests'
container backend, whose agent cannot reach a socket on the host (docs/design/agent-api.md).
"""

import base64
import hashlib
import http.server
import ipaddress
import json
import math
import os
import re
import secrets
import shutil
import socketserver
import sqlite3
import sys
import threading
import time
import traceback
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from lado import agent_api, agent_client, agent_queue, agent_token, error_lines, state, telemetry
from lado.agent_client import Answer, HookCall, McpCall
from lado.providers.base import QUEUES, UnsafeTempDir, own_folder, queue_folder

__all__ = ["Entry", "UnsafeTempDir", "socket_path"]

PARENT = "/tmp"
MAX_BODY = 8 * 1024 * 1024  # bytes of a request's body, above any hook payload LADO has seen
# Of a tool call's (`/mcp/call`), which may carry an artifact's file in base64.
CALL_MAX_BODY = (agent_client.MAX_FILE + 2) // 3 * 4 + 1024 * 1024
READ_TIMEOUT = 60  # seconds a connection may take to send a request
CHECK_EVERY = 2.0  # seconds between two checks of the socket (`watch`)
# Headers' numbers, digits only and few enough that int() and float() take them and stay
# finite: more digits are a version not served, a body over the cap, an age refused.
_NUMBER = re.compile(r"[0-9]+")
_VERSION = re.compile(r"[0-9]{1,9}")
_SECONDS = re.compile(r"[0-9]{1,9}(?:\.[0-9]{1,9})?")
# lado.hook_entry's event id, agent_client.mcp_call's call id: the same in each attempt.
_EVENT_ID = re.compile(r"[0-9a-f]{32}")
# Of a hook's `Lado-Wait`, what the server keeps for its answer to reach the client before
# the client's timeout: each wait of the server half ends this much earlier.
WAIT_MARGIN = 0.25


# A value of the headers that name the agent a request acts for (agent_client.IDENTITY),
# percent-encoded UTF-8: any character of a folder's name passes.
_ENCODED = re.compile(r"(?:[A-Za-z0-9._~-]|%[0-9A-Fa-f]{2})*")


def _entry_of(where: str) -> str:
    """The entry of one process whose refusal a route's is (agent_token.refusal's `where`):
    `hook` for a hook's, `mcp` for the front of `lado mcp`'s, else the Agent API's own."""
    if where.startswith("/hook/"):
        return "hook"
    if where.startswith("/mcp/"):
        return "mcp"
    return "agent-api"


def _length(text: str) -> int | None:
    """A `Content-Length`'s bytes; None when it is not a number, over every route's cap
    when it has more digits than any length within one."""
    text = text.strip()
    if not _NUMBER.fullmatch(text):
        return None
    return int(text) if len(text) <= 18 else 10**18


def _no_constant(name: str):
    raise ValueError(f"{name} is not JSON")


def socket_path(home: Path, uid: int, parent: str = PARENT) -> Path:
    """The Agent API's socket of the LADO_HOME `home` for the user `uid`, under `parent`
    (/tmp; another only in tests), as computed: never resolved."""
    digest = hashlib.sha256(str(Path(home).resolve()).encode()).hexdigest()[:12]
    return Path(parent) / f"lado-{uid}" / f"api-{digest}.sock"


def served() -> list[int]:
    """The versions of the Agent API this server serves: its own and the one before it."""
    return [v for v in (agent_client.API_VERSION, agent_client.API_VERSION - 1) if v > 0]


class _Refused(Exception):
    """A request answered with `status` and `body` instead of its route's call."""

    def __init__(self, status: int, error: str, **more):
        super().__init__(error)
        self.status, self.body = status, {"error": error, **more}


class ClientFailure(Exception):
    """The client's failure to print a hook's answer, by the text it sent."""


def _bad(field: str, why: str) -> _Refused:
    return _Refused(400, f"{field}: {why}")


# The checks of a body's fields: each takes the field's name and its value.


def _text(field: str, value: object) -> None:
    if not isinstance(value, str):
        raise _bad(field, "not a string")


def _text_or_null(field: str, value: object) -> None:
    if value is not None and not isinstance(value, str):
        raise _bad(field, "not a string or null")


def _list_of_texts(field: str, value: object) -> None:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        raise _bad(field, "not a list of strings")


def _texts(field: str, value: object) -> None:
    if not isinstance(value, dict) or not all(isinstance(v, str) for v in value.values()):
        raise _bad(field, "not an object of strings")


def _main(field: str, value: object) -> None:
    if value is None:
        return
    if not (isinstance(value, list) and len(value) == 2 and isinstance(value[0], str)):
        raise _bad(field, "not null or a branch and its commit")
    _text_or_null(field, value[1])


@dataclass(frozen=True)
class _Optional:
    """A field's check, for a field a client may leave out (one of the version before)."""

    check: Callable[[str, object], None]


def _fields(body: dict, shape: dict, prefix: str = "") -> None:
    """`body` has exactly the fields of `shape`, but the `_Optional` ones it leaves out,
    each passing its check."""
    for name in body:
        if name not in shape:
            raise _bad(f"{prefix}{name}", "unknown field")
    for name, check in shape.items():
        if isinstance(check, _Optional):
            if name not in body:
                continue
            check = check.check
        if name not in body:
            raise _bad(f"{prefix}{name}", "missing")
        check(f"{prefix}{name}", body[name])


_FINGERPRINT = {  # lado.fingerprint.take's shape
    "head": _text_or_null,
    "branch": _text_or_null,
    "main": _main,
    "refs": _texts,
    "files": _texts,
}


def _snapshot(field: str, value: object) -> None:
    if value is None:
        return
    if isinstance(value, dict) and list(value) == ["failed"]:
        _text(f"{field}.failed", value["failed"])
    elif isinstance(value, dict) and list(value) == ["fingerprint"]:
        if not isinstance(value["fingerprint"], dict):
            raise _bad(f"{field}.fingerprint", "not an object")
        _fields(value["fingerprint"], _FINGERPRINT, f"{field}.fingerprint.")
    else:
        raise _bad(field, "not null, a fingerprint or a failure")


def _answered(field: str, value: object) -> None:
    if value is None:
        return
    if not isinstance(value, dict):
        raise _bad(field, "not null or an object")
    _fields(value, {"provider": _text, "where": _text}, f"{field}.")


@dataclass(frozen=True)
class _Request:
    """What a hook's headers say: its age (`Lado-Age`), when its answer must be on the way
    (time.monotonic: its arrival plus `Lado-Wait` less WAIT_MARGIN) and its event's id
    (`Lado-Event-Id`, "" where none is required)."""

    age: float
    wait_until: float
    event_id: str


def _hook_call(
    claims: tuple[str, str, str], native: str, payload: str, request: _Request, snapshot
):
    session, agent, instance = claims
    began, started = time.monotonic() - request.age, time.time() - request.age
    return HookCall(
        native,
        session,
        agent,
        instance,
        payload,
        began,
        started,
        snapshot,
        event_id=request.event_id,
        wait_until=request.wait_until,
    )


class _Running(_Refused):
    """No refusal: a long call (agent_client.LONG_TOOLS) still under way when its answer is
    due, answered 202 with its operation's id, the call's own."""

    def __init__(self, call_id: str):
        Exception.__init__(self, call_id)
        self.status, self.body = 202, {"operation": call_id}


class _Flight:
    """An event being processed: its answer once there, `done` set then (or when it failed,
    the answer left None and, for a long call's, its error kept)."""

    def __init__(self):
        self.done = threading.Event()
        self.answer: dict | None = None
        self.error: BaseException | None = None


# The events being processed, by launch and id: a repeat waits on its own event's flight,
# never on anything shared. The lock is held for the dict's lookup and update only.
_in_flight: dict[tuple[str, str, str, str], _Flight] = {}
_flights = threading.Lock()


def _hook_event(token: str, claims, body: dict, request: _Request) -> dict:
    call = _hook_call(claims, body["native"], body["payload"], request, body["snapshot"])
    return _process(token, call, request.wait_until)


def _flight(key: tuple) -> tuple[_Flight, bool]:
    """The flight of `key`, and whether it is new: the caller's to make, else another's."""
    with _flights:
        flight = _in_flight.get(key)
        if flight is not None:
            return flight, False
        flight = _in_flight[key] = _Flight()
        return flight, True


def _once(key: tuple, wait_until: float, in_progress: str, work: Callable[[], dict]) -> dict:
    """`work`'s answer, while no other request of `key` is under way: a repeat that comes
    meanwhile waits for the first's answer until `wait_until` (time.monotonic), then is
    told 503 `in_progress` to try again."""
    flight, mine = _flight(key)
    if not mine:
        flight.done.wait(max(0.0, wait_until - time.monotonic()))
        if flight.answer is None:
            raise _Refused(503, in_progress)
        return flight.answer
    try:
        flight.answer = work()
        return flight.answer
    finally:
        flight.done.set()
        with _flights:
            del _in_flight[key]


def _in_background(key: tuple, answer_by: float, work: Callable[[], dict], claims) -> dict:
    """`work`'s answer when it is done by `answer_by` (time.monotonic), made once per `key`
    on a daemon thread of its own (`_fly`), which keeps its answer whether or not anyone
    waits; _Running while it runs. A repeat that comes meanwhile waits on the same flight.
    The work's refusal is raised; its own error, journaled by its thread, is 500."""
    flight, mine = _flight(key)
    if mine:
        name = f"lado-operation-{key[-1][:8]}"
        threading.Thread(
            target=_fly, args=(key, flight, work, claims), name=name, daemon=True
        ).start()
    answer = _landed(flight, answer_by, key[-1])
    if answer is None:
        raise _Refused(500, "internal error")
    return answer


def _fly(key: tuple, flight: _Flight, work: Callable[[], dict], claims) -> None:
    """Make a long call's `work` for its flight: its answer, or its error kept, its own
    journaled as the route's would be (`_Handler._serve`); the flight then ends."""
    where = "/mcp/call"
    try:
        flight.answer = work()
    except _Refused as refused:
        flight.error = refused
    except state.SchemaError as error:
        _schema_line(f"agent-api {where} {claims[0]}/{claims[1]}", error)
        flight.error = _Refused(409, str(error))
    except BaseException as error:
        flight.error = error
        print(f"lado: the Agent API's {where} failed:", file=sys.stderr, flush=True)
        traceback.print_exception(error, file=sys.stderr)
        telemetry.record(f"agent-api:{where}", error, None, claims[0], claims[1])
    finally:
        flight.done.set()
        with _flights:
            del _in_flight[key]


def _landed(flight: _Flight, until: float, call_id: str) -> dict | None:
    """The answer of a long call's `flight` once it is done, waited for until `until`
    (time.monotonic); its refusal raised; None when it failed with an error of its own.
    _Running while it runs."""
    flight.done.wait(max(0.0, until - time.monotonic()))
    if not flight.done.is_set():
        raise _Running(call_id)
    if flight.answer is None and isinstance(flight.error, _Refused):
        raise flight.error
    return flight.answer


def _process(token: str, call: HookCall, wait_until: float, queued: bool = False) -> dict:
    """Each event of a launch is processed once, live or from its queue (`queued`): a repeat
    of its id gets the answer kept with it (lado.state.store_request, 24 h), and one that
    comes while it is processed waits for its answer until `wait_until` (time.monotonic),
    then is told 503 to try again."""
    key = (call.session, call.agent, call.instance, call.event_id)

    def work() -> dict:
        try:
            stored = state.stored_request(*key, state.HOOK_REQUEST)
        except state.SchemaError as exc:
            # LADO upgraded under the running session: nothing read, an empty answer.
            _schema_line(f"{call.native} {call.session}/{call.agent}", exc)
            return agent_api.answer_body(None)
        except sqlite3.Error as exc:  # e.g. busy past SQLite's wait: nothing read, nothing done
            telemetry.record("server:agent-api", exc, None, call.session, call.agent)
            raise _Refused(503, "event not processed") from None
        try:
            if stored is not None:
                return json.loads(stored)
            answer = agent_api.hook_event(token, call, in_server=True, queued=queued)
            return agent_api.answer_body(answer)
        except agent_api.NotProcessed:  # journaled; the client tries again, then queues it
            raise _Refused(503, "event not processed") from None

    return _once(key, wait_until, "event in progress", work)


def _schema_line(who: str, exc: Exception) -> None:
    """The hooks.log line of a database of another schema: never journaled, as it says why
    (lado.state.SchemaError)."""
    agent_token._log(f"{who}: {exc}")


def _hook_done(token: str, claims, body: dict, request: _Request) -> dict:
    call = _hook_call(claims, body["native"], "", request, None)
    _done(token, call, body)
    return {}


def _done(token: str, call: HookCall, body: dict) -> None:
    """The confirmation of `call`'s print, `/hook/done`'s `body`: the messages are the ids
    the answer kept under the event's id carried (none for an answer kept before them:
    agent_api.hook_done marks by the hook's start then)."""
    said = body["answer"]
    answer = None
    if said:
        answer = Answer("", said["provider"], said["where"], _kept_ids(call))
    failure = ClientFailure(body["failure"]) if body["failure"] is not None else None
    agent_api.hook_done(token, call, answer, failure)


def _kept_ids(call: HookCall) -> tuple[int, ...]:
    """The ids of the messages the answer kept for `call`'s event carried; () for none."""
    key = (call.session, call.agent, call.instance, call.event_id)
    try:
        stored = state.stored_request(*key, state.HOOK_REQUEST)
    except state.SchemaError:
        return ()  # agent_api.hook_done says it
    except sqlite3.Error as exc:  # busy: the client queues the confirmation
        telemetry.record("server:agent-api", exc, None, call.session, call.agent)
        raise _Refused(503, "event not processed") from None
    answer = (json.loads(stored) if stored else {}).get("answer") or {}
    return tuple(m for m in answer.get("messages") or () if isinstance(m, int))


def _mcp_tools(token: str, claims, body: None, request: None) -> dict:
    """The agent's tool set, and the folders a file of its write_artifact may come from,
    which the front reads on the agent's side (agent_client.call_file)."""
    call = McpCall(*claims)
    try:
        tools = agent_api.mcp_tool_set(token, call)
        return {"tool_set": tools, "folders": agent_api.mcp_folders(token, call)}
    except agent_client.Refused as refused:  # the launch changed since the entry's check
        raise _Refused(401, str(refused)) from None


def _request_but_call(field: str, value: object) -> None:
    """A JSON-RPC request but a tool call (the MCP protocol's housekeeping, agent_client.
    HOUSEKEEPING, or any other method, which the SDK answers or refuses), with an id the
    SDK can answer under; the SDK checks the rest."""
    if not isinstance(value, dict):
        raise _bad(field, "not an object")
    id = value.get("id")
    if isinstance(id, bool) or not isinstance(id, (int, str)):
        raise _bad(field, "not a request with an id")
    method = value.get("method")
    if not isinstance(method, str):
        raise _bad(field, "not a request with a method")
    if method == "tools/call":
        raise _bad(field, "tools/call is a tool call: /mcp/call")


def _object_or_null(field: str, value: object) -> None:
    if value is not None and not isinstance(value, dict):
        raise _bad(field, "not an object or null")


def _mcp_answer(token: str, claims, body: dict, request: None) -> dict:
    """The SDK's messages for the front's request (agent_api.mcp_answer)."""
    try:
        messages = agent_api.mcp_answer(
            token, McpCall(*claims), body["request"], body["initialize"]
        )
    except agent_client.Refused as refused:  # the launch changed since the entry's check
        raise _Refused(401, str(refused)) from None
    except agent_api.Unreadable:  # the SDK's check of the message; any other error is 500
        raise _bad("request", "not a request the SDK reads") from None
    return {"messages": messages}


def _tool_call(field: str, value: object) -> None:
    """A JSON-RPC `tools/call` of a tool by its name (agent_client.SERVER_TOOLS, or any
    other, which the SDK refuses), with an id the SDK can answer under;
    the SDK checks the rest."""
    if not isinstance(value, dict):
        raise _bad(field, "not an object")
    id = value.get("id")
    if isinstance(id, bool) or not isinstance(id, (int, str)):
        raise _bad(field, "not a request with an id")
    if value.get("method") != "tools/call":
        raise _bad(field, f"{value.get('method')} is not a tool call")
    params = value.get("params")
    name = params.get("name") if isinstance(params, dict) else None
    if not isinstance(name, str):
        raise _bad(field, "not a call with a tool's name")


def _call_file(field: str, value: object) -> None:
    """None, a file the agent's side read ({"path": absolute, "data": base64}), or why it
    refused it ({"error": text})."""
    if value is None:
        return
    if isinstance(value, dict) and list(value) == ["error"]:
        _text(f"{field}.error", value["error"])
        return
    if not isinstance(value, dict):
        raise _bad(field, "not null or a file")
    _fields(value, {"path": _text, "data": _text}, f"{field}.")
    if not os.path.isabs(value["path"]):
        raise _bad(f"{field}.path", "not an absolute path")
    try:
        base64.b64decode(value["data"], validate=True)
    except ValueError:
        raise _bad(f"{field}.data", "not base64") from None


def _environ(field: str, value: object) -> None:
    """The front's environment, sent with a call of agent_client.ENVIRONMENT_TOOLS."""
    if value is not None and (
        not isinstance(value, dict) or not all(isinstance(v, str) for v in value.values())
    ):
        raise _bad(field, "not null or an object of strings")


def _mcp_call(token: str, claims, body: dict, request: _Request) -> dict:
    """The SDK's answer to the front's tool call (agent_api.mcp_call), made once per launch
    and `Lado-Call-Id`: a repeat that comes while it is made waits for its answer within its
    own `Lado-Wait`, then 503 `call in progress`; one whose id could not be read or recorded
    is 503 `call not made`. The front's `environ`, when sent, is the call's alone: kept in
    no row, log or journal.

    A call of a long tool (agent_client.LONG_TOOLS) is made on a thread of its own
    (`_in_background`): its answer when done within LONG_ANSWER_WITHIN, else 202 with the
    call's id as its operation's, which the front polls (`_mcp_operation`). It carries the
    agent's queue only when done in that time: a later answer may never be polled."""
    key = (*claims, "call", request.event_id)
    long = body["request"]["params"]["name"] in agent_client.LONG_TOOLS
    until = request.wait_until
    if long:
        until = min(until, time.monotonic() + agent_client.LONG_ANSWER_WITHIN)

    def work() -> dict:
        try:
            message = agent_api.mcp_call(
                token,
                McpCall(*claims),
                request.event_id,
                body["request"],
                body["initialize"],
                body["file"],
                until,
                body.get("environ"),
            )
        except agent_client.Refused as refused:  # the launch changed since the entry's check
            raise _Refused(401, str(refused)) from None
        except agent_api.Unreadable:  # the SDK's check of the message; any other error is 500
            raise _bad("request", "not a request the SDK reads") from None
        except agent_api.NotMade:
            raise _Refused(503, "call not made") from None
        return {"message": message}

    if long:
        return _in_background(key, until, work, claims)
    return _once(key, request.wait_until, agent_client.IN_PROGRESS, work)


def _mcp_operation(token: str, claims, body: None, request: _Request) -> dict:
    """A poll of the long call `Lado-Call-Id` of the launch: its answer as the call would
    have given it, waited for within `Lado-Wait` while this server makes it, else 202 with
    its id; kept, for KEEP_OPERATION after it ended (agent_api.operation); 409 `restarted`
    for a call started by a server that died; 404 `unknown operation` for an id the launch
    has no call of (another launch's too), or one answered too long ago; 503 `operation not
    read` when its row could not be read. Kind tool only: a hook event's id is no
    operation."""
    key = (*claims, "call", request.event_id)
    with _flights:
        flight = _in_flight.get(key)
    if flight is not None:
        landed = _landed(flight, request.wait_until, key[-1])
        if landed is not None:
            return landed  # else it failed: its kept failure is in its row
    try:
        said, answer = agent_api.operation(McpCall(*claims), request.event_id)
    except agent_api.NotMade:
        raise _Refused(503, "operation not read") from None
    if said == state.ANSWERED:
        return {"message": answer}
    if said == agent_api.RUNNING:
        with _flights:
            if key in _in_flight:  # its call began meanwhile
                raise _Running(key[-1])
        raise _Refused(409, agent_client.RESTARTED_ERROR)
    raise _Refused(404, agent_client.UNKNOWN_ERROR)


def _mcp_ready(token: str, claims, body: dict, request: None) -> dict:
    agent_api.mcp_ready(token, McpCall(*claims))
    return {}


def _errors(token: str, claims, body: dict, request: None) -> dict:
    """A client's unexpected error (lado.agent_client.report_error), in this server's error
    journal with the session and the agent of its token."""
    session, agent, _ = claims
    telemetry.record_client(body, session, agent)
    return {}


# The shapes of lado.error_lines.scrub's fields: a client's report takes the form of LADO's
# own errors in the journal. None of it goes to the usage statistics
# (lado.telemetry.record_client): a word of a type name's shape could still be a secret.
_TYPE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")
_FRAME = re.compile(
    r"lado/(?:[A-Za-z0-9_]+/)*[A-Za-z0-9_]+\.py:(?:[A-Za-z_][A-Za-z0-9_]*|<[a-z]+>):[0-9]{1,9}"
)
_FINGERPRINT_HEX = re.compile(r"[0-9a-f]{16}")
_PROVIDER = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
# The client's places (lado.agent_client.report_error): a hook's native event, the front's.
_WHERE = re.compile(r"hook:[A-Za-z][A-Za-z0-9_.]{0,39}|mcp:cache|mcp:stdio")
_VERSION_TEXT = re.compile(r"[0-9]{1,4}(?:\.[0-9]{1,6}){1,3}[a-z0-9.+]{0,30}")  # lado.__version__
_CHAIN_MAX = 3  # error_lines.scrub's causes
_STACK_MAX = agent_client.STACK_MAX  # frames of a stack: the client sends its last ones
_NAME_MAX = 200  # characters of a type's name


def _type_name(field: str, value: object) -> None:
    _text(field, value)
    if len(value) > _NAME_MAX or not _TYPE_NAME.fullmatch(value):
        raise _bad(field, "not a type's name")


def _chain(field: str, value: object) -> None:
    _list_of_texts(field, value)
    if len(value) > _CHAIN_MAX or not all(
        len(v) <= _NAME_MAX and _TYPE_NAME.fullmatch(v) for v in value
    ):
        raise _bad(field, "not a list of types' names")


def _stack(field: str, value: object) -> None:
    _list_of_texts(field, value)
    if len(value) > _STACK_MAX or not all(
        v == error_lines.EXTERNAL or _FRAME.fullmatch(v) for v in value
    ):
        raise _bad(field, "not LADO's frames")


def _fingerprint_hex(field: str, value: object) -> None:
    _text(field, value)
    if not _FINGERPRINT_HEX.fullmatch(value):
        raise _bad(field, "not 16 hex digits")


def _version(field: str, value: object) -> None:
    _text(field, value)
    if not _VERSION_TEXT.fullmatch(value):
        raise _bad(field, "not a version")


def _where(field: str, value: object) -> None:
    """A place of the client: `hook:<the CLI's event>`, `mcp:cache`, `mcp:stdio`."""
    _text(field, value)
    if not _WHERE.fullmatch(value):
        raise _bad(field, "not a place of the client")


def _provider(field: str, value: object) -> None:
    _text_or_null(field, value)
    if value is not None and not _PROVIDER.fullmatch(value):
        raise _bad(field, "not a provider's name")


# A client's error as lado.error_lines.scrub forms it, with its text, trace and version; its
# text and trace stay in this machine's journal.
_ERROR = {
    "where": _where,
    "lado": _version,
    "type": _type_name,
    "message": _text,
    "traceback": _text,
    "chain": _chain,
    "stack": _stack,
    "fingerprint": _fingerprint_hex,
    "provider": _provider,
}


@dataclass(frozen=True)
class _Route:
    call: Callable[[str, tuple[str, str, str], dict | None, _Request | None], dict]
    body: dict | None  # the body's fields and their checks (`_fields`); None: no body
    hook: bool = False  # a hook's: `Lado-Age` and `Lado-Wait` are required
    event_id: bool = False  # `Lado-Event-Id` is required
    call_id: bool = False  # a tool call's: `Lado-Call-Id` and `Lado-Wait` are required
    max_body: int = MAX_BODY  # bytes of its body


_ROUTES = {
    ("POST", "/hook/event"): _Route(
        _hook_event,
        {"native": _text, "payload": _text, "snapshot": _snapshot},
        hook=True,
        event_id=True,
    ),
    ("POST", "/hook/done"): _Route(
        _hook_done,
        {"native": _text, "answer": _answered, "failure": _text_or_null},
        hook=True,
        event_id=True,
    ),
    ("GET", "/mcp/tools"): _Route(_mcp_tools, None),
    ("POST", "/mcp/ready"): _Route(_mcp_ready, {}),
    ("POST", "/mcp/answer"): _Route(
        _mcp_answer, {"request": _request_but_call, "initialize": _object_or_null}
    ),
    ("POST", "/mcp/call"): _Route(
        _mcp_call,
        {
            "request": _tool_call,
            "initialize": _object_or_null,
            "file": _call_file,
            "environ": _Optional(_environ),
        },
        call_id=True,
        max_body=CALL_MAX_BODY,
    ),
    ("POST", "/mcp/operation"): _Route(_mcp_operation, None, call_id=True),
    ("POST", "/errors"): _Route(_errors, _ERROR),
}


class _Handler(http.server.BaseHTTPRequestHandler):
    """One connection of the Agent API, in a thread of its own."""

    protocol_version = "HTTP/1.1"
    timeout = READ_TIMEOUT  # a client that stops sending frees its thread then

    def handle_one_request(self) -> None:
        try:
            self.raw_requestline = self.rfile.readline(65537)
            if len(self.raw_requestline) > 65536:
                self.send_error(414)
                return
            if not self.raw_requestline:
                self.close_connection = True
                return
            if not self.parse_request():
                return
            self._arrived = time.monotonic()  # a hook's Lado-Wait counts from here
            self._body_read = False
            self._cap = MAX_BODY  # its route's (`_serve`)
            if self.server.stopping.is_set():  # before any check: no state is read now
                self._skip_body()
                self._answer(503, {"error": agent_client.STOPPING})
                self.wfile.flush()
                return
            try:
                self._answer(200, self._serve())
            except _Refused as refused:
                self._skip_body()
                self._answer(refused.status, refused.body)
            self.wfile.flush()
        except (TimeoutError, BrokenPipeError, ConnectionResetError):
            # A client that stopped sending or went away (a hook its CLI killed): nobody to
            # answer, nothing to log.
            self.close_connection = True

    def _serve(self) -> dict:
        """The answer of the request's route, its checks first in this order: the route, the
        version, the token without and with its key, the agent the request names, the
        length, the body, the launch. Only the route's call reads or writes LADO's state."""
        where = self.path
        route = _ROUTES.get((self.command, where))
        if route is None:
            raise _Refused(404, "not found")
        self._cap = route.max_body
        version = self.headers.get_all("Lado-Api-Version") or []
        if not (
            len(version) == 1 and _VERSION.fullmatch(version[0]) and int(version[0]) in served()
        ):
            if _entry_of(where) == "hook":
                self._mark_version_refused()
            raise _Refused(409, "unsupported version", versions=served())
        token = self._token(where)
        try:
            claims = agent_token.verify(token)
        except agent_token.Refused as refused:
            self._refuse_token(where, refused, token=token)
        self._named(where, claims)
        body = self._body(route)
        request = self._request(route) if route.hook or route.call_id else None
        if route.body is not None:
            _fields(body, route.body)
        try:
            self._current_launch(where, claims)
            until = request.wait_until if request else self._arrived + _QUEUE_WAIT
            _read_before(claims, until)
            return route.call(token, claims, body, request)
        except _Refused:
            raise
        except state.SchemaError as error:  # of any route: said, never journaled
            _schema_line(f"agent-api {where} {claims[0]}/{claims[1]}", error)
            raise _Refused(409, str(error)) from None
        except Exception as error:
            print(f"lado: the Agent API's {where} failed:", file=sys.stderr, flush=True)
            traceback.print_exc(file=sys.stderr)
            telemetry.record(f"agent-api:{where}", error, None, claims[0], claims[1])
            raise _Refused(500, "internal error") from None

    def _token(self, where: str) -> str:
        scheme, _, token = (self.headers.get("Authorization") or "").partition(" ")
        token = token.strip()
        if scheme.lower() != "bearer" or not token:
            agent_token._log(f"agent-api {where}: agent token refused: no agent token")
            raise _Refused(401, "no agent token")
        return token

    def _names(self) -> tuple[str, str, str]:
        """The session, agent and launch the request names (agent_client.IDENTITY)."""
        names = []
        for header in agent_client.IDENTITY:
            values = self.headers.get_all(header) or []
            if len(values) != 1:
                raise _bad(header, "missing")
            if not _ENCODED.fullmatch(values[0]):
                raise _bad(header, "not percent-encoded UTF-8")
            try:
                names.append(urllib.parse.unquote(values[0], errors="strict"))
            except UnicodeDecodeError:
                raise _bad(header, "not percent-encoded UTF-8") from None
        session, agent, instance = names
        return session, agent, instance

    def _named(self, where: str, claims: tuple[str, str, str]) -> None:
        """The session, agent and launch the request acts for (`_names`), compared with the
        token's `claims` by the rule of one process (agent_token.matches): another is
        refused "another launch", logged and journaled under the request's names as one
        process does. Before any read of lado.db."""
        session, agent, instance = self._names()
        if not agent_token.matches(claims, session, agent, instance):
            refused = agent_token.Refused("another launch")
            why = agent_token.refused(_entry_of(where), session, agent, refused)
            raise _Refused(401, why)

    def _refuse_token(self, where: str, refused: Exception, claims=(None, None), token=None):
        """Refuse the request 401 for its token, logged and journaled. A hook's `token` whose
        launch's key is gone (agent_token.key_gone, by the launch the request names) marks
        that launch (agent_api.mark_refused), journaled under its names when marked now and
        not again once marked."""
        reason = str(refused)
        agent_token._log(f"agent-api {where}: agent token refused: {agent_token.explained(reason)}")
        marked = None
        if token is not None and _entry_of(where) == "hook":
            try:
                names = self._names()
            except _Refused:
                names = None
            if names and agent_token.key_gone(reason, token, names[0], names[1]):
                from lado import runtime  # the server has it loaded

                marked = agent_api.mark_refused(*names, runtime.KEY_GONE, in_server=True)
                claims = names[:2] if marked else claims
        if marked is not False:
            telemetry.record("agent-api:token", refused, None, *claims)
        raise _Refused(401, reason)

    def _mark_version_refused(self) -> None:
        """A hook of a version not served whose token is valid and names the launch the
        request names marks that launch (agent_api.mark_refused), journaled once."""
        scheme, _, token = (self.headers.get("Authorization") or "").partition(" ")
        if scheme.lower() != "bearer":
            return
        try:
            claims = agent_token.verify(token.strip())
            names = self._names()
        except (agent_token.Refused, _Refused):
            return
        if not agent_token.matches(claims, *names):
            return
        from lado import runtime

        if agent_api.mark_refused(*claims, runtime.VERSION_REFUSED, in_server=True):
            refused = agent_token.Refused("unsupported version")
            telemetry.record("agent-api:version", refused, None, claims[0], claims[1])

    def _body(self, route: _Route) -> dict | None:
        """The request's JSON object, its length checked before a byte of it is read."""
        lengths = self.headers.get_all("Content-Length") or []
        chunked = "Transfer-Encoding" in self.headers
        if route.body is None:
            if chunked or any(length.strip() != "0" for length in lengths):
                raise _bad("body", "none expected")
            return None
        if chunked or len(lengths) != 1:
            raise _Refused(400, "Content-Length required")
        length = _length(lengths[0])
        if length is None:
            raise _bad("Content-Length", "not a number of bytes")
        if length > route.max_body:
            raise _Refused(413, f"body over {route.max_body} bytes")
        data = self.rfile.read(length)
        self._body_read = True
        if len(data) < length:
            raise TimeoutError  # the client closed it halfway: nobody to answer
        try:
            body = json.loads(data.decode(), parse_constant=_no_constant)
        except (ValueError, RecursionError):  # not UTF-8 too; arrays nested past the stack
            raise _bad("body", "not JSON") from None
        if not isinstance(body, dict):
            raise _bad("body", "not an object")
        return body

    def _skip_body(self) -> None:
        """Before a refusal, take a body the request declared and nothing read yet: a client
        writes it after its headers, and a connection closed before it came would fail that
        write before the client reads the answer. A body without a length within its route's
        cap is left: the answer goes out and the connection closes."""
        if self._body_read or "Transfer-Encoding" in self.headers:
            return
        lengths = self.headers.get_all("Content-Length") or []
        length = _length(lengths[0]) if len(lengths) == 1 else None
        if length is not None and length <= self._cap:
            self.rfile.read(length)  # discarded; a client that stops: READ_TIMEOUT
            self._body_read = True

    def _request(self, route: _Route) -> _Request:
        """A hook's headers: `Lado-Age`, the seconds since the hook started as its client
        measured them; `Lado-Wait`, the seconds the client waits for this answer; and for
        an event its `Lado-Event-Id`. A tool call's: `Lado-Wait` and its `Lado-Call-Id`, as
        the request's `event_id`."""
        age = self._seconds("Lado-Age") if route.hook else 0.0
        wait = self._seconds("Lado-Wait")
        event_id = ""
        for needed, header in ((route.event_id, "Lado-Event-Id"), (route.call_id, "Lado-Call-Id")):
            if needed:
                event_id = (self.headers.get(header) or "").strip()
                if not _EVENT_ID.fullmatch(event_id):
                    raise _bad(header, "not 32 hex digits")
        return _Request(age, self._arrived + wait - WAIT_MARGIN, event_id)

    def _seconds(self, header: str) -> float:
        value = self.headers.get(header)
        if value is None:
            raise _bad(header, "missing")
        if not _SECONDS.fullmatch(value.strip()):
            raise _bad(header, "not a number of seconds")
        return float(value)

    def _current_launch(self, where: str, claims: tuple[str, str, str]) -> None:
        """An agent whose row names another launch than the token's is refused; without a
        row the call goes on, and the server half finds nothing to do."""
        session, agent, instance = claims
        if not (state.home_path() / "lado.db").exists():
            return
        try:
            current = state.get_agent(session, agent)
        except state.SchemaError:
            return
        if current is not None and current.instance != instance:
            self._refuse_token(where, agent_token.Refused("another launch"), (session, agent))

    def _answer(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Lado-Api-Version", str(agent_client.API_VERSION))
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        if status != 200:  # a body not read would be taken for the next request
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        self.wfile.write(data)

    def send_error(self, code: int, message: str | None = None, explain: str | None = None):
        """The standard library's own refusals (a broken request line or header) as JSON."""
        self._answer(code, {"error": message or self.responses.get(code, ("error",))[0]})

    def log_message(self, format: str, *args) -> None:
        """Nothing of a request goes to server.log but errors."""


class _Listener(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    request_queue_size = 128  # a team that ends its turns at once
    stopping: threading.Event  # its entry's (Entry.stopping)


class _TcpListener(socketserver.ThreadingTCPServer):
    daemon_threads = True
    request_queue_size = 128
    stopping: threading.Event


def _tcp_host(host: str) -> ipaddress.IPv4Address:
    """`host` as an address the TCP listener may bind: an IPv4 literal of loopback or a
    private network (the tests' only hosts); ValueError naming it for a host name, an IPv6
    one, an unspecified (wildcard), global or multicast address."""
    try:
        address = ipaddress.IPv4Address(host)
    except ValueError:
        raise ValueError(f"the Agent API listens on TCP at an IPv4 literal, not {host!r}") from None
    outside = address.is_unspecified or address.is_multicast or address.is_global
    if outside or not (address.is_loopback or address.is_private):
        raise ValueError(
            f"the Agent API listens on TCP only at loopback or a private address, not {host!r}"
        )
    return address


class Entry:
    """The Agent API's listener on `path` and the socket file it made there; and a TCP
    listener beside it when a caller opens one (`listen_tcp`)."""

    def __init__(self, path: Path):
        self.path = path
        self._listener: _Listener | None = None
        self._identity: tuple[int, int] | None = None
        self._stopping = threading.Event()
        self._tcp: _TcpListener | None = None

    @classmethod
    def open(cls, path: Path) -> "Entry":
        """Check the folder (UnsafeTempDir) and listen on `path`, replacing a socket file a
        killed server left there."""
        own_folder(path.parent)
        entry = cls(path)
        entry._listener, entry._identity = entry._bind()
        return entry

    def _bind(self) -> tuple[_Listener, tuple[int, int]]:
        """A listener on a new socket, made 600 at a temporary name and moved onto the path:
        the path is never absent or of another mode meanwhile. Serving in a thread."""
        temp = self.path.with_name(f".{self.path.stem}.{secrets.token_hex(4)}.sock")
        listener = _Listener(str(temp), _Handler)
        listener.stopping = self._stopping
        try:
            os.chmod(temp, 0o600)
            os.replace(temp, self.path)
            found = self.path.lstat()
        except BaseException:
            listener.server_close()
            temp.unlink(missing_ok=True)
            raise
        threading.Thread(target=listener.serve_forever, daemon=True).start()
        return listener, (found.st_dev, found.st_ino)

    def ours(self) -> bool:
        """Whether the file at the path is still the socket this entry made."""
        try:
            found = self.path.lstat()
        except OSError:
            return False
        return (found.st_dev, found.st_ino) == self._identity

    def replace(self) -> None:
        """Listen on a new socket at the path (the folder checked first), then stop the old
        listener; connections it accepted finish in their own threads."""
        own_folder(self.path.parent)
        old = self._listener
        self._listener, self._identity = self._bind()
        if old is not None:
            _stop(old)

    def listen_tcp(self, host: str) -> str:
        """Listen on a free TCP port of `host` too, with the same routes, checks and stopping
        as the socket, until `close`; its address `tcp://<host>:<port>` for an agent's
        LADO_AGENT_API_ADDRESS. `host` is an IPv4 literal of loopback or a private network
        (`_tcp_host`; ValueError before anything binds). Every request is refused without a
        valid agent token, which is then the only guard: any local user, and on a bridge's
        address any container of the machine, can connect. No path of LADO calls it; only
        the tests' container backend does."""
        address = _tcp_host(host)
        if self._tcp is not None:
            raise ValueError("the Agent API listens on TCP already")
        listener = _TcpListener((str(address), 0), _Handler)
        listener.stopping = self._stopping
        threading.Thread(target=listener.serve_forever, daemon=True).start()
        self._tcp = listener
        return f"{agent_client.TCP_SCHEME}{address}:{listener.server_address[1]}"

    def stopping(self) -> None:
        """The server shuts down: from now every request is answered 503 `server stopping`
        before any check, until `close`. A client tries it again within its budget; a
        request answered by a server that then dies would be lost. Requests taken before
        finish as they are."""
        self._stopping.set()

    def close(self) -> None:
        """Stop listening (the TCP listener too) and remove the socket file when it is still
        ours."""
        if self._tcp is not None:
            _stop(self._tcp)
            self._tcp = None
        if self._listener is not None:
            _stop(self._listener)
            self._listener = None
        if self.ours():
            self.path.unlink(missing_ok=True)


def _stop(listener: socketserver.BaseServer) -> None:
    try:
        listener.shutdown()
        listener.server_close()
    except Exception as error:  # a listener that cannot stop still holds only its socket
        print(f"lado: stopping the Agent API's listener: {error}", file=sys.stderr, flush=True)


def check(entry: Entry, said: list[str | None]) -> None:
    """One check of a running server: make the socket again when it is gone or another
    file is at its path (a cleaner of /tmp). A folder that fails its check, or a socket
    that cannot be made, leaves the listener as it is; its text goes to stderr
    (server.log) and the error journal only when it differs from the last one, `said[0]`,
    and a line goes when it clears."""
    try:
        if entry.ours():
            own_folder(entry.path.parent)  # chmod 700 again, as an agent's launch does
        else:
            entry.replace()
    except (UnsafeTempDir, OSError) as error:
        text = f"the Agent API's socket cannot be made at {entry.path}: {error}"
        if text != said[0]:
            print(f"lado: {text}; trying again every {CHECK_EVERY:g}s", file=sys.stderr, flush=True)
            telemetry.record("server:agent-socket", error)
            said[0] = text
        return
    if said[0] is not None:
        print(
            f"lado: made the Agent API's socket again at {entry.path}", file=sys.stderr, flush=True
        )
        said[0] = None


def watch(entry: Entry, stop: threading.Event) -> None:
    """`check` every CHECK_EVERY seconds until `stop`, then read the launches' queues: a
    socket made again finds the facts its outage left there with no live request."""
    said: list[str | None] = [None]
    while not stop.wait(CHECK_EVERY):
        try:
            check(entry, said)
        except Exception as error:  # the check must outlive its own mistake
            telemetry.record("server:agent-socket", error)
        try:
            read_queues()
        except Exception as error:
            telemetry.record("server:agent-queue", error)


# The launches' queues on disk (lado.agent_queue): what a hook's client could not hand
# over waits there. The server reads them at its start (lado.server.run.serve), before it
# serves a launch's live request (`_read_before`) and every CHECK_EVERY (`watch`): a
# launch's entries oldest first, each once, before its live request, under the launch's
# lock (`_lock_of`), so a pass and a request never apply one batch twice.

# A live request of a route without Lado-Wait's deadline waits for a read under way this
# long; then 503.
_QUEUE_WAIT = 5.0
# An entry whose application failed outside its event's handling (agent_api.NotProcessed)
# is read again at the next reads; at the FAILED_READS-th it is moved aside. In memory: a
# restart gives it as many reads more.
FAILED_READS = 3
_failed_reads: dict[str, int] = {}
# Per launch, the client's written time of the newest entry of the last batch noticed in
# the feed: a batch whose first hook began within agent_client.RETRY_FOR of it is the same
# outage. In memory: a restart may notice one outage twice.
_noticed: dict[tuple[str, str, str], float] = {}
# An entry that waited for a late answer or a server starting counts for the notice only
# when it waited longer than this from its write to its read: a short load is no outage, a
# server hung or never up is. The one comparison of the client's clock with the server's
# (one machine's clock; a client's off by more misjudges this alone).
WAITED_LONG = 60.0
_queue_locks: dict[tuple[str, str, str], threading.Lock] = {}
_queue_locks_guard = threading.Lock()


class QueueRefused(Exception):
    """An entry of a launch's queue the server does not apply, and why (the journal's)."""


class QueueFull(Exception):
    """Entries a launch's clients could not queue (lado.agent_queue.DROPPED)."""


def _lock_of(launch: tuple[str, str, str]) -> threading.Lock:
    with _queue_locks_guard:
        return _queue_locks.setdefault(launch, threading.Lock())


def batch_starts(entries: list[tuple[float, float]], read_at: float) -> list[float]:
    """When (the server's clock) the hooks of a batch began, for entries (written, age) on
    the client's clock, read at `read_at`: the newest write is taken as the read, and each
    hook's start as that less its distance from it. Only the client's differences count,
    never its time of day; no date is after the read."""
    newest = max(written for written, _ in entries)
    return [read_at - max(0.0, newest - (written - age)) for written, age in entries]


def read_queues() -> None:
    """Read every launch's queue under LADO_HOME's agents' state; a launch's failure is
    journaled and the others are read."""
    root = state.home_path() / "agent-state"  # never made again: a deleted home stays so
    try:
        sessions = [p for p in root.iterdir() if p.is_dir()]
    except FileNotFoundError:
        return
    for session in sessions:
        for agent in _folders(session):
            for launch in _folders(agent / QUEUES):
                try:
                    _read_launch((session.name, agent.name, launch.name), None)
                except Exception as error:
                    telemetry.record("server:agent-queue", error, None, session.name, agent.name)


def _folders(path: Path) -> list[Path]:
    try:
        return [p for p in path.iterdir() if p.is_dir() and not p.is_symlink()]
    except (FileNotFoundError, NotADirectoryError):
        return []


def _read_before(claims: tuple[str, str, str], until: float) -> None:
    """Before a live request of the launch `claims`: its queue, waiting for a read under way
    to `until` (time.monotonic). A queue not applied whole now, or not read (its failure
    journaled), answers 503 `event not processed`: a live event never goes before the
    launch's older ones, and its client tries again, then queues it."""
    try:
        applied = _read_launch(claims, until)
    except _Refused:
        raise
    except Exception as error:
        telemetry.record("server:agent-queue", error, None, claims[0], claims[1])
        applied = False
    if not applied:
        raise _Refused(503, "event not processed")


def _read_launch(launch: tuple[str, str, str], until: float | None) -> bool:
    """Apply the launch's queue, under its lock; whether it is applied whole. A pass
    (`until` None) skips a launch read now; a live request waits for it to `until`, then is
    told 503."""
    folder = queue_folder(*launch)
    if not agent_queue.waiting(folder):
        return True
    lock = _lock_of(launch)
    if until is None:
        if not lock.acquire(blocking=False):
            return False
    elif not lock.acquire(timeout=max(0.0, until - time.monotonic())):
        raise _Refused(503, "event in progress")
    try:
        return _apply_folder(launch, folder, until)
    finally:
        lock.release()


def _apply_folder(launch: tuple[str, str, str], folder: Path, until: float | None) -> bool:
    """Apply the launch's entries oldest first, stopping at the first that cannot be applied
    now: a later one never goes before it; then the feed's notice of the applied entries
    that tell of an outage (`_told`) and of the dropped ones. Whether the queue is applied
    whole."""
    session, agent, instance = launch
    if not (state.home_path() / "lado.db").exists():
        return True
    try:
        current = state.get_agent(session, agent)
    except state.SchemaError:
        return True  # LADO upgraded under the running session: its hooks say so
    if current is None or current.instance != instance:
        # An earlier launch's facts say nothing of the current one.
        shutil.rmtree(folder, ignore_errors=True)
        agent_token._log(f"{session}/{agent}: removed the queue of launch {instance}, unread")
        return True
    batch = agent_queue.read(folder, launch, served())
    for path, why in batch.refused:
        _refuse(launch, path, why)
    entries = []
    for entry in batch.entries:
        refused = _refusal(entry.body, launch)
        if refused is None:
            entries.append(entry)
        else:
            _refuse(launch, entry.path, *refused)
    times, lost, at_least = agent_queue.dropped_times(folder)
    if not entries and not lost:
        return True
    read_at, read_mono = time.time(), time.monotonic()
    spans = [(e.body["written"], e.body["age"]) for e in entries]
    # A pass waits for no event a live request processes: it reads it again later.
    wait_until = time.monotonic() if until is None else until
    done = 0
    for entry, started in zip(entries, batch_starts(spans, read_at) if spans else [], strict=True):
        if not _apply(launch, entry, started, read_mono - (read_at - started), wait_until):
            break
        done += 1
    applied = zip(spans[:done], entries[:done], strict=True)
    told = [span for span, entry in applied if _told(entry.body, read_at)]
    if told or lost:
        _notice(launch, folder, told + [(t, 0.0) for t in times], len(told), lost, at_least)
    return done == len(entries)


def _told(body: dict, read_at: float) -> bool:
    """Whether an applied entry counts for the feed's notice: it waited as the server was
    unreachable (lado.agent_queue.cause), or for a late answer or a server starting longer
    than WAITED_LONG by the server's clock (`read_at`): a server hung or never up."""
    if agent_queue.cause(body) == agent_queue.UNREACHABLE:
        return True
    return read_at - body["written"] > WAITED_LONG


def _refusal(body: dict, launch: tuple[str, str, str]) -> tuple[str, bool] | None:
    """Why the server does not apply an entry the reader took, and whether to journal it:
    its token, or a field of its body that the live route would refuse; None to apply it.
    A token whose launch's key is gone marks the launch, as a live hook's does
    (Handler._refuse_token): journaled unless it was marked before."""
    try:
        claims = agent_token.verify(body["token"])
    except agent_token.Refused as refused:
        why = f"agent token refused: {agent_token.explained(str(refused))}"
        if agent_token.key_gone(str(refused), body["token"], launch[0], launch[1]):
            from lado import runtime

            marked = agent_api.mark_refused(*launch, runtime.KEY_GONE, in_server=True)
            return why, marked is not False
        return why, True
    if not agent_token.matches(claims, *launch):
        return "agent token refused: another launch", True
    try:
        if body["kind"] == agent_queue.EVENT:
            _snapshot("snapshot", body["snapshot"])
        elif body["kind"] == agent_queue.PRINTED:
            _answered("answer", body["answer"])
        else:
            _fields(body["error"], _ERROR, "error.")
    except _Refused as refused:
        return refused.body["error"], True
    return None


def _refuse(launch: tuple[str, str, str], path: Path, why: str, journal: bool = True) -> None:
    """Move a refused entry aside: one line in hooks.log and (with `journal`) the journal,
    never the token."""
    session, agent, _ = launch
    _failed_reads.pop(str(path), None)
    agent_token._log(f"{session}/{agent}: queued entry {path.name} refused: {why}")
    if journal:
        telemetry.record(
            "server:agent-queue", QueueRefused(f"{path.name}: {why}"), None, session, agent
        )
    agent_queue.refuse(path)


def _apply(
    launch: tuple[str, str, str], entry, started: float, began: float, wait_until: float
) -> bool:
    """Apply one entry through the live path's own calls, dated `started` (time.time) and
    `began` (time.monotonic), waiting for its event in flight to `wait_until`; its file is
    removed after. A failure outside its handling leaves it for the next reads (False),
    FAILED_READS of them at most, then it is moved aside."""
    session, agent, instance = launch
    body = entry.body
    call = HookCall(
        body.get("native", ""),
        session,
        agent,
        instance,
        body.get("payload", ""),
        began,
        started,
        body.get("snapshot"),
        event_id=body["id"],
        kind=body.get("class"),
    )
    try:
        if body["kind"] == agent_queue.EVENT:
            _process(body["token"], call, wait_until, True)
        elif body["kind"] == agent_queue.PRINTED:
            _done(body["token"], call, body)
        else:
            telemetry.record_client(body["error"], session, agent)
    except _Refused as refused:  # not processed now: the database busy, an event in flight
        key = str(entry.path)
        _failed_reads[key] = _failed_reads.get(key, 0) + 1
        if _failed_reads[key] >= FAILED_READS:
            why = f"failed {FAILED_READS} reads: {refused.body['error']}"
            _refuse(launch, entry.path, why)
            return True
        return False
    _failed_reads.pop(str(entry.path), None)
    entry.path.unlink(missing_ok=True)
    return True


def _notice(
    launch: tuple[str, str, str],
    folder: Path,
    spans: list[tuple[float, float]],
    waited: int,
    lost: int,
    at_least: bool,
) -> None:
    """The feed's one notice per agent and outage: how many of its events `waited` in the
    queue, and how long its hooks tried, from the batch's entries that tell of an outage
    (`_told`) and its dropped ones (written, age) on the client's clock: from the first
    hook's start to the newest write. That is no outage's length, which the client's clock
    cannot tell: the server may come back long after. The dropped ones are told, journaled
    once and their count cleared."""
    session, agent, _ = launch
    first = min(written - age for written, age in spans)
    newest = max(written for written, _ in spans)
    last = _noticed.get(launch)
    _noticed[launch] = newest
    seconds = max(0, math.ceil(newest - first - 1e-6))
    text = (
        f"LADO server could not be reached from {agent}: its hooks tried for {seconds} s,"
        f" {waited} of its events waited in its queue"
    )
    if lost:
        count = f"at least {lost}" if at_least else str(lost)
        were = f"{count} {'was' if lost == 1 and not at_least else 'were'} lost"
        telemetry.record(
            "server:agent-queue", QueueFull(f"{were} (its queue was full)"), None, session, agent
        )
        agent_queue.clear_dropped(folder)
        text += f"; {were} (its queue was full)"
    elif last is not None and first - last <= agent_client.RETRY_FOR:
        return  # the same outage, noticed already
    state.add_event(session, agent, state.SERVER_UNREACHABLE, text)
