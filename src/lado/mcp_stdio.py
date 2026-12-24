"""The process of an agent's LADO MCP server (`lado mcp`), lean so that it starts fast.

Its front imports the standard library and lado.agent_client only: it
reaches LADO's state only through the server half, `lado server` over the Agent API's
socket (lado.agent_client), which checks the agent token at the start and in each call;
its own errors go to the error journal through it (`report_error`). The server's SDK
answers every request of the client and makes every tool call (`Front`); the SDK never
loads here. A server that stays unreachable at the start ends `lado mcp` with "LADO server
is unreachable". The end of the client's input ends the process at once.

An agent whose launch gave it no server's address (an older LADO launched it and ran the
server half in its own process; an upgrade made outside `lado update` left it running) is
served by the notice front (`notice`) instead: it writes agent_client.OLDER_LAUNCH to
hooks.log once and answers the handshake and the lists empty and every tool call with that
notice as its error, until the end of its input.
"""

import fcntl
import json
import os
import queue
import sys
import threading
import traceback
from collections.abc import Callable
from typing import BinaryIO

import lado
from lado import agent_client
from lado.agent_client import McpCall

WRITE_GRACE = 1.0  # seconds a line being written to the client may take at the input's end
INTERNAL_ERROR = agent_client.INTERNAL_ERROR
INVALID_PARAMS = -32602  # JSON-RPC's code of a request whose params are wrong
NOT_FOUND = -32601  # JSON-RPC's code of a method the server does not have


def instructions(session: str, agent: str) -> str:
    """The server's instructions to the agent's CLI."""
    return f'You are agent "{agent}" in LADO session "{session}".'


def _die(code: int) -> None:
    sys.stderr.flush()
    os._exit(code)  # a call's thread may still wait on the server


def _message(line: bytes) -> dict | None:
    try:
        message = json.loads(line)
    except ValueError:
        return None
    return message if isinstance(message, dict) else None


def _line(message: dict) -> bytes:
    return json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"


def _request_id(message: dict | None) -> int | str | None:
    """The id of a JSON-RPC request, None for a notification, a client's answer or a line
    that is no request."""
    id = message.get("id") if message else None
    method = message.get("method") if message else None
    if not isinstance(method, str) or isinstance(id, bool) or not isinstance(id, (int, str)):
        return None
    return id


def _tool_call(message: dict) -> bool:
    """Whether a request is a call of a tool by its name: the server makes it, whatever the
    name."""
    params = message.get("params")
    return (
        message.get("method") == "tools/call"
        and isinstance(params, dict)
        and isinstance(params.get("name"), str)
    )


class Front:
    """The server's stdin and stdout, every request relayed to the server half.

    A reader thread only reads the client's lines and hands them on, in order, to a thread
    that handles them. At the end of the input the reader ends the process at once with
    code 0 (`die`), in every state: while the server is asked something, while a tool call
    runs (the call is cut); a line being written to the client gets WRITE_GRACE to end (a
    client that stopped reading never lets it end). A client closes its server's input to
    end it and reads nothing after (on macOS no signal follows).

    The handling thread sends each request but a tool call, in order, to the server half
    (`mcp_answer`), whose SDK answers it, with the params of the client's `initialize` when
    it had one, and writes the messages it gets; a request the server does not answer gets
    a JSON-RPC error saying why (a failure of the server's also journaled, once). Each tool
    call goes to it as one request (`mcp_call`) on a thread of its own, its answer or error
    written when it comes, in any order; a `tools/call` with no tool's name gets the front's
    own error. A notification, a client's answer and a line that is no JSON-RPC request go
    nowhere: the server keeps no session to hear them, and no answer is due. `mcp_ready` is
    recorded after the first `tools/list` the server answered; a failure of a thread of the
    front is journaled (`mcp:stdio`) and ends the process (`die`)."""

    def __init__(
        self,
        session: str,
        agent: str,
        instance: str,
        wire_in: BinaryIO,
        wire_out: BinaryIO,
        die: Callable[[int], object] = _die,
        *,
        token: str | None = None,
    ):
        self._call = McpCall(session, agent, instance)
        self._token = token
        self._in, self._out = wire_in, wire_out
        self._die = die
        # The lock of the front's state; the second of the wire to the client, one line at
        # a time.
        self._lock = threading.Lock()
        self._out_lock = threading.Lock()
        self._lines: queue.Queue[bytes | None] = queue.Queue()  # the client's, as read
        self._ready = False  # the front recorded mcp_ready
        self._gone = False  # the client closed the wire
        # The params of the client's `initialize` the server answered.
        self._initialize: dict | None = None
        self._ended = threading.Event()
        self._failed = False  # a failure of the server's was journaled

    def run(self) -> int:
        """Serve until the client's input ends, which ends the process (`die`)."""
        threading.Thread(target=self._guarded, args=(self._read,), daemon=True).start()
        threading.Thread(target=self._guarded, args=(self._handle,), daemon=True).start()
        self._ended.wait()  # the input ended (a `die` that returned, a test's)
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
        """Only read: no wait for the server keeps the end of the input unseen. At its end
        the process ends; a line being written to the client gets WRITE_GRACE to end, as a
        client that stopped reading would hold it for ever."""
        for line in iter(self._in.readline, b""):
            self._lines.put(line)
        written = self._out_lock.acquire(timeout=WRITE_GRACE)
        try:
            self._die(0)
        finally:
            if written:
                self._out_lock.release()
        self._lines.put(None)  # a `die` that returns (a test's)

    def _handle(self) -> None:
        while (line := self._lines.get()) is not None:
            self._take(line)
        self._ended.set()

    def _take(self, line: bytes) -> None:
        message = _message(line)
        if _request_id(message) is None:
            return  # a notification, a client's answer, no request: nothing to answer
        if message["method"] != "tools/call":
            self._ask_server(message)
        elif _tool_call(message):
            call = threading.Thread(target=self._guarded, args=(self._call_server, message))
            call.daemon = True
            call.start()
        else:
            self._refuse(message, "tools/call without a tool's name", INVALID_PARAMS)

    def _ask_server(self, request: dict) -> None:
        """Write the server's answer to the client's `request` but a tool call, or an
        error."""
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
            self._record_ready()  # before the client has the tools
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
        tool = request["params"]["name"] if _tool_call(request) else None
        self._refuse(request, agent_client.server_failed(tool, failed))

    def _refuse(self, request: dict, why: str, code: int = INTERNAL_ERROR) -> None:
        error = {"code": code, "message": why}
        self._wire(_line({"jsonrpc": "2.0", "id": request["id"], "error": error}))

    def _record_ready(self) -> None:
        if self._call.instance and not self._ready:
            try:
                agent_client.mcp_ready(self._token, self._call)
            except (agent_client.Unreachable, agent_client.Failed, agent_client.NoAnswer):
                return  # logged (hooks.log): the next listing tries again
        self._ready = True

    def _wire(self, line: bytes) -> None:
        with self._out_lock:
            if self._gone:
                return
            try:
                self._out.write(line)
                self._out.flush()
            except BrokenPipeError:
                self._gone = True


