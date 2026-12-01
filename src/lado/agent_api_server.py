"""PROTOTYPE (LAD-339, never merged): lado.agent_api behind a socket of `lado server`.

HTTP/1.1 with JSON bodies, on a Unix socket (LADO_HOME/agent-api.sock) and, when
LADO_AGENT_API_TCP names one (host:port), on a TCP port too, for a container that cannot
reach a Unix socket of the host (Docker Desktop on macOS may not pass one through).

Routes (all POST, the agent token in `Authorization: Bearer <token>`):

    /v0/hook/event   {"call": HookCall}                -> {"answer": Answer | null}
    /v0/hook/done    {"call", "answer", "failure"}     -> {}
    /v0/mcp/refusal  {"call": McpCall}                 -> {"refusal": str | null}
    /v0/mcp/tool_set {"call": McpCall}                 -> {"tool_set": str} | 403 {"refused"}
    /v0/mcp/ready    {"call": McpCall}                 -> {}
    /v0/mcp/stream   {"call", "record_ready"} as headers, `Upgrade: lado-mcp`
                     -> 101, then the MCP server's lines both ways on the connection
    GET /v0/health                                     -> {"ok": true}

A request without a token is refused (401) before anything: over a socket, "no token" can
no longer mean "an agent of an earlier LADO". Each answer carries `X-Lado-Server-Ms`, the
time the server spent on it; each call is one line of LADO_HOME/agent-api.log.

The client's clock is not the server's (a container on macOS runs in a VM): the hook's
`began` (monotonic) and `started` (wall clock) are sent as `age`, the seconds since the
hook started, and remade here from the server's own clocks.
"""

import contextlib
import json
import os
import socketserver
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler

from lado import agent_api, agent_client, state
from lado.agent_client import Answer, HookCall, McpCall

SOCKET_NAME = "agent-api.sock"
TCP_VARIABLE = "LADO_AGENT_API_TCP"


def socket_path():
    return state.home() / SOCKET_NAME


def _log(line: str) -> None:
    with contextlib.suppress(OSError), open(state.home() / "agent-api.log", "a") as log:
        log.write(f"{time.strftime('%H:%M:%S')} {line}\n")


def hook_call(data: dict) -> HookCall:
    age = float(data.get("age", 0.0))
    return HookCall(
        native=data["native"],
        session=data["session"],
        agent=data["agent"],
        instance=data["instance"],
        payload=data.get("payload", ""),
        began=time.monotonic() - age,
        started=time.time() - age,
        snapshot=data.get("snapshot"),
    )


def mcp_call(data: dict) -> McpCall:
    return McpCall(data["session"], data["agent"], data.get("instance", ""))


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):  # noqa: A002 - no access log (tokens)
        pass

    def _reply(self, code: int, body: dict, began: float) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Lado-Server-Ms", f"{(time.monotonic() - began) * 1000:.2f}")
        self.end_headers()
        self.wfile.write(data)

    def _token(self) -> str | None:
        header = self.headers.get("Authorization", "")
        return header[len("Bearer ") :] if header.startswith("Bearer ") else None

    def do_GET(self):
        began = time.monotonic()
        if self.path == "/v0/health":
            self._reply(200, {"ok": True, "pid": os.getpid()}, began)
        else:
            self._reply(404, {"error": "no such route"}, began)

    def do_POST(self):
        began = time.monotonic()
        token = self._token()
        length = int(self.headers.get("Content-Length") or 0)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            self._reply(400, {"error": "not JSON"}, began)
            return
        if not token:
            _log(f"{self.path} refused: no token")
            self._reply(401, {"error": "no agent token"}, began)
            return
        try:
            code, answer = self._route(token, body)
        except _Upgraded:
            _log(f"{self.path} ended after {(time.monotonic() - began) * 1000:.0f} ms")
            return
        except Exception as error:
            _log(f"{self.path} failed\n{traceback.format_exc()}")
            code, answer = 500, {"error": f"{type(error).__name__}: {error}"}
        self._reply(code, answer, began)
        what = ""
        if self.path.startswith("/v0/hook/") and isinstance(body.get("call"), dict):
            call = body["call"]  # which event of which agent: the slow ones (bench server-log)
            what = f" [{call.get('native')} {call.get('session')}/{call.get('agent')}]"
        _log(f"{self.path} {code} {(time.monotonic() - began) * 1000:.1f} ms{what}")

    def _route(self, token: str, body: dict) -> tuple[int, dict]:
        path = self.path
        if path == "/v0/hook/event":
            answer = agent_api.hook_event(token, hook_call(body["call"]))
            return 200, {"answer": answer.__dict__ if answer else None}
        if path == "/v0/hook/done":
            given = body.get("answer")
            failure = body.get("failure")
            agent_api.hook_done(
                token,
                hook_call(body["call"]),
                Answer(**given) if given else None,
                RuntimeError(failure) if failure else None,
            )
            return 200, {}
        if path == "/v0/mcp/refusal":
            return 200, {"refusal": agent_api.mcp_refusal(token, mcp_call(body["call"]))}
        if path == "/v0/mcp/tool_set":
            try:
                return 200, {"tool_set": agent_api.mcp_tool_set(token, mcp_call(body["call"]))}
            except agent_client.Refused as refused:
                return 403, {"refused": str(refused)}
        if path == "/v0/mcp/ready":
            agent_api.mcp_ready(token, mcp_call(body["call"]))
            return 200, {}
        if path == "/v0/mcp/stream":
            return self._stream(token, body)
        return 404, {"error": "no such route"}

    def _stream(self, token: str, body: dict) -> tuple[int, dict]:
        """The MCP server of the call's agent on this connection, once its token holds."""
        from lado import mcp_server

        call = mcp_call(body["call"])
        # Before any read of state, as `lado mcp`'s start does (lado.agent_token).
        if (why := agent_api.mcp_refusal(token, call)) is not None:
            return 403, {"refused": why}
        built = mcp_server.build(
            call.session, call.agent, call.instance if body.get("record_ready") else ""
        )
        self.send_response(101)
        self.send_header("Upgrade", "lado-mcp")
        self.send_header("Connection", "Upgrade")
        self.end_headers()
        self.wfile.flush()
        _log(f"/v0/mcp/stream {call.session}/{call.agent} up")
        self.close_connection = True
        mcp_server.serve(built, self.rfile, self.wfile)
        raise _Upgraded


class _Upgraded(Exception):
    """The connection was the MCP server's: nothing more to answer on it."""


class UnixServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True

    def get_request(self):
        request, _ = super().get_request()
        return request, ("unix", 0)  # BaseHTTPRequestHandler wants a pair


class TcpServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True


def start() -> list[str]:
    """Serve the Agent API in threads of this process; where it listens, one line each."""
    path = socket_path()
    path.unlink(missing_ok=True)
    try:
        unix = UnixServer(str(path), Handler)
    except OSError as error:  # e.g. AF_UNIX path too long: 104 bytes on macOS, 108 on Linux
        where = [f"no Unix socket at {path} ({len(str(path))} bytes): {error}"]
    else:
        os.chmod(path, 0o600)
        threading.Thread(target=unix.serve_forever, daemon=True).start()
        where = [f"unix:{path}"]
    if tcp := os.environ.get(TCP_VARIABLE):
        host, port = tcp.rsplit(":", 1)
        server = TcpServer((host, int(port)), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        where.append(f"tcp:{host}:{port}")
    return where


def stop() -> None:
    with contextlib.suppress(OSError):
        socket_path().unlink()
