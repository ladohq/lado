"""The process of an agent's LADO MCP server (`lado mcp`), lean so that it starts fast.

Its front imports the standard library, lado.lado_home and lado.agent_client only: it
reaches LADO's state only through the server half (lado.agent_client: lado.agent_api in
this process, or `lado server` over the Agent API's socket in `server` mode), which checks
the agent token at the start and in each call; its own errors go to the error journal through
it (`report_error`). A server that stays unreachable at the start ends `lado mcp` with "LADO
server is unreachable". Its MCP backend (`McpBackend`; the one implementation
`InThreadBackend`, the SDK of lado.mcp_server in this process), whose import is almost all of
the server's start, loads meanwhile. Until the backend is up the front answers the client's
`initialize` and its lists of tools, prompts and resources (without a cursor) from a cache
of the SDK's own answers to the same requests (`Front`); everything else, and everything once
the backend is up, the SDK answers as without the front. In `server` mode there is no cache:
the server's SDK answers the protocol's housekeeping and makes the calls of the simple
tools (agent_client.SERVER_TOOLS), and the backend loads only for the first other request.
The end of the client's input ends the process at once, in whatever state the front and its
backend are.
"""

import contextlib
import fcntl
import hashlib
import importlib.util
import json
import os
import queue
import sys
import tempfile
import threading
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Protocol

from lado import agent_client, lado_home
from lado.agent_client import McpCall

# The cache of the SDK's answers: what makes them is the server's code (its tools and their
# docstrings), the SDK and pydantic installed, and the agent's tool set.
SERVER_CODE = Path(__file__).with_name("mcp_server.py")
PACKAGES = ("mcp", "mcp_types", "pydantic")
CACHE_FILES = 20  # the newest kept in the cache's folder


def instructions(session: str, agent: str) -> str:
    """The server's instructions to the agent's CLI."""
    return f'You are agent "{agent}" in LADO session "{session}".'


def cache_key(tools: str) -> str:
    """The key of the SDK's answers to a server of the tool set `tools`. A package is told
    by its `__init__.py`'s path, size and mtime, found without importing it or reading its
    metadata (importlib.metadata alone costs the start 0.02 s)."""
    key = hashlib.sha256(SERVER_CODE.read_bytes())
    for name in PACKAGES:
        spec = importlib.util.find_spec(name)
        origin = spec.origin if spec else None
        if origin:
            found = os.stat(origin)
            key.update(f"\0{name}\0{origin}\0{found.st_size}\0{found.st_mtime_ns}".encode())
        else:
            key.update(f"\0{name}\0missing".encode())
    key.update(f"\0{tools}".encode())
    return key.hexdigest()


def _cache_folder() -> Path:
    return lado_home.path() / "mcp-cache"