# The notice front's empty answers to the lists, by method.
EMPTY_LISTS = {
    "tools/list": {"tools": []},
    "prompts/list": {"prompts": []},
    "resources/list": {"resources": []},
    "resources/templates/list": {"resourceTemplates": []},
}


def _notice_answer(request: dict) -> dict:
    """The notice front's answer to `request` (OLDER_LAUNCH as its instructions, its tool
    errors and its error to any other method)."""
    notice = agent_client.OLDER_LAUNCH
    method, id = request["method"], request["id"]
    if method == "initialize":
        params = request.get("params")
        version = params.get("protocolVersion") if isinstance(params, dict) else None
        result = {
            "protocolVersion": version if isinstance(version, str) else "",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "lado", "version": lado.__version__},
            "instructions": notice,
        }
    elif method == "tools/call":
        result = {"content": [{"type": "text", "text": notice}], "isError": True}
    elif method == "ping":
        result = {}
    elif method in EMPTY_LISTS:
        result = EMPTY_LISTS[method]
    else:
        return {"jsonrpc": "2.0", "id": id, "error": {"code": NOT_FOUND, "message": notice}}
    return {"jsonrpc": "2.0", "id": id, "result": result}


def notice(call: McpCall, wire_in: BinaryIO, wire_out: BinaryIO) -> int:
    """Serve an agent with no server's address (agent_client.OlderLaunch): its line in
    hooks.log once, then each request answered by `_notice_answer`, nothing for a
    notification or a line that is no request, until the end of the input."""
    agent_client.older_launch(f"mcp {call.session}/{call.agent}")
    for line in iter(wire_in.readline, b""):
        message = _message(line)
        if _request_id(message) is None:
            continue
        try:
            wire_out.write(_line(_notice_answer(message)))
            wire_out.flush()
        except BrokenPipeError:
            break
    return 0


def claim_stdio() -> tuple[BinaryIO, BinaryIO]:
    """The client's input and the wire to it, the front's alone. fd 0 then reads the null
    device and fd 1 writes to stderr, so that a process the front may start neither takes
    the client's input nor writes onto the wire."""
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
    if not os.environ.get(agent_client.ADDRESS_VARIABLE):
        return notice(call, *claim_stdio())
    # Before it answers anything: a token not of this launch gets no tool (lado.agent_token).
    try:
        why = agent_client.mcp_refusal(token, call)
    except agent_client.Unreachable:  # after its tries (hooks.log says why)
        raise SystemExit("lado mcp: LADO server is unreachable") from None
    except agent_client.Failed as failed:
        raise SystemExit(f"lado mcp: LADO server failed: {failed}") from None
    if why is not None:
        raise SystemExit(f"lado mcp: the agent's token is refused: {why}")
    wire_in, wire_out = claim_stdio()
    return Front(session, agent, instance, wire_in, wire_out, token=token).run()


if __name__ == "__main__":
    # The module's own copy, not a second one under __main__: lado.mcp_server imports it.
    from lado import mcp_stdio

    sys.exit(mcp_stdio.main())