def read_cache(key: str) -> dict[str, dict]:
    """The cached answers of `key`, by the protocol version the client asked for: each the
    result of `initialize` (without its instructions) and of the list methods the SDK
    answered. A file that is not there or not such a mapping is no answers."""
    try:
        entry = json.loads((_cache_folder() / f"{key}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(entry, dict) or not all(isinstance(v, dict) for v in entry.values()):
        return {}
    return entry


def write_cache(key: str, entry: dict[str, dict]) -> None:
    """Write `key`'s answers whole (agents start in parallel: a reader sees the old file or
    the new one), then remove all but the CACHE_FILES newest files."""
    lado_home.made()
    folder = _cache_folder()
    folder.mkdir(exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=folder, prefix=f".{key}.", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump(entry, file)
        os.replace(temp, folder / f"{key}.json")
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise
    files = sorted(folder.glob("*.json"), key=_mtime, reverse=True)
    for old in files[CACHE_FILES:]:
        old.unlink(missing_ok=True)


def _mtime(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:  # removed by another agent's write meanwhile
        return 0


# What the front answers from the cache: their answers depend on the server's code, the SDK
# and the tool set only. A list with a cursor (a next page) is the SDK's.
LISTS = ("tools/list", "prompts/list", "resources/list", "resources/templates/list")
CHECK = "lado-check-"  # the ids of the front's own requests to the SDK
WRITE_GRACE = 1.0  # seconds a line being written to the client may take at the input's end
INTERNAL_ERROR = agent_client.INTERNAL_ERROR


class CacheMismatch(RuntimeError):
    """The SDK answered otherwise than the cache had it: a cause of its answers the cache's
    key misses."""


def _load_server():
    from lado import mcp_server

    return mcp_server


def _die(code: int) -> None:
    sys.stderr.flush()
    os._exit(code)  # the main thread may wait on the SDK, which waits on this thread


def _message(line: bytes) -> dict | None:
    try:
        message = json.loads(line)
    except ValueError:
        return None
    return message if isinstance(message, dict) else None


def _line(message: dict) -> bytes:
    return json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"


def _server_tool(message: dict) -> bool:
    """Whether a request is a call of a tool the server runs (agent_client.SERVER_TOOLS)."""
    params = message.get("params")
    return (
        message.get("method") == "tools/call"
        and isinstance(params, dict)
        and params.get("name") in agent_client.SERVER_TOOLS
    )


def _id(message: dict) -> str | None:
    """A request's or an answer's id as a key: 1 and "1" are two ids."""
    return json.dumps(message["id"]) if message.get("id") is not None else None


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    while view:
        view = view[os.write(fd, view) :]


@dataclass(frozen=True)
class McpStream:
    """An opened MCP backend: the front's lines to it and its lines back."""

    send_line: Callable[[bytes | None], None]  # a line to the backend; None ends its input
    recv_line: Callable[[], bytes]  # its next line; b"" at its end
    run: Callable[[], None]  # serve until its input ends; raises its error


class McpBackend(Protocol):
    """What answers the front's client once it is up: the MCP server of LADO's tools."""

    def load(self) -> None:
        """The slow part of its start, before the front hands it the client."""

    def open(self, token: str | None, call: McpCall, record_ready: bool) -> McpStream:
        """The backend for `call`'s agent; `record_ready` False when the front recorded
        `mcp_ready` already."""


class InThreadBackend:
    """The SDK of lado.mcp_server in this process, its main thread serving, behind two
    pipes. It reads state for the identity `main` checked the token of, so it does not check
    the token again."""

    def __init__(self, load: Callable = _load_server):
        self._load = load
        self._server = None

    def load(self) -> None:
        self._server = self._load()

    def open(self, token: str | None, call: McpCall, record_ready: bool) -> McpStream:
        server = self._server
        built = server.build(call.session, call.agent, call.instance if record_ready else "")
        sdk_in, front_to_sdk = os.pipe()
        sdk_to_front, sdk_out = os.pipe()
        from_sdk = os.fdopen(sdk_to_front, "rb")

        def send_line(line: bytes | None) -> None:
            if line is None:
                os.close(front_to_sdk)
            else:
                _write_all(front_to_sdk, line)

        def recv_line() -> bytes:
            line = from_sdk.readline()
            if not line:
                from_sdk.close()
            return line

        def run() -> None:
            server.serve(built, os.fdopen(sdk_in, "rb"), os.fdopen(sdk_out, "wb"))

        return McpStream(send_line, recv_line, run)


class Front:
    """The server's stdin and stdout, the SDK behind an MCP backend (`backend`, else the
    SDK of `load` in this process).

    A reader thread only reads the client's lines and hands them on, in order, to a thread
    that handles them. At the end of the input the reader ends the process at once with
    code 0 (`die`), in every state: before the SDK has loaded or the backend is opened, while
    the server half is asked something, while a tool call runs (the call is cut). Only a
    cache file being written is finished first, and a line being written to the client
    within WRITE_GRACE (a client that stopped reading never lets it end). A
    client closes its server's input to end it and reads nothing after (on macOS no signal
    follows), and the SDK's threads would keep the process alive.

    Until the SDK is up the handling thread answers `initialize` and each of LISTS without
    a cursor from the cache, when the cache has them, and keeps every other line, and the
    `initialize` too, for the SDK. Once the main thread has loaded and opened the backend
    the SDK gets those lines in the order the client sent them, then a request of the
    front's own (CHECK) for each list it answered, then every line as it comes. A writer
    thread passes the SDK's lines on to the client but its answers to what the front
    answered, and takes the cache's answers from them: a missing one is written to the
    cache, one that differs from the cache's replaces it and is journaled (`mcp:cache`),
    once a process; the client gets nothing more (the server says `listChanged: false`).
    A client whose first message is not `initialize` is the SDK's alone. The cache's key is
    of the tool set the server half gives (`mcp_tool_set`).

    `mcp_ready` is recorded once: by the front through the server half when it answers the
    first `tools/list`, and then the backend is opened with `record_ready` False; else by
    the server's `list_tools`. A failure of a thread of the front is journaled
    (`mcp:stdio`) and ends the process (`die`): the client never waits on a dead thread.

    With `relay` (`server` mode) there is no cache: the handling thread sends each request
    of agent_client.HOUSEKEEPING, in order, to the server half (`mcp_answer`), whose SDK
    answers it, with the params of the client's `initialize` when it had one, and writes
    the messages it gets; a request the server does not answer gets a JSON-RPC error saying
    why (a failure of the server's also journaled, once). Each call of a tool the server
    runs (agent_client.SERVER_TOOLS) goes to it as one request (`mcp_call`) on a thread of
    its own, its answer or error written when it comes, in any order. The main thread loads
    and opens the backend only for the first other line, a call of another tool, with
    `record_ready`
    False: the SDK gets the client's `initialize` again first, its answer dropped, then that
    line and every other one after it. A notification before then goes nowhere: the SDK
    has nothing to hear it. `mcp_ready` is recorded after the first `tools/list` the server
    answered."""

    def __init__(
        self,
        session: str,
        agent: str,
        instance: str,
        wire_in: BinaryIO,
        wire_out: BinaryIO,
        load: Callable = _load_server,
        die: Callable[[int], object] = _die,
        *,
        token: str | None = None,
        backend: McpBackend | None = None,
        relay: bool = False,
    ):
        self._call = McpCall(session, agent, instance)
        self._relay = relay
        self._token = token
        self._in, self._out = wire_in, wire_out
        self._backend = backend if backend is not None else InThreadBackend(load)
        self._die = die
        # The lock of the front's state, and of the moment the SDK takes over; the second
        # of the wire to the client, one line at a time. Taken in that order, if both. The
        # third of the cache's writes, after the wire's when both (at the input's end).
        self._lock = threading.Lock()
        self._out_lock = threading.Lock()
        self._cache_lock = threading.Lock()
        self._lines: queue.Queue[bytes | None] = queue.Queue()  # the client's, as read
        self._backlog: list[bytes | None] = []  # the SDK's lines until it is up; None: EOF
        self._to_sdk: queue.Queue[bytes | None] = queue.Queue()  # once it is up
        self._up = False
        self._on: bool | None = None  # by the client's first message: is it `initialize`
        self._key: str | None = None  # None: no cache this time
        self._entry: dict[str, dict] = {}
        self._version: str | None = None  # the protocol version the client asked for
        self._greeted = False  # the front answered `initialize`
        self._served: list[str] = []  # the LISTS the front answered
        self._answered: dict[str, str] = {}  # the SDK's answers to drop: id -> method
        self._asked: dict[str, str] = {}  # the SDK's answers to cache: id -> method
        self._ready = False  # the front recorded mcp_ready
        self._journaled = False
        self._gone = False  # the client closed the wire
        # With `relay`: the params of the client's `initialize` the server answered; whether
        # a line wants the SDK; set when it does, or at the input's end.
        self._initialize: dict | None = None
        self._sdk = False
        self._wanted = threading.Event()
        self._failed = False  # a failure of the server's was journaled

    def run(self) -> int:
        """Serve until the client's input ends, which ends the process (`die`) whatever the
        backend does; an error of the backend's load, its open or its run that comes first
        is raised (`lado mcp` then ends with its traceback)."""
        threading.Thread(target=self._guarded, args=(self._read,), daemon=True).start()
        threading.Thread(target=self._guarded, args=(self._handle,), daemon=True).start()
        if self._relay:
            self._wanted.wait()
            if not self._sdk:  # the input ended (a `die` that returned, a test's)
                return 0
        self._backend.load()
        with self._lock:
            stream = self._backend.open(self._token, self._call, not (self._ready or self._relay))
            self._up = True
            for line in self._backlog:
                if line is not None:
                    self._to_sdk.put(line)
            for n, method in enumerate(self._served, 1):
                check = {"jsonrpc": "2.0", "id": f"{CHECK}{n}", "method": method}
                self._answered[_id(check)] = method
                self._to_sdk.put(_line(check))
            if None in self._backlog:
                self._to_sdk.put(None)
        threading.Thread(target=self._guarded, args=(self._feed, stream), daemon=True).start()
        writer = threading.Thread(target=self._guarded, args=(self._write, stream), daemon=True)
        writer.start()
        stream.run()
        writer.join()
        with self._out_lock, contextlib.suppress(OSError):
            self._out.close()
        return 0

    def _guarded(self, work: Callable, *args) -> None:
        try:
            work(*args)
        except BaseException as error:
            traceback.print_exc()
            call = self._call
            agent_client.report_error(
                "mcp:stdio", error, session=call.session, agent=call.agent, instance=call.instance
            )
            self._die(1)

    def _read(self) -> None:
        """Only read: no wait for state, a lock or the load keeps the end of the input
        unseen. At its end the process ends, with no cache file left half written; a line
        being written to the client gets WRITE_GRACE to end, as a client that stopped
        reading would hold it for ever."""
        for line in iter(self._in.readline, b""):
            self._lines.put(line)
        written = self._out_lock.acquire(timeout=WRITE_GRACE)
        try:
            with self._cache_lock:
                self._die(0)
        finally:
            if written:
                self._out_lock.release()
        self._lines.put(None)  # a `die` that returns (a test's): the SDK's input ends too

    def _handle(self) -> None:
        if not self._relay:
            self._prepare()
        take = self._relay_take if self._relay else self._take
        while (line := self._lines.get()) is not None:
            take(line)
        with self._lock:
            self._for_sdk(None)
        self._wanted.set()

    def _relay_take(self, line: bytes) -> None:
        message = _message(line)
        id = message.get("id") if message else None
        relayed = isinstance(id, (int, str)) and not isinstance(id, bool)
        if relayed and message.get("method") in agent_client.HOUSEKEEPING:
            self._ask_server(message)
            return
        if relayed and _server_tool(message):
            call = threading.Thread(target=self._guarded, args=(self._call_server, message))
            call.daemon = True
            call.start()
            return
        with self._lock:
            if message is not None and "method" in message and id is None:
                if self._sdk:  # a notification
                    self._for_sdk(line)
                return
            if not self._sdk:
                self._sdk = True
                if self._initialize is not None:  # the SDK's session begins as the client's
                    opening = {
                        "jsonrpc": "2.0",
                        "id": f"{CHECK}initialize",
                        "method": "initialize",
                        "params": self._initialize,
                    }
                    self._answered[_id(opening)] = "initialize"
                    self._for_sdk(_line(opening))
                    self._for_sdk(_line({"jsonrpc": "2.0", "method": "notifications/initialized"}))
                self._wanted.set()
            self._for_sdk(line)

    def _ask_server(self, request: dict) -> None:
        """Write the server's answer to the client's housekeeping `request`, or an error."""
        try:
            said = agent_client.mcp_answer(self._token, self._call, request, self._initialize)
        except agent_client.Refused as refused:
            self._refuse(request, f"the agent's token is refused: {refused}")
            return
        except agent_client.Failed as failed:
            self._server_failed(request, failed)
            return
        except agent_client.Unreachable:
            self._refuse(request, "LADO server is unreachable")
            return
        except agent_client.NoAnswer:
            self._refuse(request, "LADO server did not answer")
            return
        answered = any(m.get("id") == request["id"] and "result" in m for m in said)
        params = request.get("params")
        if answered and request["method"] == "initialize" and self._initialize is None:
            self._initialize = params if isinstance(params, dict) else {}
        if answered and request["method"] == "tools/list":
            self._record_ready()  # before the client has the tools, as from the cache
        for message in said:
            self._wire(_line(message))

    def _call_server(self, request: dict) -> None:
        """Write the server's answer to the client's call of a tool it runs, or an error;
        on a thread of the call's own, so that a slow call holds up no other."""
        try:
            said = agent_client.mcp_call(self._token, self._call, request, self._initialize)
        except agent_client.Refused as refused:
            self._refuse(request, f"the agent's token is refused: {refused}")
            return
        except agent_client.CallFailed as failed:
            self._refuse(request, str(failed))
            return
        except agent_client.Failed as failed:
            self._server_failed(request, failed)
            return
        self._wire(_line(said))

    def _server_failed(self, request: dict, failed: "agent_client.Failed") -> None:
        """The server's failure or refusal as the request's error (for a call that changes
        LADO's state, with where to check, agent_client.server_failed), journaled once."""
        with self._lock:
            journal, self._failed = not self._failed, True
        if journal:
            call = self._call
            agent_client.report_error(
                "mcp:stdio", failed, session=call.session, agent=call.agent, instance=call.instance
            )
        tool = request["params"]["name"] if _server_tool(request) else None
        self._refuse(request, agent_client.server_failed(tool, failed))

    def _refuse(self, request: dict, why: str) -> None:
        error = {"code": INTERNAL_ERROR, "message": why}
        self._wire(_line({"jsonrpc": "2.0", "id": request["id"], "error": error}))

    def _prepare(self) -> None:
        try:
            key = cache_key(agent_client.mcp_tool_set(self._token, self._call))
            entry = read_cache(key)
        except Exception as error:  # no cache this time; the SDK answers all
            self._journal(error)
            return
        with self._lock:
            self._key, self._entry = key, entry

    def _for_sdk(self, line: bytes | None) -> None:
        if self._up:
            self._to_sdk.put(line)
        else:
            self._backlog.append(line)

    def _take(self, line: bytes) -> None:
        message = _message(line)
        with self._lock:
            if self._on is None:
                self._on = message is not None and message.get("method") == "initialize"
            if not self._on or message is None:
                self._for_sdk(line)
                return
            method, id = message.get("method"), _id(message)
            params = message.get("params")
            params = params if isinstance(params, dict) else {}
            reply = None
            if id is not None and method == "initialize" and self._version is None:
                version = params.get("protocolVersion")
                self._version = version if isinstance(version, str) else ""
                cached = self._cached(method)
                if cached is not None:
                    reply = {
                        **cached,
                        "instructions": instructions(self._call.session, self._call.agent),
                    }
                    self._answered[id] = method
                    self._greeted = True
                else:
                    self._asked[id] = method
                self._for_sdk(line)  # the SDK is initialized by the client's own request
            elif id is not None and method in LISTS and "cursor" not in params:
                cached = self._cached(method) if self._greeted else None
                if cached is not None:
                    reply = cached
                    if method not in self._served:
                        self._served.append(method)
                    if method == "tools/list":
                        self._record_ready()
                else:
                    self._asked[id] = method
                    self._for_sdk(line)
            else:
                self._for_sdk(line)
            if reply is not None:
                self._wire(_line({"jsonrpc": "2.0", "id": message["id"], "result": reply}))

    def _cached(self, method: str) -> dict | None:
        """The cache's answer, while the front answers: until the SDK is up."""
        if self._up or self._key is None or not self._version:
            return None
        answer = self._entry.get(self._version, {}).get(method)
        return answer if isinstance(answer, dict) else None

    def _record_ready(self) -> None:
        if self._call.instance and not self._ready:
            try:
                agent_client.mcp_ready(self._token, self._call)
            except (agent_client.Unreachable, agent_client.Failed, agent_client.NoAnswer):
                return  # in `server` mode, logged (hooks.log): the next listing tries again
        self._ready = True

    def _wire(self, line: bytes) -> None:
        with self._out_lock:
            if self._gone:
                return
            try:
                self._out.write(line)
                self._out.flush()
            except BrokenPipeError:
                self._gone = True  # the SDK ends at the end of the client's input

    def _feed(self, stream: McpStream) -> None:
        try:
            while (line := self._to_sdk.get()) is not None:
                stream.send_line(line if line.endswith(b"\n") else line + b"\n")
        except BrokenPipeError:
            pass  # the SDK ended
        finally:
            stream.send_line(None)

    def _write(self, stream: McpStream) -> None:
        for line in iter(stream.recv_line, b""):
            if self._passes(line):
                self._wire(line)

    def _passes(self, line: bytes) -> bool:
        """Whether the SDK's line goes to the client; takes the cache's answers from it."""
        message = _message(line)
        if message is None or "method" in message or (id := _id(message)) is None:
            return True  # a request or notification of the SDK's own
        with self._lock:
            given = id in self._answered
            method = self._answered.pop(id, None) or self._asked.pop(id, None)
            learned = self._learn(method, message, given) if method else None
        if learned:
            entry, contradicted = learned
            with self._cache_lock:  # whole, or not begun, at the input's end
                try:
                    write_cache(self._key, entry)
                except Exception as error:
                    self._journal(error)
                if contradicted:
                    mismatch = CacheMismatch(f"the SDK's answer to {method} is not the cache's")
                    self._journal(mismatch)
        return not given

    def _learn(self, method: str, message: dict, given: bool) -> tuple[dict, bool] | None:
        """The cache's entry with the SDK's answer to `method`, and whether it contradicts
        the cache's; None when it holds that answer already."""
        if self._key is None or not self._version:
            return None
        result = message.get("result")
        if not isinstance(result, dict):  # an error
            if not given:
                return None
            # The front answered what the SDK refuses: none of the version's answers holds.
            self._entry.pop(self._version, None)
            return self._entry, True
        if method == "initialize":
            result = {k: v for k, v in result.items() if k != "instructions"}
        answers = self._entry.setdefault(self._version, {})
        cached = answers.get(method)
        if cached == result:
            return None
        answers[method] = result
        return self._entry, cached is not None

    def _journal(self, error: Exception) -> None:
        if self._journaled:
            return
        self._journaled = True
        call = self._call
        agent_client.report_error(
            "mcp:cache", error, session=call.session, agent=call.agent, instance=call.instance
        )


def claim_stdio() -> tuple[BinaryIO, BinaryIO]:
    """The client's input and the wire to it, the front's alone. fd 0 then reads the null
    device and fd 1 writes to stderr, as the SDK's stdio_server leaves them, so that a
    tool's child process neither takes the client's input nor writes onto the wire."""
    wire_in = fcntl.fcntl(0, fcntl.F_DUPFD_CLOEXEC, 3)
    wire_out = fcntl.fcntl(1, fcntl.F_DUPFD_CLOEXEC, 3)
    null = os.open(os.devnull, os.O_RDONLY)
    os.dup2(null, 0)
    os.close(null)
    os.dup2(2, 1)
    return os.fdopen(wire_in, "rb"), os.fdopen(wire_out, "wb")


def main() -> int:
    session, agent = os.environ.get("LADO_SESSION"), os.environ.get("LADO_AGENT")
    if not session or not agent:
        raise SystemExit("lado mcp is started by LADO agents; LADO_SESSION/LADO_AGENT not set")
    instance = os.environ.get("LADO_INSTANCE", "")
    token = os.environ.get(agent_client.TOKEN_VARIABLE)
    call = McpCall(session, agent, instance)
    # Before it answers anything: a token not of this launch gets no tool (lado.agent_token).
    try:
        why = agent_client.mcp_refusal(token, call)
    except agent_client.Unreachable:  # in `server` mode, after its tries (hooks.log says why)
        raise SystemExit("lado mcp: LADO server is unreachable") from None
    except agent_client.Failed as failed:
        raise SystemExit(f"lado mcp: LADO server failed: {failed}") from None
    if why is not None:
        raise SystemExit(f"lado mcp: the agent's token is refused: {why}")
    wire_in, wire_out = claim_stdio()
    relay = agent_client.mode() == agent_client.SERVER
    return Front(session, agent, instance, wire_in, wire_out, token=token, relay=relay).run()


if __name__ == "__main__":
    # The module's own copy, not a second one under __main__: lado.mcp_server imports it.
    from lado import mcp_stdio

    sys.exit(mcp_stdio.main())
