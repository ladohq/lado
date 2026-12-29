"""The Agent API's entry in the server (lado.server.agent_socket): its socket's path and
folder, the listener, the request checks and routes, and the check that makes the socket
again. A real listener on a socket under a short folder in /tmp: a socket's path must stay
under 104 bytes on macOS, and tmp_path is longer."""

import base64
import hashlib
import http.client
import json
import os
import re
import secrets
import shutil
import socket
import sqlite3
import stat
import tempfile
import threading
import time
import urllib.parse
from pathlib import Path
from types import SimpleNamespace

import agent_helpers
import pytest
from agent_helpers import OLD_MODE_VARIABLE

import lado
from lado import (
    agent_api,
    agent_client,
    agent_env,
    agent_queue,
    agent_token,
    artifacts,
    git_workspace,
    hooks,
    mcp_server,
    mcp_stdio,
    model_settings,
    runs,
    runtime,
    state,
    telemetry,
    tmux,
)
from lado.agent_client import HookCall
from lado.providers import base
from lado.server import agent_socket
from lado.server import run as server_run

UID = os.getuid()


def _mode(path):
    return stat.S_IMODE(path.lstat().st_mode)


@pytest.fixture
def short():
    """A short folder in /tmp standing for /tmp itself, removed after the test."""
    folder = Path(tempfile.mkdtemp(dir="/tmp", prefix="la-"))
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
def path(short, lado_home):
    return agent_socket.socket_path(lado_home, UID, parent=str(short))


@pytest.fixture
def entry(path):
    opened = agent_socket.Entry.open(path)
    yield opened
    opened.close()


class Connection(http.client.HTTPConnection):
    """An HTTP connection over the entry's Unix socket (a test's client, not LADO's)."""

    def __init__(self, path, timeout=5):
        super().__init__("agent-api", timeout=timeout)
        self.socket_path = str(path)

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(self.socket_path)


def ask(path, method, route, headers=None, body=None):
    """(status, answer's headers, JSON body) of one request on a connection of its own."""
    connection = Connection(path)
    try:
        connection.request(method, route, body=body, headers=headers or {})
        answer = connection.getresponse()
        return answer.status, answer.headers, answer.read()
    finally:
        connection.close()


# The path.


def test_the_path_depends_on_the_home_only(tmp_path, monkeypatch):
    home = tmp_path / ("h" * 200)
    home.mkdir()
    monkeypatch.setenv("TMPDIR", str(tmp_path / ("t" * 200)))
    long_tmpdir = agent_socket.socket_path(home, UID)
    monkeypatch.delenv("TMPDIR")
    assert agent_socket.socket_path(home, UID) == long_tmpdir
    digest = hashlib.sha256(str(home.resolve()).encode()).hexdigest()[:12]
    assert long_tmpdir == Path(f"/tmp/lado-{UID}/api-{digest}.sock")
    assert len(str(long_tmpdir).encode()) <= 42
    assert len(str(agent_socket.socket_path(home, 4294967294)).encode()) <= 42


def test_two_homes_have_two_sockets_in_one_folder(tmp_path):
    one, two = tmp_path / "one", tmp_path / "two"
    one.mkdir()
    two.mkdir()
    first, second = agent_socket.socket_path(one, UID), agent_socket.socket_path(two, UID)
    assert first != second
    assert first.parent == second.parent == Path(f"/tmp/lado-{UID}")


def test_a_home_through_a_link_has_its_targets_socket(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (tmp_path / "link").symlink_to(home)
    assert agent_socket.socket_path(tmp_path / "link", UID) == agent_socket.socket_path(home, UID)


# The socket file.


def test_the_socket_is_the_owners_only_in_a_folder_of_the_owners_only(entry, path):
    assert entry.path == path
    assert stat.S_ISSOCK(path.lstat().st_mode)
    assert _mode(path) == 0o600
    assert _mode(path.parent) == 0o700
    assert entry.ours()
    assert [p.name for p in path.parent.iterdir()] == [path.name]  # no temporary name left


def test_every_path_is_not_found_before_the_routes(entry, path):
    status, headers, body = ask(path, "GET", "/api/health")
    assert status == 404
    assert headers["Content-Type"] == "application/json"


def test_a_socket_left_by_a_killed_server_is_replaced(path):
    path.parent.mkdir(mode=0o700)
    left = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    left.bind(str(path))
    left.close()  # the file stays, nobody listens
    opened = agent_socket.Entry.open(path)
    try:
        assert opened.ours()
        assert ask(path, "GET", "/")[0] == 404
    finally:
        opened.close()


# The TCP listener only a caller opens (the tests' container backend).


def ask_tcp(address, method, route, headers=None):
    host, _, port = address.removeprefix("tcp://").rpartition(":")
    connection = http.client.HTTPConnection(host, int(port), timeout=5)
    try:
        connection.request(method, route, headers=headers or {})
        answer = connection.getresponse()
        return answer.status, json.loads(answer.read())
    finally:
        connection.close()


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "8.8.8.8", "localhost", "224.0.0.1", ""])
def test_listen_tcp_refuses(entry, host):
    """Refused before anything binds: a ValueError naming the address, not the OSError a
    bind of a foreign address would give, and no listener kept."""
    with pytest.raises(ValueError, match=re.escape(repr(host))):
        entry.listen_tcp(host)
    assert entry._tcp is None


def test_listen_tcp_on_loopback(entry, path):
    address = entry.listen_tcp("127.0.0.1")
    assert address.startswith("tcp://127.0.0.1:")
    port = int(address.rsplit(":", 1)[1])
    assert port > 0
    # The same routes and checks as the socket: a request without a token is refused.
    headers = {"Lado-Api-Version": "1"}
    assert ask_tcp(address, "POST", "/hook/event", headers) == (401, {"error": "no agent token"})
    assert ask_tcp(address, "GET", "/api/health")[0] == 404
    entry.stopping()
    assert ask_tcp(address, "POST", "/hook/event", headers) == (
        503,
        {"error": agent_client.STOPPING},
    )
    entry.close()
    with pytest.raises(ConnectionRefusedError):
        socket.create_connection(("127.0.0.1", port), timeout=2).close()


def test_listen_tcp_once_per_entry(entry):
    entry.listen_tcp("127.0.0.1")
    with pytest.raises(ValueError, match="already"):
        entry.listen_tcp("127.0.0.1")


def test_no_product_caller_of_listen_tcp():
    """Only the tests open the TCP listener: no module of LADO calls `listen_tcp`."""
    import ast

    callers = []
    for source in sorted(Path(lado.__file__).parent.rglob("*.py")):
        for node in ast.walk(ast.parse(source.read_text())):
            if isinstance(node, ast.Attribute) and node.attr == "listen_tcp":
                callers.append(f"{source.name}: {ast.unparse(node)}")
    assert callers == []


def test_close_removes_the_socket_and_keeps_the_folder(path):
    opened = agent_socket.Entry.open(path)
    opened.close()
    assert not path.exists()
    assert path.parent.is_dir()


def test_close_keeps_a_file_put_at_the_path_since(path):
    opened = agent_socket.Entry.open(path)
    path.unlink()
    path.write_text("someone else's")
    assert not opened.ours()
    opened.close()
    assert path.read_text() == "someone else's"


def test_a_folder_that_is_a_link_refuses_the_entry(short, path):
    (short / "elsewhere").mkdir()
    path.parent.symlink_to(short / "elsewhere")
    with pytest.raises(agent_socket.UnsafeTempDir, match=f"^{path.parent} is a link$"):
        agent_socket.Entry.open(path)
    assert list((short / "elsewhere").iterdir()) == []


def test_the_client_knows_the_protocols_version():
    assert agent_client.API_VERSION == 1


# The request checks: route, version, token, length, body, launch, in this order.


@pytest.fixture
def lead(repo, fake_tmux):
    """Session "s" on Claude Code with a worker w1; the supervisor's turn has started."""
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    agent_helpers.forget_tasks("s")
    instance = state.get_agent("s", "supervisor").instance
    call = HookCall("UserPromptSubmit", "s", "supervisor", instance, "{}", time.monotonic(), 0)
    assert agent_api.hook_event(_token(), call) is None
    return instance


def _token(agent="supervisor", instance=None):
    return agent_token.mint("s", agent, instance or state.get_agent("s", agent).instance)


@pytest.fixture
def no_reads(monkeypatch):
    """lado.db may not be opened."""

    def refuse():
        raise AssertionError("lado.db was opened")

    monkeypatch.setattr(state, "_open", refuse)


def _identity(token) -> dict:
    """The headers that name a request's agent, as its client sends them: the token's own
    session, agent and launch; none for a token that names none."""
    try:
        claims = agent_token.verify(token) if token else None
    except agent_token.Refused:
        claims = None
    names = ("Lado-Session", "Lado-Agent", "Lado-Instance")
    return (
        {n: urllib.parse.quote(v, safe="") for n, v in zip(names, claims, strict=True)}
        if claims
        else {}
    )


def _headers(token=None, version="1", age="0", wait="5", event=None, **more):
    """A request's headers, naming the token's agent; a hook's event of its own id unless
    `event` names one."""
    headers = {
        "Lado-Api-Version": version,
        "Lado-Age": age,
        "Lado-Wait": wait,
        "Lado-Event-Id": event or secrets.token_hex(16),
        **_identity(token),
        **more,
    }
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    return {name: value for name, value in headers.items() if value is not None}


def call(path, method, route, token=None, body=None, **headers):
    """(status, JSON answer) of a request; `body` a dict sent as JSON, or bytes as they are."""
    data = json.dumps(body).encode() if isinstance(body, dict) else body
    status, answer_headers, said = ask(path, method, route, _headers(token, **headers), data)
    assert answer_headers["Lado-Api-Version"] == str(agent_client.API_VERSION)
    assert answer_headers["Content-Type"] == "application/json"
    return status, json.loads(said)


def raw(path, request: bytes, timeout=5) -> tuple[int, dict]:
    """The status and JSON answer of a request written as bytes, on a connection of its own."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        sock.connect(str(path))
        sock.sendall(request)
        said = b""
        while b"\r\n\r\n" not in said:
            chunk = sock.recv(65536)
            assert chunk, said
            said += chunk
        head, _, rest = said.partition(b"\r\n\r\n")
        length = int(
            next(h for h in head.split(b"\r\n") if h.lower().startswith(b"content-length:")).split(
                b":"
            )[1]
        )
        while len(rest) < length:
            rest += sock.recv(65536)
        return int(head.split()[1]), json.loads(rest)


def _hook_body(**fields):
    return {"native": "Stop", "payload": "{}", "snapshot": None, **fields}


def _log(home):
    path = home / "hooks.log"
    return path.read_text().splitlines() if path.exists() else []


def _journal(home):
    path = home / "errors.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


@pytest.mark.usefixtures("no_reads")
@pytest.mark.parametrize(
    ("method", "route"),
    [("GET", "/api/health"), ("GET", "/"), ("POST", "/hook/eventx"), ("GET", "/hook/event")],
)
def test_an_unknown_route_is_not_found_whatever_else_comes(entry, path, method, route):
    assert call(path, method, route, version="7", body=b"{") == (404, {"error": "not found"})


@pytest.mark.usefixtures("no_reads")
@pytest.mark.parametrize("version", [None, "0", "2", "1.0", "-1", "1 ", "+1", ""])
@pytest.mark.parametrize("with_token", [False, True])
def test_a_version_not_served_is_refused_naming_the_served_one(
    lado_home, entry, path, version, with_token
):
    token = agent_token.mint("s", "supervisor", "i") if with_token else None
    status, said = call(path, "GET", "/mcp/tools", token, version=version)
    assert (status, said) == (409, {"error": "unsupported version", "versions": [1]})
    assert _log(lado_home) == []


@pytest.mark.usefixtures("lead")
def test_the_version_before_the_servers_is_served(entry, path, monkeypatch):
    monkeypatch.setattr(agent_client, "API_VERSION", 2)
    for version in ("1", "2"):
        assert call(path, "GET", "/mcp/tools", _token(), version=version)[0] == 200
    status, said = call(path, "GET", "/mcp/tools", _token(), version="3")
    assert (status, said) == (409, {"error": "unsupported version", "versions": [2, 1]})


@pytest.mark.parametrize(
    ("authorization", "reason"),
    [
        (None, "no agent token"),
        ("Basic eDp5", "no agent token"),
        ("Bearer ", "no agent token"),
        ("Bearer", "no agent token"),
        ("Bearer v1.abc", "malformed"),
        ("Bearer v2.{key}.e30.x", "unknown version"),
        ("Bearer v1.0123456789abcdef.e30.x", "unknown key"),
        ("Bearer {forged}", "bad signature"),
    ],
)
def test_a_token_not_of_lados_key_is_refused_before_any_read(
    lado_home, entry, path, monkeypatch, authorization, reason
):
    token = agent_token.mint("s", "supervisor", "i")
    key = token.split(".")[1]
    forged = token[:-1] + ("A" if token[-1] != "A" else "B")
    monkeypatch.setattr(state, "_open", lambda: pytest.fail("lado.db was opened"))
    headers = {"Lado-Api-Version": "1"}
    if authorization is not None:
        headers["Authorization"] = authorization.format(token=token, key=key, forged=forged)
    for route, method in (("/mcp/tools", "GET"), ("/mcp/ready", "POST")):
        status, _, said = ask(path, method, route, headers, b"{}" if method == "POST" else None)
        assert (status, json.loads(said)) == (401, {"error": reason})
    lines = _log(lado_home)
    assert len(lines) == 2
    assert lines[0].startswith(f"agent-api /mcp/tools: agent token refused: {reason}")
    assert all(token not in line and forged not in line for line in lines)
    assert all(token not in json.dumps(line) for line in _journal(lado_home))


def test_a_token_of_another_launch_is_refused_and_changes_nothing(lead, lado_home, entry, path):
    before = (state.get_agent("s", "supervisor"), state.list_events("s"))
    old = _token(instance="an-earlier-launch")
    status, said = call(path, "POST", "/hook/event", old, _hook_body())
    assert (status, said) == (401, {"error": "another launch"})
    assert (state.get_agent("s", "supervisor"), state.list_events("s")) == before
    assert _log(lado_home)[-1] == "agent-api /hook/event: agent token refused: another launch"
    assert old not in (lado_home / "hooks.log").read_text()
    assert _journal(lado_home)[-1]["where"] == "agent-api:token"


def _remove_keys():
    for key in agent_token.keys_dir().iterdir():
        key.unlink()


def _hooks_refused(agent="w1"):
    return [e for e in state.list_events("s") if e.agent == agent and e.kind == "hooks_refused"]


def _w1_with_a_typed_message():
    state.set_status("s", "w1", state.IDLE)
    runtime.send_message("s", "supervisor", "w1", "ping")


def test_a_hook_whose_key_is_gone_marks_its_launch_once(lead, lado_home, entry, path):
    _w1_with_a_typed_message()
    token = _token("w1")
    names = _identity(token)  # as its client names them, without the key
    _remove_keys()
    for _ in range(2):
        status, said = call(path, "POST", "/hook/event", token, _hook_body(), **names)
        assert (status, said) == (401, {"error": "unknown key"})
    [notice] = _hooks_refused()
    assert notice.detail == runtime.refused_notice("w1", runtime.KEY_GONE)
    [ping] = [m for m in state.list_messages("s") if m.summary == "ping"]
    assert ping.state == state.FAILED
    # One journal line for the launch, under its names.
    assert [(j["where"], j["agent"]) for j in _journal(lado_home)] == [("agent-api:token", "w1")]
    assert token not in json.dumps(_journal(lado_home))


def test_a_refused_mcp_call_or_an_invented_key_id_marks_nothing(lead, lado_home, entry, path):
    token = _token("w1")
    version, key_id, payload, mac = token.split(".")
    forged = ".".join((version, "0" * 16 if key_id != "0" * 16 else "1" * 16, payload, mac))
    status, _ = call(path, "POST", "/hook/event", forged, _hook_body(), **_identity(token))
    assert status == 401
    names = _identity(token)
    _remove_keys()
    assert call(path, "GET", "/mcp/tools", token, **names)[0] == 401
    assert _hooks_refused() == []
    assert len(_journal(lado_home)) == 2  # each refusal, as before


def test_an_earlier_launch_whose_key_is_gone_marks_nothing(lead, lado_home, entry, path):
    earlier = _token("w1", instance="earlier")
    names = _identity(earlier)
    _remove_keys()
    status, said = call(path, "POST", "/hook/event", earlier, _hook_body(), **names)
    assert (status, said) == (401, {"error": "unknown key"})
    assert _hooks_refused() == []


def test_a_version_not_served_with_a_valid_token_of_the_launch_marks_it(
    lead, lado_home, entry, path
):
    _w1_with_a_typed_message()
    status, _ = call(path, "POST", "/hook/event", _token("w1"), _hook_body(), version="7")
    assert status == 409
    [notice] = _hooks_refused()
    assert notice.detail == runtime.refused_notice("w1", runtime.VERSION_REFUSED)
    assert [m.state for m in state.list_messages("s") if m.summary == "ping"] == [state.FAILED]
    # Of an earlier launch, or of `lado mcp`, it marks nothing.
    earlier = _token("supervisor", instance="earlier")
    assert call(path, "POST", "/hook/event", earlier, _hook_body(), version="7")[0] == 409
    assert call(path, "GET", "/mcp/tools", _token(), version="7")[0] == 409
    assert _hooks_refused("supervisor") == []


_ROUTES = [
    ("POST", "/hook/event", _hook_body()),
    ("POST", "/hook/done", {"native": "Stop", "answer": None, "failure": None}),
    ("GET", "/mcp/tools", None),
    ("POST", "/mcp/ready", {}),
]


@pytest.mark.usefixtures("no_reads")
@pytest.mark.parametrize(("method", "route", "body"), _ROUTES)
@pytest.mark.parametrize("missing", ["Lado-Session", "Lado-Agent", "Lado-Instance"])
def test_a_request_that_names_no_agent_is_refused_before_any_read(
    lado_home, entry, path, method, route, body, missing
):
    token = agent_token.mint("s", "supervisor", "i")
    status, said = call(path, method, route, token, body, **{missing: None})
    assert (status, said) == (400, {"error": f"{missing}: missing"})


@pytest.mark.usefixtures("no_reads")
@pytest.mark.parametrize("value", ["%FF", "%zz", "a b", "%E2%82"])
def test_a_name_that_is_no_percent_encoded_text_is_refused(lado_home, entry, path, value):
    token = agent_token.mint("s", "supervisor", "i")
    status, said = call(path, "GET", "/mcp/tools", token, **{"Lado-Agent": value})
    assert (status, said) == (400, {"error": "Lado-Agent: not percent-encoded UTF-8"})


@pytest.mark.usefixtures("no_reads")
@pytest.mark.parametrize(
    ("method", "route", "body", "where"),
    [(*r, "hook") for r in _ROUTES[:2]] + [(*r, "mcp") for r in _ROUTES[2:]],
)
def test_another_agent_s_token_is_refused_under_the_request_s_agent(
    lado_home, entry, path, method, route, body, where
):
    token = agent_token.mint("s", "w1", "i1")
    names = {"Lado-Session": "s", "Lado-Agent": "w2", "Lado-Instance": "i2"}
    assert call(path, method, route, token, body, **names) == (401, {"error": "another launch"})
    assert _log(lado_home) == [f"{where} s/w2: agent token refused: another launch"]
    [line] = _journal(lado_home)
    assert (line["where"], line["session"], line["agent"]) == (f"{where}:token", "s", "w2")


@pytest.mark.usefixtures("no_reads")
def test_another_launch_of_the_same_agent_by_its_names_is_refused(lado_home, entry, path):
    token = agent_token.mint("s", "w1", "i1")
    names = {"Lado-Session": "s", "Lado-Agent": "w1", "Lado-Instance": "i2"}
    assert call(path, "GET", "/mcp/tools", token, **names) == (401, {"error": "another launch"})


def test_names_of_any_text_are_compared_decoded(lado_home, entry, path):
    token = agent_token.mint("проект 1", "w/1", "i1")
    assert call(path, "GET", "/mcp/tools", token) == (200, {"tool_set": "none", "folders": None})


@pytest.mark.usefixtures("lead")
def test_an_agent_without_a_row_goes_on_as_in_one_process(entry, path):
    ghost = agent_token.mint("s", "ghost", "i")
    assert call(path, "GET", "/mcp/tools", ghost) == (200, {"tool_set": "none", "folders": None})
    assert call(path, "POST", "/hook/event", ghost, _hook_body()) == (200, {"answer": None})


@pytest.mark.usefixtures("no_reads")
def test_a_body_over_the_cap_is_refused_before_it_is_sent(lado_home, entry, path):
    token = agent_token.mint("s", "supervisor", "i")
    request = (
        f"POST /hook/event HTTP/1.1\r\nHost: x\r\nLado-Api-Version: 1\r\nLado-Age: 0\r\n"
        f"Authorization: Bearer {token}\r\n{_identity_lines(token)}"
        f"Content-Length: {agent_socket.MAX_BODY + 1}\r\n\r\n"
    ).encode()
    began = time.monotonic()
    assert raw(path, request, timeout=1) == (413, {"error": "body over 8388608 bytes"})
    assert time.monotonic() - began < 1


def _identity_lines(token) -> str:
    return "".join(f"{name}: {value}\r\n" for name, value in _identity(token).items())


def _request(token, length_lines, body=b""):
    return (
        f"POST /mcp/ready HTTP/1.1\r\nHost: x\r\nLado-Api-Version: 1\r\n"
        f"Authorization: Bearer {token}\r\n{_identity_lines(token)}{length_lines}\r\n"
    ).encode() + body


@pytest.mark.usefixtures("no_reads")
@pytest.mark.parametrize(
    ("length_lines", "error"),
    [
        ("", "Content-Length required"),
        ("Transfer-Encoding: chunked\r\n", "Content-Length required"),
        ("Content-Length: 2\r\nTransfer-Encoding: chunked\r\n", "Content-Length required"),
        ("Content-Length: -1\r\n", "Content-Length: not a number of bytes"),
        ("Content-Length: abc\r\n", "Content-Length: not a number of bytes"),
    ],
)
def test_a_body_of_no_declared_length_is_refused(lado_home, entry, path, length_lines, error):
    token = agent_token.mint("s", "supervisor", "i")
    assert raw(path, _request(token, length_lines, b"{}")) == (400, {"error": error})


@pytest.mark.usefixtures("no_reads")
def test_a_route_without_a_body_refuses_one(lado_home, entry, path):
    token = agent_token.mint("s", "supervisor", "i")
    status, said = call(path, "GET", "/mcp/tools", token, body=b"{}")
    assert (status, said) == (400, {"error": "body: none expected"})


@pytest.mark.usefixtures("no_reads")
@pytest.mark.parametrize(("route", "status"), [("GET /api/health", 404), ("POST /hook/event", 409)])
def test_a_refused_request_still_takes_its_body_before_it_answers(entry, path, route, status):
    """A client sends its body after its headers: a server that answered and closed before
    the body came would make that write fail, and the client never read the answer."""
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(5)
        sock.connect(str(path))
        sock.sendall(f"{route} HTTP/1.1\r\nHost: x\r\nContent-Length: 2\r\n\r\n".encode())
        time.sleep(0.3)  # the server has seen the headers by now
        sock.sendall(b"{}")
        said = sock.recv(65536)
    assert said.startswith(f"HTTP/1.1 {status} ".encode())


_FINGERPRINT = {"head": "a", "branch": None, "main": ["main", None], "refs": {}, "files": {}}


@pytest.mark.usefixtures("no_reads")
@pytest.mark.parametrize(
    ("body", "headers", "field"),
    [
        (b"\xff\xfe", {}, "body"),
        (b"{", {}, "body"),
        (b'{"native": NaN}', {}, "body"),
        (b"[]", {}, "body"),
        ({"payload": "{}", "snapshot": None}, {}, "native"),
        (_hook_body(extra=1), {}, "extra"),
        (_hook_body(payload=3), {}, "payload"),
        (_hook_body(snapshot={"other": 1}), {}, "snapshot"),
        (_hook_body(snapshot={"failed": 1}), {}, "snapshot.failed"),
        (
            _hook_body(snapshot={"fingerprint": {**_FINGERPRINT, "x": 1}}),
            {},
            "snapshot.fingerprint.x",
        ),
        (
            _hook_body(snapshot={"fingerprint": {**_FINGERPRINT, "head": 1}}),
            {},
            "snapshot.fingerprint.head",
        ),
        (
            _hook_body(snapshot={"fingerprint": {**_FINGERPRINT, "main": ["m"]}}),
            {},
            "snapshot.fingerprint.main",
        ),
        (
            _hook_body(snapshot={"fingerprint": {**_FINGERPRINT, "files": {"a": 1}}}),
            {},
            "snapshot.fingerprint.files",
        ),
        (_hook_body(), {"age": None}, "Lado-Age"),
        (_hook_body(), {"age": "nan"}, "Lado-Age"),
        (_hook_body(), {"age": "inf"}, "Lado-Age"),
        (_hook_body(), {"age": "-1"}, "Lado-Age"),
        (_hook_body(), {"age": "abc"}, "Lado-Age"),
    ],
)
def test_a_body_of_another_shape_is_refused_naming_its_field(
    lado_home, entry, path, body, headers, field
):
    token = agent_token.mint("s", "supervisor", "i")
    status, said = call(path, "POST", "/hook/event", token, body, **headers)
    assert status == 400
    assert said["error"].startswith(f"{field}: "), said


@pytest.mark.usefixtures("no_reads")
@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"native": "Stop", "answer": None}, "failure"),
        ({"native": "Stop", "answer": {"provider": "claude"}, "failure": None}, "answer.where"),
        ({"native": "Stop", "answer": "x", "failure": None}, "answer"),
        ({"native": "Stop", "answer": None, "failure": 1}, "failure"),
    ],
)
def test_a_done_of_another_shape_is_refused_naming_its_field(lado_home, entry, path, body, field):
    token = agent_token.mint("s", "supervisor", "i")
    status, said = call(path, "POST", "/hook/done", token, body)
    assert status == 400
    assert said["error"].startswith(f"{field}: "), said


@pytest.mark.usefixtures("no_reads")
def test_ready_takes_an_empty_object_only(lado_home, entry, path):
    token = agent_token.mint("s", "supervisor", "i")
    assert call(path, "POST", "/mcp/ready", token, {"x": 1})[1] == {"error": "x: unknown field"}


# The routes call the server half as one process does.


def _messages():
    return [(m.summary, m.printed_at is not None) for m in state.list_messages("s")]


def test_a_turn_end_answers_as_in_one_process_and_its_done_marks_the_print(lead, entry, path):
    runtime.send_message("s", "w1", "supervisor", "report")
    status, said = call(path, "POST", "/hook/event", _token(), _hook_body(), age="0.25")
    assert status == 200
    answer = said["answer"]
    assert json.loads(answer["output"]) == {"decision": "block", "reason": "[from w1] report"}
    assert (answer["provider"], answer["where"]) == ("claude", "turn_end")
    assert _messages() == [("report", False)]
    done = {
        "native": "Stop",
        "answer": {"provider": "claude", "where": "turn_end"},
        "failure": None,
    }
    assert call(path, "POST", "/hook/done", _token(), done, age="0.5") == (200, {})
    assert _messages() == [("report", True)]


_DONE = {"native": "Stop", "answer": {"provider": "claude", "where": "turn_end"}, "failure": None}


def _by_summary() -> dict:
    return {m.summary: m for m in state.list_messages("s")}


def test_a_late_done_marks_only_the_messages_its_kept_answer_carried(lead, entry, path):
    runtime.send_message("s", "w1", "supervisor", "report")
    first = secrets.token_hex(16)
    status, said = call(path, "POST", "/hook/event", _token(), _hook_body(), event=first)
    assert said["answer"]["messages"] == [_by_summary()["report"].id]
    state.confirm_channel("s", "supervisor", state.HOOK_OUTPUT)  # the turn went on from it
    runtime.send_message("s", "w1", "supervisor", "later")
    status, said = call(path, "POST", "/hook/event", _token(), _hook_body())
    assert said["answer"]["messages"] == [_by_summary()["later"].id]
    # The first hook's confirmation, late: its event's id names the answer it printed.
    assert call(path, "POST", "/hook/done", _token(), _DONE, event=first) == (200, {})
    assert _by_summary()["later"].printed_at is None


def test_a_done_whose_kept_answer_has_no_ids_marks_by_the_hook_s_start(lead, entry, path):
    """An answer kept before the ids were: what was handed over since the hook began."""
    runtime.send_message("s", "w1", "supervisor", "report")
    event = secrets.token_hex(16)
    status, said = call(path, "POST", "/hook/event", _token(), _hook_body(), event=event)
    old = {"answer": {k: v for k, v in said["answer"].items() if k != "messages"}}
    with state.connect() as db:
        db.execute("UPDATE agent_requests SET answer = ? WHERE id = ?", (json.dumps(old), event))
    assert call(path, "POST", "/hook/done", _token(), _DONE, event=event, age="5") == (200, {})
    assert _by_summary()["report"].printed_at is not None


def test_a_done_with_a_failure_is_journaled_and_its_messages_wait(lead, lado_home, entry, path):
    runtime.send_message("s", "w1", "supervisor", "report")
    assert call(path, "POST", "/hook/event", _token(), _hook_body())[0] == 200
    done = {
        "native": "Stop",
        "answer": {"provider": "claude", "where": "turn_end"},
        "failure": "broken pipe",
    }
    # Lado-Age counts from the hook's start, before its event was sent.
    assert call(path, "POST", "/hook/done", _token(), done, age="5") == (200, {})
    [line] = _journal(lado_home)
    assert (line["where"], line["type"]) == (
        "hook:turn_end",
        "lado.server.agent_socket.ClientFailure",
    )
    [report] = state.list_messages("s")
    assert (report.channel, report.printed_at) == (state.TYPED, None)


def test_the_tool_set_and_the_folders_are_the_agent_rows(lead, entry, path):
    me = state.get_agent("s", "supervisor")
    expected = {"tool_set": agent_api.tool_set(me), "folders": artifacts.folders(me)}
    assert call(path, "GET", "/mcp/tools", _token()) == (200, expected)
    assert expected["folders"]["cwd"] == me.cwd
    assert expected["folders"]["home"] == str(state.home())


def test_ready_records_the_launchs_listing(lead, entry, path):
    assert call(path, "POST", "/mcp/ready", _token(), {}) == (200, {})
    ready = [e for e in state.list_events("s") if e.kind == state.MCP_READY]
    assert [(e.agent, e.detail) for e in ready] == [("supervisor", lead)]


HANDSHAKE = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "test", "version": "1"},
}
TOOLS_LIST = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}


def _answer_body(request=TOOLS_LIST, initialize=HANDSHAKE) -> dict:
    return {"request": request, "initialize": initialize}


def _names(said: dict) -> set[str]:
    [listed] = said["messages"]
    return {tool["name"] for tool in listed["result"]["tools"]}


def test_the_housekeeping_is_answered_by_the_sdk_of_the_agent_s_tool_set(lead, entry, path):
    status, said = call(path, "POST", "/mcp/answer", _token("w1"), _answer_body())
    assert status == 200
    assert said["messages"] == mcp_server.answer(mcp_server.build("s", "w1"), TOOLS_LIST, HANDSHAKE)
    assert "spawn_worker" not in _names(said)
    status, said = call(path, "POST", "/mcp/answer", _token(), _answer_body())
    assert "spawn_worker" in _names(said)


def test_an_initialize_is_answered_naming_the_agent(lead, entry, path):
    initialize = {"jsonrpc": "2.0", "id": "i", "method": "initialize", "params": HANDSHAKE}
    status, said = call(path, "POST", "/mcp/answer", _token("w1"), _answer_body(initialize, None))
    assert status == 200
    [initialized] = said["messages"]
    assert initialized["result"]["instructions"] == mcp_stdio.instructions("s", "w1")


@pytest.mark.parametrize(
    ("body", "error"),
    [
        (
            _answer_body({**TOOLS_LIST, "method": "tools/call"}),
            "request: tools/call is a tool call: /mcp/call",
        ),
        (
            _answer_body({"jsonrpc": "2.0", "method": "tools/list"}),
            "request: not a request with an id",
        ),
        (
            _answer_body({"jsonrpc": "2.0", "id": 3, "result": {}}),
            "request: not a request with a method",
        ),
        (_answer_body({**TOOLS_LIST, "id": True}), "request: not a request with an id"),
        (_answer_body({**TOOLS_LIST, "id": 1.5}), "request: not a request with an id"),
        (_answer_body([TOOLS_LIST]), "request: not an object"),
        (_answer_body(initialize=[]), "initialize: not an object or null"),
        ({"request": TOOLS_LIST}, "initialize: missing"),
        ({**_answer_body(), "more": 1}, "more: unknown field"),
        (_answer_body({**TOOLS_LIST, "jsonrpc": "1.0"}), "request: not a request the SDK reads"),
    ],
)
def test_a_request_that_is_no_request_but_a_call_is_refused_naming_it(
    lead, entry, path, body, error
):
    assert call(path, "POST", "/mcp/answer", _token(), body) == (400, {"error": error})


def test_a_request_outside_the_housekeeping_gets_the_sdk_s_own_answer(lead, entry, path):
    """A front relays every request: the server's SDK answers or refuses it."""
    from lado import mcp_server

    server = mcp_server.build("s", "w1")
    for request in (
        {"jsonrpc": "2.0", "id": 5, "method": "resources/read", "params": {"uri": "lado://x"}},
        {"jsonrpc": "2.0", "id": 6, "method": "no/such/method"},
    ):
        status, said = call(path, "POST", "/mcp/answer", _token("w1"), _answer_body(request))
        assert status == 200, said
        assert said["messages"] == mcp_server.answer(server, request, HANDSHAKE)
        assert "error" in said["messages"][-1]


def test_a_value_error_while_building_is_the_server_s_failure_not_the_request_s(
    lead, lado_home, entry, path, monkeypatch, capsys
):
    def build(session, agent, instance="", carry=True):
        raise ValueError("a mistake of LADO's")

    monkeypatch.setattr(agent_api, "_built", {})
    monkeypatch.setattr(mcp_server, "build", build)
    status, said = call(path, "POST", "/mcp/answer", _token(), _answer_body())
    assert (status, said) == (500, {"error": "internal error"})
    assert _journal(lado_home)[-1]["where"] == "agent-api:/mcp/answer"
    assert "a mistake of LADO's" in capsys.readouterr().err


def test_an_answer_for_another_launch_is_refused(lead, entry, path):
    old = _token("w1", instance="0" * 12)
    status, said = call(path, "POST", "/mcp/answer", old, _answer_body())
    assert (status, said["error"]) == (401, "another launch")


@pytest.fixture
def builds(monkeypatch):
    """The SDK servers built for the answers, by session and agent, none kept from before."""
    monkeypatch.setattr(agent_api, "_built", {})
    built, real = [], mcp_server.build

    def build(session, agent, instance="", carry=True):
        built.append((session, agent))
        return real(session, agent, instance, carry)

    monkeypatch.setattr(mcp_server, "build", build)
    return built


def test_the_agent_s_sdk_server_is_built_once_a_launch(lead, entry, path, builds):
    for _ in range(3):
        assert call(path, "POST", "/mcp/answer", _token("w1"), _answer_body())[0] == 200
    assert builds == [("s", "w1")]
    with state.connect() as db:  # w1 launched again
        db.execute("UPDATE agents SET instance = 'next' WHERE session = 's' AND name = 'w1'")
    assert call(path, "POST", "/mcp/answer", _token("w1"), _answer_body())[0] == 200
    assert builds == [("s", "w1"), ("s", "w1")]
    assert list(agent_api._built) == [("s", "w1")]


def test_the_sdk_server_of_an_agent_gone_is_dropped_with_the_next_build(lead, entry, path, builds):
    assert call(path, "POST", "/mcp/answer", _token("w1"), _answer_body())[0] == 200
    with state.connect() as db:
        db.execute("DELETE FROM agents WHERE session = 's' AND name = 'w1'")
    assert call(path, "POST", "/mcp/answer", _token(), _answer_body())[0] == 200
    assert list(agent_api._built) == [("s", "supervisor")]


def test_the_server_s_chores_drop_the_sdk_servers_of_agents_gone(lead, entry, path, builds):
    for agent in ("w1", "supervisor"):
        assert call(path, "POST", "/mcp/answer", _token(agent), _answer_body())[0] == 200
    with state.connect() as db:
        db.execute("DELETE FROM agents WHERE session = 's' AND name = 'w1'")
    server_run.drop_built()  # with no build of another agent
    assert list(agent_api._built) == [("s", "supervisor")]


def test_an_error_of_the_server_half_is_journaled_never_told(
    lead, lado_home, entry, path, monkeypatch, capsys
):
    def broken(token, hook, **kwargs):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(agent_api, "hook_event", broken)
    status, said = call(path, "POST", "/hook/event", _token(), _hook_body())
    assert (status, said) == (500, {"error": "internal error"})
    assert _journal(lado_home)[-1]["where"] == "agent-api:/hook/event"
    assert "secret detail" in capsys.readouterr().err


def test_an_error_reading_the_launch_is_answered_and_journaled(
    lead, lado_home, entry, path, monkeypatch, capsys
):
    def locked(session, agent):
        raise sqlite3.OperationalError("database is locked")

    token = _token()
    monkeypatch.setattr(state, "get_agent", locked)
    status, said = call(path, "POST", "/hook/event", token, _hook_body())
    assert (status, said) == (500, {"error": "internal error"})
    assert _journal(lado_home)[-1]["where"] == "agent-api:/hook/event"
    assert "database is locked" in capsys.readouterr().err


def test_an_event_the_server_could_not_process_is_503_and_keeps_no_id(
    lead, lado_home, entry, path, monkeypatch
):
    """A failure outside the event's handling (lado.agent_api.NotProcessed): the client tries
    it again, then queues it."""
    runtime.send_message("s", "w1", "supervisor", "report")
    real = state.transaction

    def busy():
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(state, "transaction", busy)
    event = secrets.token_hex(16)
    status, said = call(path, "POST", "/hook/event", _token(), _hook_body(), event=event)
    assert (status, said) == (503, {"error": "event not processed"})
    assert state.stored_request("s", "supervisor", lead, event, state.HOOK_REQUEST) is None
    assert [line["where"] for line in _journal(lado_home)] == ["server:agent-api"]
    # Tried again once the database is free: processed once.
    monkeypatch.setattr(state, "transaction", real)
    status, said = call(path, "POST", "/hook/event", _token(), _hook_body(), event=event)
    assert status == 200 and "report" in said["answer"]["output"]


def test_an_event_the_server_could_not_read_its_id_for_is_503(
    lead, lado_home, entry, path, monkeypatch
):
    def locked(*args):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(state, "stored_request", locked)
    status, said = call(path, "POST", "/hook/event", _token(), _hook_body())
    assert (status, said) == (503, {"error": "event not processed"})
    assert [line["where"] for line in _journal(lado_home)] == ["server:agent-api"]


@pytest.mark.usefixtures("no_reads")
def test_a_body_nested_too_deep_is_not_json(lado_home, entry, path):
    token = agent_token.mint("s", "supervisor", "i")
    status, said = call(path, "POST", "/hook/event", token, b"[" * 200000)
    assert (status, said) == (400, {"error": "body: not JSON"})


@pytest.mark.usefixtures("no_reads")
@pytest.mark.parametrize(
    ("header", "status", "error"),
    [
        ("Lado-Api-Version: " + "1" * 5000, 409, "unsupported version"),
        ("Content-Length: " + "9" * 5000, 413, "body over 8388608 bytes"),
        ("Lado-Age: " + "9" * 400, 400, "Lado-Age: not a number of seconds"),
    ],
)
def test_a_number_of_too_many_digits_is_refused_as_such(
    lado_home, entry, path, header, status, error
):
    token = agent_token.mint("s", "supervisor", "i")
    lines = {"Lado-Api-Version": "Lado-Api-Version: 1", "Lado-Age": "Lado-Age: 0"}
    lines["Content-Length"] = "Content-Length: 2"
    lines[header.split(":")[0]] = header
    request = (
        "POST /hook/event HTTP/1.1\r\nHost: x\r\n"
        f"Authorization: Bearer {token}\r\n{_identity_lines(token)}"
        + "".join(f"{line}\r\n" for line in lines.values())
    ).encode() + b"\r\n{}"
    said = raw(path, request)
    assert said[0] == status
    assert said[1]["error"] == error


def test_a_client_gone_during_its_call_leaves_no_trace(lead, entry, path, monkeypatch, capsys):
    release, entered, done = threading.Event(), threading.Event(), threading.Event()
    real = agent_api.hook_event

    def waits(token, hook, **kwargs):
        entered.set()
        assert release.wait(10)
        try:
            return real(token, hook, **kwargs)
        finally:
            done.set()

    monkeypatch.setattr(agent_api, "hook_event", waits)
    runtime.send_message("s", "w1", "supervisor", "report")  # an answer to write
    data = json.dumps(_hook_body()).encode()
    head = (
        f"POST /hook/event HTTP/1.1\r\nHost: x\r\nLado-Api-Version: 1\r\nLado-Age: 0\r\n"
        f"Lado-Wait: 5\r\nLado-Event-Id: {secrets.token_hex(16)}\r\n"
        f"Authorization: Bearer {_token()}\r\n{_identity_lines(_token())}"
        f"Content-Length: {len(data)}\r\n\r\n"
    ).encode()
    gone = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    gone.connect(str(path))
    gone.sendall(head + data)
    assert entered.wait(5)
    gone.close()
    release.set()
    assert done.wait(5)
    time.sleep(0.3)  # the answer's write and the connection's end
    assert "Traceback" not in capsys.readouterr().err
    assert _answers(path)


def test_the_listener_takes_a_burst_of_connections():
    assert agent_socket._Listener.request_queue_size >= 128


def test_a_connection_serves_requests_one_after_another(lead, entry, path):
    connection = Connection(path)
    try:
        for _ in range(3):
            connection.request("GET", "/mcp/tools", headers=_headers(_token()))
            answer = connection.getresponse()
            assert answer.status == 200
            answer.read()
    finally:
        connection.close()


# No connection holds up another.


def _within(seconds, ask_it):
    began = time.monotonic()
    said = ask_it()
    assert time.monotonic() - began < seconds
    return said


def test_a_request_sent_halfway_does_not_delay_another(lead, entry, path):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as slow:
        slow.connect(str(path))
        slow.sendall(b"POST /hook/event HTTP/1.1\r\nLado-Api")
        status, _ = _within(1, lambda: call(path, "POST", "/mcp/ready", _token(), {}))
        assert status == 200


def test_a_call_that_waits_does_not_delay_another(lead, entry, path, monkeypatch):
    release, entered = threading.Event(), threading.Event()

    def waits(token, hook, **kwargs):
        entered.set()
        assert release.wait(10)

    monkeypatch.setattr(agent_api, "hook_event", waits)
    first = {}
    waiting = threading.Thread(
        target=lambda: first.update(said=call(path, "POST", "/hook/event", _token(), _hook_body()))
    )
    waiting.start()
    try:
        assert entered.wait(5)
        tools = _within(1, lambda: call(path, "GET", "/mcp/tools", _token()))
        assert tools[0] == 200
        assert waiting.is_alive()
    finally:
        release.set()
        waiting.join(5)
    assert first["said"] == (200, {"answer": None})


def test_an_answer_held_for_one_session_does_not_delay_another_s(
    lead, entry, path, builds, monkeypatch, tmp_path
):
    """The SDK servers kept for the answers are no lock of all sessions: one session's
    build or answer that hangs holds up no other's."""
    runtime.start_session(str(agent_helpers.init_repo(tmp_path / "other")), "t", None, "claude")
    release, entered = threading.Event(), threading.Event()
    real = mcp_server.build

    def build(session, agent, instance="", carry=True):
        if session == "s":
            entered.set()
            assert release.wait(10)
        return real(session, agent, instance, carry)

    monkeypatch.setattr(mcp_server, "build", build)
    first = {}
    held = threading.Thread(
        target=lambda: first.update(
            said=call(path, "POST", "/mcp/answer", _token(), _answer_body())
        )
    )
    held.start()
    try:
        assert entered.wait(5)
        other = agent_token.mint("t", "supervisor", state.get_agent("t", "supervisor").instance)
        said = _within(1, lambda: call(path, "POST", "/mcp/answer", other, _answer_body()))
        assert said[0] == 200
        assert held.is_alive()
    finally:
        release.set()
        held.join(10)
    assert first["said"][0] == 200


def test_a_client_that_stops_sending_is_closed_after_the_read_timeout(entry, path, monkeypatch):
    monkeypatch.setattr(agent_socket._Handler, "timeout", 0.5)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as slow:
        slow.settimeout(2)
        slow.connect(str(path))
        slow.sendall(b"POST /hook/event HTTP/1.1\r\nLado-Api")
        assert _within(2, lambda: slow.recv(1)) == b""  # closed by the server, no answer


# The check every CHECK_EVERY seconds.


def _answers(path):
    return ask(path, "GET", "/")[0] == 404


def test_a_removed_socket_is_made_again_by_one_check(entry, path, capsys):
    path.unlink()
    said = [None]
    agent_socket.check(entry, said)
    assert entry.ours()
    assert _mode(path) == 0o600
    assert _answers(path)
    assert said == [None]
    assert capsys.readouterr().err == ""


def test_another_file_at_the_path_is_replaced_by_our_socket(entry, path):
    path.unlink()
    path.write_text("not a socket")
    agent_socket.check(entry, [None])
    assert entry.ours()
    assert _answers(path)


def test_a_check_of_our_socket_changes_nothing(entry, path):
    before = path.lstat().st_ino
    agent_socket.check(entry, [None])
    assert path.lstat().st_ino == before


def test_a_folder_made_a_link_is_said_once_and_the_socket_made_after_it_is_fixed(
    lado_home, short, entry, path, capsys
):
    shutil.rmtree(path.parent)
    (short / "elsewhere").mkdir()
    path.parent.symlink_to(short / "elsewhere")
    said = [None]
    for _ in range(3):
        agent_socket.check(entry, said)
    err = capsys.readouterr().err.splitlines()
    assert len(err) == 1
    assert f"{path.parent} is a link" in err[0]
    journal = [line for line in _journal(lado_home) if line["where"] == "server:agent-socket"]
    assert len(journal) == 1
    assert path.parent.is_symlink()
    assert list((short / "elsewhere").iterdir()) == []

    path.parent.unlink()
    agent_socket.check(entry, said)
    agent_socket.check(entry, said)
    [again] = capsys.readouterr().err.splitlines()
    assert str(path) in again
    assert _mode(path.parent) == 0o700
    assert _answers(path)
    assert said == [None]


def test_watch_checks_until_stopped(entry, path, monkeypatch):
    monkeypatch.setattr(agent_socket, "CHECK_EVERY", 0.05)
    stop = threading.Event()
    watching = threading.Thread(target=agent_socket.watch, args=(entry, stop))
    watching.start()
    try:
        path.unlink()
        deadline = time.monotonic() + 5
        while not entry.ours():
            assert time.monotonic() < deadline
            time.sleep(0.02)
        assert _answers(path)
    finally:
        stop.set()
        watching.join(5)
    assert not watching.is_alive()


# The server's start (lado.server.run.serve) on a folder that is not the user's own.


def _free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.mark.parametrize("kind", ["link", "file", "owner"])
def test_the_server_refuses_to_start_on_a_folder_not_its_own(lado_home, short, monkeypatch, kind):
    from lado.runtime import LadoError
    from lado.server import run as server_run

    uid = UID + 1 if kind == "owner" else UID
    root = short / f"lado-{uid}"
    (short / "elsewhere").mkdir()
    if kind == "link":
        root.symlink_to(short / "elsewhere")
        why = f"{root} is a link; LADO uses only a folder of your own there: remove the link and"
    elif kind == "file":
        root.write_text("mine")
        why = (
            f"{root} is not a folder; LADO uses only a folder of your own there: "
            "remove the file and"
        )
    else:
        root.mkdir()
        monkeypatch.setattr(os, "getuid", lambda: uid)
        why = (
            f"{root} belongs to uid {UID}; LADO never uses another user's folder: ask that user "
            "or the machine's administrator to remove it, then"
        )
    real = agent_socket.socket_path
    monkeypatch.setattr(
        agent_socket, "socket_path", lambda home, uid: real(home, uid, parent=str(short))
    )
    port = _free_port()
    with pytest.raises(LadoError) as refused:
        server_run.serve("127.0.0.1", port, False)
    assert str(refused.value) == f"cannot open the Agent API: {why} start the server again"
    assert not server_run.info_path().exists()
    with socket.socket() as again:
        again.bind(("127.0.0.1", port))  # the UI's port was never taken
    assert list((short / "elsewhere").iterdir()) == []
    if kind == "link":
        assert root.is_symlink()
    elif kind == "file":
        assert root.read_text() == "mine"
    else:
        assert list(root.iterdir()) == []


# A client's errors: POST /errors.


def _error_body(**fields):
    body = {
        "where": "hook:Stop",
        "lado": "0.49.0",
        "type": "OSError",
        "message": "stdin is gone",
        "traceback": "Traceback ...\nOSError: stdin is gone\n",
        "chain": [],
        "stack": ["lado/hook_entry.py:main:52"],
        "fingerprint": "0123456789abcdef",
        "provider": None,
        **fields,
    }
    return {name: value for name, value in body.items() if value != "<drop>"}


def test_a_client_s_error_is_one_journal_line_with_both_versions(lead, lado_home, entry, path):
    assert call(path, "POST", "/errors", _token("w1"), _error_body()) == (200, {})
    [line] = _journal(lado_home)
    assert line["lado"] == lado.__version__ and line["client_lado"] == "0.49.0"
    assert (line["session"], line["agent"]) == ("s", "w1")  # from the token
    assert (line["where"], line["type"], line["message"]) == (
        "hook:Stop",
        "OSError",
        "stdin is gone",
    )
    assert line["traceback"].endswith("OSError: stdin is gone\n")
    assert (line["stack"], line["fingerprint"], line["chain"]) == (
        ["lado/hook_entry.py:main:52"],
        "0123456789abcdef",
        [],
    )


def test_a_client_s_error_stays_out_of_the_statistics_when_sending_is_on(
    lead, lado_home, entry, path, telemetry_on
):
    telemetry.choose("on")
    assert call(path, "POST", "/errors", _token("w1"), _error_body(provider="claude"))[0] == 200
    [line] = _journal(lado_home)
    assert (line["where"], line["type"], line["provider"]) == ("hook:Stop", "OSError", "claude")
    assert telemetry.queued() == []


@pytest.mark.parametrize(
    "fields, error",
    [
        ({"where": "<drop>"}, "where: missing"),
        ({"session": "s"}, "session: unknown field"),
        ({"chain": "OSError"}, "chain: not a list of strings"),
        ({"provider": 1}, "provider: not a string or null"),
        ({"lado": None}, "lado: not a string"),
    ],
)
def test_a_malformed_error_report_is_refused_naming_its_field(
    lead, lado_home, entry, path, fields, error
):
    status, said = call(path, "POST", "/errors", _token("w1"), _error_body(**fields))
    assert (status, said) == (400, {"error": error})
    assert _journal(lado_home) == []


# The fields that go to the usage statistics carry the scrubbed form's shape only: no text,
# path or value of the client's can ride in them.
@pytest.mark.parametrize(
    "fields, error",
    [
        ({"type": "OSError: /Users/ann/secret"}, "type: not a type's name"),
        ({"chain": ["KeyError", "token=abc def"]}, "chain: not a list of types' names"),
        ({"chain": ["KeyError"] * 4}, "chain: not a list of types' names"),
        ({"stack": ["lado/hook_entry.py:main:52", "/Users/ann/x"]}, "stack: not LADO's frames"),
        ({"stack": ["stdin is gone"]}, "stack: not LADO's frames"),
        ({"fingerprint": "my secret value"}, "fingerprint: not 16 hex digits"),
        ({"where": "hook:" + "x" * 300}, "where: not a place of the client"),
        ({"where": "hook:/Users/ann/work token=abc def"}, "where: not a place of the client"),
        ({"where": "Stop"}, "where: not a place of the client"),
        ({"provider": "claude at /Users/ann"}, "provider: not a provider's name"),
        ({"lado": "0.49.0 token=abc /Users/ann"}, "lado: not a version"),
        ({"lado": "my secret"}, "lado: not a version"),
        ({"where": "secret:ghp_AbCdEf0123456789"}, "where: not a place of the client"),
        ({"where": "mcp:ghp_AbCdEf0123456789"}, "where: not a place of the client"),
        ({"where": "hook:" + "A" * 60}, "where: not a place of the client"),
        ({"stack": ["<external>"] * 201}, "stack: not LADO's frames"),
    ],
)
def test_an_error_report_whose_statistics_fields_carry_text_is_refused(
    lead, lado_home, entry, path, telemetry_on, fields, error
):
    telemetry.choose("on")
    status, said = call(path, "POST", "/errors", _token("w1"), _error_body(**fields))
    assert (status, said) == (400, {"error": error})
    assert telemetry.queued() == [] and _journal(lado_home) == []


def test_an_error_report_of_the_scrubbed_form_s_shapes_is_taken(lead, entry, path):
    body = _error_body(
        type="lado.agent_client.Failed",
        chain=["ConnectionRefusedError", "http.client.RemoteDisconnected"],
        stack=["<external>", "lado/server/agent_socket.py:<lambda>:12", "lado/a_b.py:<module>:1"],
        provider="fake-codex",
    )
    assert call(path, "POST", "/errors", _token("w1"), body) == (200, {})
    for where in ("hook:session.idle", "hook:SessionStart", "hook:turn_end", "mcp:cache"):
        assert call(path, "POST", "/errors", _token("w1"), _error_body(where=where))[0] == 200


# A stopping server.


@pytest.mark.usefixtures("no_reads")
def test_a_stopping_server_answers_503_before_any_other_check(entry, path):
    entry.stopping()
    for method, route, token in [
        ("POST", "/hook/event", None),
        ("GET", "/no/such/route", None),
        ("GET", "/mcp/tools", "not-a-token"),
    ]:
        status, headers, said = ask(
            path,
            method,
            route,
            {"Lado-Api-Version": "1", **({"Authorization": f"Bearer {token}"} if token else {})},
        )
        assert (status, json.loads(said)) == (503, {"error": "server stopping"})
        assert headers["Connection"] == "close"


@pytest.mark.usefixtures("no_reads")
def test_a_stopping_server_takes_the_declared_body_before_it_answers(entry, path):
    entry.stopping()
    body = json.dumps(_hook_body(payload="x" * 300_000)).encode()
    status, said = call(path, "POST", "/hook/event", "t", body)
    assert (status, said) == (503, {"error": "server stopping"})


def test_a_server_not_stopping_answers_as_before(lead, entry, path):
    assert call(path, "GET", "/mcp/tools", _token())[0] == 200


# The hook's deadline (Lado-Wait) and its event's id (Lado-Event-Id).


@pytest.mark.usefixtures("no_reads")
@pytest.mark.parametrize("route", ["/hook/event", "/hook/done"])
@pytest.mark.parametrize("wait", [None, "soon", "-1", "nan", "1" * 400])
def test_a_hook_s_request_without_a_valid_wait_is_refused_before_any_read(
    lado_home, entry, path, route, wait
):
    token = agent_token.mint("s", "supervisor", "i")
    body = _hook_body() if route == "/hook/event" else {"native": "Stop", "answer": None}
    if route == "/hook/done":
        body["failure"] = None
    status, said = call(path, "POST", route, token, body, wait=wait)
    assert status == 400
    assert said["error"].startswith("Lado-Wait: "), said


@pytest.mark.usefixtures("no_reads")
@pytest.mark.parametrize("event", [None, "abc", "0" * 31, "G" * 32, "0" * 33, "A" * 32])
def test_a_hook_event_without_a_valid_id_is_refused_before_any_read(lado_home, entry, path, event):
    token = agent_token.mint("s", "supervisor", "i")
    headers = _headers(token, event=event)
    if event is None:
        del headers["Lado-Event-Id"]
    status, _, said = ask(path, "POST", "/hook/event", headers, json.dumps(_hook_body()).encode())
    assert status == 400
    assert json.loads(said)["error"].startswith("Lado-Event-Id: ")


def _report_queued():
    runtime.send_message("s", "w1", "supervisor", "report")


def _sent_once():
    [report] = state.list_messages("s")
    return (report.state, report.attempts) == (state.SENT, 1)


def _counting(monkeypatch):
    """Count the server half's runs of a hook event."""
    runs, real = [], agent_api.hook_event

    def counted(token, hook, **kwargs):
        runs.append(hook.event_id)
        return real(token, hook, **kwargs)

    monkeypatch.setattr(agent_api, "hook_event", counted)
    return runs


def test_the_same_event_again_gets_the_stored_answer_and_applies_nothing(
    lead, entry, path, monkeypatch
):
    runs = _counting(monkeypatch)
    _report_queued()
    event = secrets.token_hex(16)
    first = call(path, "POST", "/hook/event", _token(), _hook_body(), event=event)
    assert first[0] == 200 and "report" in first[1]["answer"]["output"]
    again = call(path, "POST", "/hook/event", _token(), _hook_body(), event=event, age="3")
    assert again == first
    assert runs == [event]
    assert _sent_once()
    stored = state.stored_request("s", "supervisor", lead, event, state.HOOK_REQUEST)
    assert json.loads(stored) == first[1]


def _held(monkeypatch):
    """The server half of a hook event held until released: (entered, release)."""
    entered, release, real = threading.Event(), threading.Event(), agent_api.hook_event

    def held(token, hook, **kwargs):
        entered.set()
        assert release.wait(10)
        return real(token, hook, **kwargs)

    monkeypatch.setattr(agent_api, "hook_event", held)
    return entered, release


def _in_thread(ask_it) -> tuple[threading.Thread, dict]:
    said = {}
    thread = threading.Thread(target=lambda: said.update(said=ask_it()))
    thread.start()
    return thread, said


def test_a_repeat_while_the_event_is_processed_waits_for_its_answer(lead, entry, path, monkeypatch):
    entered, release = _held(monkeypatch)
    _report_queued()
    event = secrets.token_hex(16)
    first, said_first = _in_thread(
        lambda: call(path, "POST", "/hook/event", _token(), _hook_body(), event=event)
    )
    try:
        assert entered.wait(5)
        entered.clear()
        repeat, said_repeat = _in_thread(
            lambda: call(path, "POST", "/hook/event", _token(), _hook_body(), event=event)
        )
        time.sleep(0.2)
        assert repeat.is_alive() and not entered.is_set()  # it waits; the half runs once
    finally:
        release.set()
        first.join(5)
    repeat.join(5)
    assert said_first["said"][0] == 200 and "report" in said_first["said"][1]["answer"]["output"]
    assert said_repeat["said"] == said_first["said"]
    assert _sent_once()


def test_a_repeat_whose_wait_ends_first_is_told_the_event_is_in_progress(
    lead, entry, path, monkeypatch
):
    entered, release = _held(monkeypatch)
    event = secrets.token_hex(16)
    first, _ = _in_thread(
        lambda: call(path, "POST", "/hook/event", _token(), _hook_body(), event=event)
    )
    try:
        assert entered.wait(5)
        said = _within(
            0.5,
            lambda: call(
                path, "POST", "/hook/event", _token(), _hook_body(), event=event, wait="0.5"
            ),
        )
        assert said == (503, {"error": "event in progress"})
    finally:
        release.set()
        first.join(5)


def test_the_same_id_from_another_launch_is_that_launch_s_own_event(lead, entry, path, monkeypatch):
    event = secrets.token_hex(16)
    earlier = json.dumps({"answer": {"output": "old", "provider": "claude", "where": "turn_end"}})
    state.store_request("s", "supervisor", "an-earlier-launch", event, state.HOOK_REQUEST, earlier)
    _report_queued()
    status, said = call(path, "POST", "/hook/event", _token(), _hook_body(), event=event)
    assert status == 200 and "report" in said["answer"]["output"]
    assert _sent_once()


def test_an_event_whose_client_went_away_is_stored_and_its_repeat_gets_the_answer(
    lead, entry, path, monkeypatch
):
    entered, release = _held(monkeypatch)
    _report_queued()
    event = secrets.token_hex(16)
    data = json.dumps(_hook_body()).encode()
    head = (
        f"POST /hook/event HTTP/1.1\r\nHost: x\r\nLado-Api-Version: 1\r\nLado-Age: 0\r\n"
        f"Lado-Wait: 5\r\nLado-Event-Id: {event}\r\n"
        f"Authorization: Bearer {_token()}\r\n{_identity_lines(_token())}"
        f"Content-Length: {len(data)}\r\n\r\n"
    ).encode()
    gone = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    gone.connect(str(path))
    gone.sendall(head + data)
    assert entered.wait(5)
    gone.close()
    release.set()
    agent_helpers.wait_for(
        lambda: state.stored_request("s", "supervisor", lead, event, state.HOOK_REQUEST),
        "the event's row",
        "s",
        5,
    )
    entered.clear()
    status, said = call(path, "POST", "/hook/event", _token(), _hook_body(), event=event)
    assert status == 200 and "report" in said["answer"]["output"]
    assert not entered.is_set()  # answered from the row
    assert _sent_once()


def _session_start(path, wait):
    body = _hook_body(native="SessionStart", payload=json.dumps({"source": "startup"}))
    return call(path, "POST", "/hook/event", _token("w1"), body, wait=wait)


def test_a_session_start_s_wait_for_mcp_ends_within_the_hook_s_deadline(
    lead, lado_home, entry, path, monkeypatch
):
    """Lado-Wait 8.5 s answered within 8.5 s, scaled down: 1.5 s, less the margin. The server
    cuts its wait at the deadline it computed; the round trip around it depends on the
    machine's load, so the deadline is what is checked."""
    waits = []
    real = hooks._wait_for_mcp

    def wait(session, agent, until=None):
        real(session, agent, until)
        waits.append((until, time.monotonic()))

    monkeypatch.setattr(hooks, "_wait_for_mcp", wait)
    began = time.monotonic()
    status, said = _session_start(path, "1.5")
    took = time.monotonic() - began
    assert (status, said) == (200, {"answer": None})
    [(until, returned)] = waits
    assert began <= until - (1.5 - agent_socket.WAIT_MARGIN) <= began + took
    assert returned >= until
    # A wait not cut would take MCP_READY_TIMEOUT.
    assert 1.5 - agent_socket.WAIT_MARGIN <= took < hooks.MCP_READY_TIMEOUT / 4
    assert any(
        "w1: LADO's MCP server listed no tools within the hook's deadline" in line
        for line in _log(lado_home)
    )
    assert state.get_agent("s", "w1").status == state.IDLE  # it starts without them


def test_a_session_start_whose_mcp_comes_late_in_its_wait_is_answered(lead, lado_home, entry, path):
    """An MCP server ready 15 s in, scaled down: 0.5 s in, within a Lado-Wait of 5 s."""
    instance = state.get_agent("s", "w1").instance
    timer = threading.Timer(0.5, lambda: state.add_event("s", "w1", state.MCP_READY, instance))
    timer.start()
    began = time.monotonic()
    status, said = _session_start(path, "5")
    took = time.monotonic() - began
    timer.join()
    assert (status, said) == (200, {"answer": None})
    assert 0.5 <= took < 2
    assert not any("listed no tools" in line for line in _log(lado_home))


def test_a_message_handed_to_a_client_that_went_away_waits_longer_than_any_client():
    """Its retry, which prints the stored answer, comes before the sweep types it in."""
    assert runtime.HOOK_OUTPUT_WAIT > agent_client.ANSWER_WITHIN


# A database of another schema on the hook's routes: told as it was upgraded under the session.


def _database(home) -> list:
    with sqlite3.connect(home / "lado.db") as db:
        return db.execute("SELECT * FROM agents ORDER BY name").fetchall()


@pytest.mark.parametrize(
    ("route", "body", "answer"),
    [
        ("/hook/event", _hook_body(), {"answer": None}),
        (
            "/hook/done",
            {
                "native": "Stop",
                "answer": {"provider": "claude", "where": "turn_end"},
                "failure": None,
            },
            {},
        ),
    ],
)
def test_a_hook_on_an_older_schema_is_told_why_and_changes_nothing(
    lead, lado_home, entry, path, route, body, answer
):
    token = _token()
    agent_helpers.previous_schema()
    before = _database(lado_home)
    assert call(path, "POST", route, token, body) == (200, answer)
    upgraded = [line for line in _log(lado_home) if "LADO was upgraded under a running" in line]
    assert len(upgraded) == 1 and upgraded[0].startswith("Stop s/supervisor: ")
    assert "Traceback" not in (lado_home / "hooks.log").read_text()
    assert _journal(lado_home) == []
    assert _database(lado_home) == before


@pytest.mark.usefixtures("lead")
def test_a_schema_error_of_any_route_is_said_never_journaled(lado_home, entry, path, monkeypatch):
    def older(*args):
        raise state.SchemaError("LADO was upgraded under a running session")

    monkeypatch.setattr(agent_api, "mcp_tool_set", older)
    status, said = call(path, "GET", "/mcp/tools", _token())
    assert (status, said) == (409, {"error": "LADO was upgraded under a running session"})
    assert _log(lado_home)[-1] == (
        "agent-api /mcp/tools s/supervisor: LADO was upgraded under a running session"
    )
    assert _journal(lado_home) == []


# The launches' queues on disk (lado.agent_queue), read by the server.


@pytest.fixture
def reader(monkeypatch):
    """The reader's memory of this test alone."""
    monkeypatch.setattr(agent_socket, "_noticed", {})
    monkeypatch.setattr(agent_socket, "_failed_reads", {})
    monkeypatch.setattr(agent_socket, "_queue_locks", {})


def _queued(kind=agent_queue.EVENT, agent="supervisor", token=None, age=0.0, **fields) -> dict:
    """An entry in the queue of `agent`'s launch, as its client writes it; its body."""
    me = state.get_agent("s", agent)
    by_kind = {
        agent_queue.EVENT: {"native": "Stop", "payload": "{}", "snapshot": None, "class": None},
        agent_queue.PRINTED: {
            "native": "Stop",
            "answer": {"provider": "claude", "where": "turn_end"},
            "failure": None,
        },
        agent_queue.ERROR: {"error": _error_body()},
    }
    body = {
        "format": agent_queue.FORMAT,
        "api": agent_client.API_VERSION,
        "kind": kind,
        "session": "s",
        "agent": agent,
        "instance": me.instance,
        "token": token or _token(agent),
        "id": secrets.token_hex(16),
        "written": time.time(),
        "age": age,
        **by_kind[kind],
        **fields,
    }
    folder = base.queue_path(me)
    folder.mkdir(parents=True, exist_ok=True)
    assert agent_queue.write(folder, body)
    return body


def _folder(agent="supervisor"):
    return base.queue_path(state.get_agent("s", agent))


def _left(agent="supervisor") -> list[str]:
    return sorted(p.name for p in _folder(agent).glob("*.json"))


def _notices() -> list[tuple[str, str]]:
    return [
        (e.agent, e.detail) for e in state.list_events("s") if e.kind == state.SERVER_UNREACHABLE
    ]


def test_a_batch_is_dated_by_its_read_with_the_client_s_spacing():
    """The spec's numbers: read at 100.0; hooks begun 25 s and 3 s before the newest write;
    the client's clock 40 s off changes nothing."""
    for offset in (0.0, -40.0, 1e6):
        written = [(1000.0 + offset, 3.0), (1022.0 + offset, 3.0)]
        assert agent_socket.batch_starts(written, 100.0) == [75.0, 97.0]


def test_no_date_of_a_batch_is_after_its_read():
    starts = agent_socket.batch_starts([(10.0, 0.0), (20.0, 0.0), (5.0, -3.0)], 50.0)
    assert max(starts) <= 50.0


def test_a_queued_turn_end_from_before_the_turn_start_changes_nothing(
    lead, lado_home, reader, fake_tmux
):
    state.set_turn_at("s", "supervisor", time.time() - 60)  # its turn began a minute ago
    runtime.send_message("s", "w1", "supervisor", "report")
    _queued(age=3600.0)  # its hook began an hour before its write
    agent_socket.read_queues()
    assert state.get_agent("s", "supervisor").status == state.BUSY
    [report] = state.list_messages("s")
    assert report.state == state.PENDING
    assert any("from before its latest turn's start" in line for line in _log(lado_home))
    assert _left() == []


@pytest.mark.parametrize(
    ("over", "late"),
    [(-0.5, False), (0.0, False), (0.5, True)],
    ids=["just under", "at", "just over"],
)
def test_the_dating_of_a_queued_turn_start_read_by_a_live_turn_end(
    lead, lado_home, reader, entry, path, over, late
):
    """The boundary the dating by the read leaves (design D7 of the change
    agent-api-retype-hold-refused-launch). A turn start was queued after its hook's
    RETRY_FOR of retries, 5 s before the server read it: in truth it began RETRY_FOR + 5 s
    before the read, but a batch is dated by its read, RETRY_FOR before it. Its turn's end
    reaches the server live, its age `over` seconds more than the start's, and its request
    reads the queue. Taken as late (the agent stays busy until its next hook) exactly when
    its age is over the start's, though it truly began after the start: a live request's
    age is at most RETRY_FOR and a milliseconds more, so the window is those milliseconds,
    which this change leaves open. A change of the dating shows here."""
    retries = agent_client.RETRY_FOR
    _queued(
        native="UserPromptSubmit",
        payload=json.dumps({"prompt": "go"}),
        age=retries,
        written=time.time() - 5,
    )
    age = f"{retries + over:.3f}"
    status, _ = call(path, "POST", "/hook/event", _token(), _hook_body(), age=age)
    assert status == 200
    assert _left() == []
    found_late = any("from before its latest turn's start" in line for line in _log(lado_home))
    assert found_late is late
    assert state.get_agent("s", "supervisor").status == (state.BUSY if late else state.IDLE)


def test_a_queued_turn_end_after_the_turn_start_types_the_queue_in(lead, reader, fake_tmux):
    runtime.send_message("s", "w1", "supervisor", "report")
    fake_tmux.clear()
    _queued()
    agent_socket.read_queues()
    [report] = state.list_messages("s")
    assert (report.state, report.channel, report.printed_at) == (state.SENT, state.TYPED, None)
    typed = [c[3] for c in fake_tmux if c[0] == "send_text"]
    assert typed == [runtime.format_messages([report])]
    assert _left() == []


def test_a_queued_prompt_submit_confirms_what_was_typed_once(lead, reader, fake_tmux):
    _queued()  # its turn ended: idle
    agent_socket.read_queues()
    runtime.send_message("s", "w1", "supervisor", "report")
    [report] = state.list_messages("s")
    assert report.state == state.SENT
    prompt = json.dumps({"prompt": runtime.format_messages([report])})
    _queued(native="UserPromptSubmit", payload=prompt)
    agent_socket.read_queues()
    assert state.list_messages("s")[0].state == state.DELIVERED
    assert state.get_agent("s", "supervisor").status == state.BUSY
    _queued(native="UserPromptSubmit", payload=prompt)  # again: nothing changes
    agent_socket.read_queues()
    assert state.list_messages("s")[0].state == state.DELIVERED


def test_an_entry_whose_event_was_processed_live_applies_nothing(lead, reader, entry, path):
    runtime.send_message("s", "w1", "supervisor", "report")
    event = secrets.token_hex(16)
    status, said = call(path, "POST", "/hook/event", _token(), _hook_body(), event=event)
    assert "report" in said["answer"]["output"]
    state.confirm_channel("s", "supervisor", state.HOOK_OUTPUT)
    runtime.send_message("s", "w1", "supervisor", "later")
    _queued(id=event)
    agent_socket.read_queues()
    later = [m for m in state.list_messages("s") if m.summary == "later"][0]
    assert later.state == state.PENDING  # the turn's end was not applied twice
    assert _left() == []


def test_an_entry_with_a_forged_token_is_moved_aside_and_changes_nothing(lead, lado_home, reader):
    forged = _token().rsplit(".", 1)[0] + ".forged-mac"
    body = _queued(token=forged)
    agent_socket.read_queues()
    assert state.get_agent("s", "supervisor").status == state.BUSY
    assert _left() == []
    [aside] = (_folder() / agent_queue.REFUSED).iterdir()
    assert body["id"] in aside.name
    [line] = [line for line in _log(lado_home) if "refused" in line]
    assert aside.name in line and "token" in line
    assert [j["where"] for j in _journal(lado_home)] == ["server:agent-queue"]
    for text in (line, json.dumps(_journal(lado_home))):
        assert forged not in text and _token() not in text


def test_a_queued_entry_whose_key_is_gone_marks_its_launch_once(lead, lado_home, reader):
    _w1_with_a_typed_message()
    _queued(agent="w1")
    _queued(agent="w1", native="UserPromptSubmit")
    _remove_keys()
    agent_socket.read_queues()
    assert _left("w1") == []
    assert len(list((_folder("w1") / agent_queue.REFUSED).iterdir())) == 2
    [notice] = _hooks_refused()
    assert notice.detail == runtime.refused_notice("w1", runtime.KEY_GONE)
    assert [m.state for m in state.list_messages("s") if m.summary == "ping"] == [state.FAILED]
    assert [(j["where"], j["agent"]) for j in _journal(lado_home)] == [("server:agent-queue", "w1")]


def test_an_entry_with_another_agent_s_token_is_refused(lead, reader):
    _queued(token=_token("w1"))
    agent_socket.read_queues()
    assert _left() == []
    assert len(list((_folder() / agent_queue.REFUSED).iterdir())) == 1
    assert state.get_agent("s", "supervisor").status == state.BUSY


def test_an_entry_of_another_shape_is_refused_naming_its_field(lead, lado_home, reader):
    _queued(snapshot={"what": 1})
    agent_socket.read_queues()
    assert _left() == []
    assert any("snapshot: not null, a fingerprint or a failure" in line for line in _log(lado_home))


def test_an_earlier_launch_s_folder_is_removed_unread(lead, lado_home, reader):
    _queued()
    earlier = _folder().with_name("0ld1aunch")
    _folder().rename(earlier)
    agent_socket.read_queues()
    assert not earlier.exists()
    assert state.get_agent("s", "supervisor").status == state.BUSY
    assert any("0ld1aunch" in line for line in _log(lado_home))


def test_an_entry_that_cannot_be_applied_now_is_tried_then_moved_aside(
    lead, lado_home, reader, monkeypatch
):
    def busy():
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(state, "transaction", busy)
    _queued()
    for _ in range(agent_socket.FAILED_READS):
        assert _left() != []
        agent_socket.read_queues()
    assert _left() == []
    assert len(list((_folder() / agent_queue.REFUSED).iterdir())) == 1
    assert any("failed" in line and "3" in line for line in _log(lado_home))


def test_a_queued_print_marks_the_ids_of_the_answer_kept_for_its_event(lead, reader, entry, path):
    runtime.send_message("s", "w1", "supervisor", "report")
    event = secrets.token_hex(16)
    call(path, "POST", "/hook/event", _token(), _hook_body(), event=event)
    _queued(agent_queue.PRINTED, id=event)
    agent_socket.read_queues()
    [report] = state.list_messages("s")
    assert report.printed_at is not None


def test_a_queued_error_report_is_journaled(lead, lado_home, reader):
    _queued(agent_queue.ERROR)
    agent_socket.read_queues()
    [line] = _journal(lado_home)
    assert line.get("client_lado") and (line["session"], line["agent"]) == ("s", "supervisor")


def test_a_live_request_reads_its_launch_s_queue_first(lead, reader, entry, path):
    _queued()  # the turn's end, before the live request
    assert call(path, "GET", "/mcp/tools", _token())[0] == 200
    assert state.get_agent("s", "supervisor").status == state.IDLE
    assert _left() == []


def test_a_live_request_waits_for_a_read_under_way_then_is_503(lead, reader, entry, path):
    _queued()
    lock = agent_socket._lock_of(("s", "supervisor", lead))
    with lock:
        status, said = call(path, "POST", "/hook/event", _token(), _hook_body(), wait="0.5")
    assert (status, said) == (503, {"error": "event in progress"})
    assert _left() != []


def test_the_watch_reads_the_queues_after_its_check(entry, monkeypatch):
    reads = []
    monkeypatch.setattr(agent_socket, "CHECK_EVERY", 0.01)
    stop = threading.Event()

    def read_queues():
        reads.append(1)
        stop.set()

    monkeypatch.setattr(agent_socket, "read_queues", read_queues)
    agent_socket.watch(entry, stop)
    assert reads == [1]


def test_a_batch_tells_the_feed_once_with_the_outage_s_length(lead, reader):
    now = time.time()
    _queued(written=now - 8.0, age=2.0)  # the first hook began 10 s before the newest write
    _queued(native="Notification", written=now, age=0.0)
    agent_socket.read_queues()
    assert _notices() == [
        (
            "supervisor",
            "LADO server could not be reached from supervisor: its hooks tried for 10 s,"
            " 2 of its events waited in its queue",
        )
    ]


def test_a_second_batch_of_the_same_outage_adds_no_notice(lead, reader):
    now = time.time()
    _queued(written=now - 5.0)
    agent_socket.read_queues()
    _queued(native="Notification", written=now, age=1.0)  # began within 10 s of the first
    agent_socket.read_queues()
    assert len(_notices()) == 1


def test_nothing_queued_adds_no_notice(lead, reader):
    agent_socket.read_queues()
    assert _notices() == []


@pytest.mark.parametrize("cause", [agent_queue.LATE, agent_queue.STARTING])
def test_a_late_answer_or_a_server_starting_gives_no_notice(lead, reader, cause):
    now = time.time()
    _queued(cause=cause, written=now - 30.0, age=2.0)
    _queued(native="Notification", cause=cause, written=now, age=2.0)
    agent_socket.read_queues()
    assert _left() == []  # applied all the same
    assert _notices() == []


def test_the_notice_counts_and_measures_only_what_was_unreachable(lead, reader):
    now = time.time()
    _queued(cause=agent_queue.LATE, written=now - 20.0, age=2.0)
    _queued(native="Notification", cause=agent_queue.UNREACHABLE, written=now - 6.0, age=2.0)
    _queued(native="Notification", written=now, age=0.0)  # an earlier LADO's: unreachable
    agent_socket.read_queues()
    assert _left() == []
    assert _notices() == [
        (
            "supervisor",
            "LADO server could not be reached from supervisor: its hooks tried for 8 s,"
            " 2 of its events waited in its queue",
        )
    ]


@pytest.mark.parametrize("cause", [agent_queue.LATE, agent_queue.STARTING])
def test_a_late_or_starting_entry_that_waited_over_a_minute_is_told(lead, reader, cause):
    """A server hung, or one that never came up: its hooks' events do not wait unheard."""
    now = time.time()
    _queued(cause=cause, written=now - agent_socket.WAITED_LONG - 1.0, age=2.0)
    _queued(native="Notification", cause=cause, written=now, age=0.0)  # fresh: not counted
    agent_socket.read_queues()
    assert _notices() == [
        (
            "supervisor",
            "LADO server could not be reached from supervisor: its hooks tried for 2 s,"
            " 1 of its events waited in its queue",
        )
    ]


def test_a_late_batch_does_not_take_the_place_of_a_later_outage_s_notice(lead, reader):
    now = time.time()
    _queued(cause=agent_queue.LATE, written=now - 5.0)
    agent_socket.read_queues()
    assert _notices() == []
    _queued(native="Notification", written=now, age=1.0)  # within 10 s of the late one
    agent_socket.read_queues()
    assert len(_notices()) == 1


def test_entries_lost_to_the_cap_are_told_with_late_ones_uncounted(lead, lado_home, reader):
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True)
    now = time.time()
    _queued(cause=agent_queue.LATE, written=now - 1.0)
    over = {"written": now - 3.0, "kind": "event", "native": "Stop", "id": "x"}
    over["payload"] = "x" * agent_queue.ENTRY_MAX
    assert not agent_queue.write(folder, over)
    agent_socket.read_queues()
    [(_, detail)] = _notices()
    assert detail.endswith(" 0 of its events waited in its queue; 1 was lost (its queue was full)")


def test_entries_lost_to_the_cap_are_told_and_the_count_reset(lead, lado_home, reader):
    me = state.get_agent("s", "supervisor")
    folder = base.queue_path(me)  # made by the launch
    now = time.time()
    for n in range(3):
        over = {"written": now - 3 + n, "kind": "event", "native": "Stop", "id": "x"}
        over["payload"] = "x" * agent_queue.ENTRY_MAX
        assert not agent_queue.write(folder, over)
    agent_socket.read_queues()
    [(_, detail)] = _notices()
    assert detail == (
        "LADO server could not be reached from supervisor: its hooks tried for 2 s,"
        " 0 of its events waited in its queue; 3 were lost (its queue was full)"
    )
    assert agent_queue.dropped(folder) == (0, False)
    assert [j["where"] for j in _journal(lado_home)] == ["server:agent-queue"]


def test_the_queues_pass_never_makes_a_deleted_home_again(lado_home, reader):
    """`lado uninstall` or a test removed LADO_HOME under the running server."""
    shutil.rmtree(lado_home, ignore_errors=True)
    agent_socket.read_queues()
    agent_socket._read_before(("s", "supervisor", "i1"), time.monotonic() + 1)
    assert not lado_home.exists()


def _once_not_processed(monkeypatch, native: str) -> list[str]:
    """agent_api.hook_event, whose first call for `native` is not processed (the database
    busy); the natives it applied, in order."""
    real, applied, failed = agent_api.hook_event, [], []

    def hook_event(token, call, **kwargs):
        if call.native == native and not failed:
            failed.append(call.native)
            raise agent_api.NotProcessed("database is locked")
        applied.append(call.native)
        return real(token, call, **kwargs)

    monkeypatch.setattr(agent_api, "hook_event", hook_event)
    return applied


def test_a_batch_stops_at_an_entry_not_applied_now_and_keeps_its_order(lead, reader, monkeypatch):
    """A turn start not processed now: the turn end after it waits for it, so the agent
    ends idle, as the client saw its turn."""
    now = time.time()
    _queued(native="UserPromptSubmit", payload=json.dumps({"prompt": "go"}), written=now - 5)
    _queued(written=now - 1)
    applied = _once_not_processed(monkeypatch, "UserPromptSubmit")
    agent_socket.read_queues()
    assert applied == []
    assert len(_left()) == 2
    agent_socket.read_queues()
    assert applied == ["UserPromptSubmit", "Stop"]
    assert state.get_agent("s", "supervisor").status == state.IDLE
    assert _left() == []


def test_a_live_request_is_503_while_its_launch_s_queue_is_not_applied(
    lead, reader, entry, path, monkeypatch
):
    _queued()
    applied = _once_not_processed(monkeypatch, "Stop")
    status, said = call(path, "POST", "/hook/event", _token(), _hook_body(native="Notification"))
    assert (status, said) == (503, {"error": "event not processed"})
    assert applied == [] and len(_left()) == 1
    assert call(path, "GET", "/mcp/tools", _token())[0] == 200  # applied first now
    assert applied == ["Stop"] and _left() == []


def test_a_live_request_is_503_when_its_launch_s_queue_cannot_be_read(
    lead, lado_home, reader, entry, path, monkeypatch
):
    _queued()

    def locked(*args):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(agent_socket, "_apply_folder", locked)
    status, said = call(path, "GET", "/mcp/tools", _token())
    assert (status, said) == (503, {"error": "event not processed"})
    assert [j["where"] for j in _journal(lado_home)] == ["server:agent-queue"]
    assert len(_left()) == 1


def test_the_pass_does_not_wait_for_a_queued_event_a_live_request_processes(
    lead, reader, monkeypatch
):
    body = _queued()
    key = ("s", "supervisor", lead, body["id"])
    agent_socket._in_flight[key] = agent_socket._Flight()
    try:
        began = time.monotonic()
        agent_socket.read_queues()
        assert time.monotonic() - began < 1
    finally:
        del agent_socket._in_flight[key]
    assert len(_left()) == 1  # read again later


# A tool call of the simple tools (`POST /mcp/call`, lado.agent_api.mcp_call): made once per
# launch and call id by the agent's SDK server, its answer carrying the agent's queue.


def _tool(tool, id=7, **arguments):
    params = {"name": tool, "arguments": arguments}
    return {"jsonrpc": "2.0", "id": id, "method": "tools/call", "params": params}


def _call_body(request, initialize=HANDSHAKE, file=None, **more) -> dict:
    return {"request": request, "initialize": initialize, "file": file, **more}


def _call(path, request, token=None, call_id=None, wait="5", **body):
    """(status, answer) of a tool call under `call_id` (a new one when None)."""
    ids = {"Lado-Call-Id": call_id or secrets.token_hex(16)}
    return call(
        path,
        "POST",
        "/mcp/call",
        token or _token("w1"),
        _call_body(request, **body),
        wait=wait,
        **ids,
    )


def _text_of(said: dict) -> str:
    return "\n".join(c["text"] for c in said["message"]["result"]["content"] if "text" in c)


def _from_w1():
    return [m for m in state.list_messages("s") if (m.sender, m.recipient) == ("w1", "supervisor")]


def test_a_call_is_made_by_the_agent_s_sdk_server_and_answered(lead, entry, path):
    status, said = _call(path, _tool("send_message", to="supervisor", summary="hello"))
    assert status == 200
    assert said["message"]["id"] == 7
    [message] = _from_w1()
    assert said["message"]["result"]["structuredContent"]["result"].startswith("queued")
    assert [m.summary for m in _from_w1()] == ["hello"]


def test_a_repeat_of_an_answered_call_gets_its_answer_and_makes_nothing(lead, entry, path):
    call_id = secrets.token_hex(16)
    request = _tool("send_message", to="supervisor", summary="once")
    first = _call(path, request, call_id=call_id)
    assert _call(path, request, call_id=call_id) == first
    assert [m.summary for m in _from_w1()] == ["once"]
    other = _call(path, request)  # another call, another id
    assert other[0] == 200 and len(_from_w1()) == 2


def test_a_repeat_of_a_call_started_and_never_answered_says_where_to_check(lead, entry, path):
    call_id = secrets.token_hex(16)
    instance = state.get_agent("s", "w1").instance
    state.start_request("s", "w1", instance, call_id, state.TOOL_REQUEST)  # then the server died
    status, said = _call(path, _tool("send_message", to="supervisor", summary="x"), call_id=call_id)
    assert status == 200
    assert said["message"] == {
        "jsonrpc": "2.0",
        "id": 7,
        "error": {
            "code": agent_client.INTERNAL_ERROR,
            "message": "LADO server restarted during send_message; check with the recipient"
            " whether the message arrived before calling it again",
        },
    }
    assert _from_w1() == []


def _rows(call_id: str) -> list[str]:
    with state.connect() as db:
        rows = db.execute("SELECT state FROM agent_requests WHERE id = ?", (call_id,)).fetchall()
    return [r[0] for r in rows]


def test_a_call_that_changes_nothing_keeps_nothing_and_is_made_again(
    lead, entry, path, monkeypatch
):
    """With no queue to carry, a reading call writes no row and opens no write
    transaction: its repeat just reads again."""
    made = []
    real = runtime.status_reasons
    monkeypatch.setattr(runtime, "status_reasons", lambda s: made.append(s) or real(s))
    begun = []
    real_transaction = state.transaction
    monkeypatch.setattr(state, "transaction", lambda: begun.append(1) or real_transaction())
    call_id = secrets.token_hex(16)
    first = _call(path, _tool("list_agents"), call_id=call_id)
    assert first[0] == 200 and made == ["s"]
    assert _call(path, _tool("list_agents"), call_id=call_id) == first
    assert made == ["s", "s"]  # made again
    assert _rows(call_id) == []
    assert begun == []


def test_a_reading_call_that_carried_the_queue_keeps_its_answer(lead):
    queued = _busy_lead(lead)
    call_id = secrets.token_hex(16)
    said = _lead_call(_tool("list_agents"), call_id)
    assert "lado_messages" in said["result"]["structuredContent"]
    assert _rows(call_id) == [state.ANSWERED]
    assert _lead_call(_tool("list_agents"), call_id) == said  # no second batch taken
    [taken] = [m for m in state.list_messages("s") if m.id == queued.id]
    assert taken.channel == state.TOOL_RESULT


@pytest.mark.parametrize(
    ("request_", "error"),
    [
        (
            {**_tool("list_agents"), "method": "tools/list"},
            "request: tools/list is not a tool call",
        ),
        ({**_tool("list_agents"), "id": None}, "request: not a request with an id"),
        ({**_tool("list_agents"), "params": []}, "request: not a call with a tool's name"),
        ({**_tool("list_agents"), "jsonrpc": "1.0"}, "request: not a request the SDK reads"),
    ],
)
def test_a_request_that_is_no_tool_call_is_refused(lead, entry, path, request_, error):
    assert _call(path, request_) == (400, {"error": error})


def test_a_call_of_a_tool_outside_the_agent_s_set_or_of_none_gets_the_sdk_s_refusal(
    lead, entry, path
):
    """A worker's start_session, and a tool no agent has: the server's SDK refuses each, and
    nothing is made."""
    for name in ("start_session", "no_such_tool"):
        request = _tool(name, name="x", question=1)
        status, said = _call(path, request)
        assert status == 200, said
        assert said["message"]["result"]["isError"] is True, said
        assert name in said["message"]["result"]["content"][0]["text"]
    assert state.get_session("x") is None


@pytest.mark.parametrize(
    ("file", "error"),
    [
        ({"path": "rel/x.md", "data": ""}, "file.path: not an absolute path"),
        ({"path": "/x.md", "data": "%%%"}, "file.data: not base64"),
        ({"path": "/x.md"}, "file.data: missing"),
        ({"error": 1}, "file.error: not a string"),
        ([], "file: not null or a file"),
    ],
)
def test_a_file_not_of_the_agent_s_side_s_shape_is_refused(lead, entry, path, file, error):
    request = _tool("write_artifact", name="a", file="/x.md")
    assert _call(path, request, file=file) == (400, {"error": error})


@pytest.mark.parametrize("environ", [[], "PATH=/bin", {"PATH": 1}])
def test_an_environment_not_of_strings_is_refused(lead, entry, path, environ):
    said = _call(path, _tool("list_models"), token=_token(), environ=environ)
    assert said == (400, {"error": "environ: not null or an object of strings"})


# list_models in the server: the agents' environment of the session's record, and for an
# inherit session the one its front sent, which no row, log or journal gets.
FRONT_CANARY = "front-canary-4c1d"


def _front_environ() -> dict[str, str]:
    return {"PATH": "/front/bin", "FROM_FRONT": "1", "SOME_KEY": FRONT_CANARY}


def _set_record(session: str, record: dict) -> None:
    with state.connect() as db:
        db.execute(
            "UPDATE sessions SET environment = ? WHERE name = ?", (json.dumps(record), session)
        )


def _written(home: Path) -> str:
    """Every text file LADO_HOME holds: its logs, the journal, a trace."""
    texts = []
    for file in home.rglob("*"):
        if file.is_file() and file.suffix in (".log", ".jsonl", ".json", ".txt"):
            texts.append(file.read_text(errors="replace"))
    return "\n".join(texts)


def test_list_models_resolves_the_session_s_layers_never_the_server_s(
    lead, lado_home, entry, path, monkeypatch
):
    monkeypatch.setenv("ONLY_IN_SERVER", "1")
    seen = []

    def listed(session, provider=None):
        seen.append(runtime.agent_layers(None).shell)
        return {"clis": []}

    monkeypatch.setattr(runtime, "list_models", listed)
    call_id = secrets.token_hex(16)
    for _ in range(2):  # a call that changes nothing: its repeat is made again
        status, said = _call(
            path, _tool("list_models"), _token(), call_id, environ=_front_environ()
        )
        assert status == 200 and said["message"]["result"]["isError"] is False, said
    assert len(seen) == 2
    assert (seen[0]["PATH"], seen[0]["FROM_FRONT"]) == ("/front/bin", "1")
    assert "ONLY_IN_SERVER" not in seen[0]
    assert _rows(call_id) == []
    assert FRONT_CANARY.encode() not in agent_helpers.database()
    assert FRONT_CANARY not in _written(lado_home)
    assert runtime.agent_layers(None).shell["ONLY_IN_SERVER"] == "1"  # unbound after it


def test_a_failing_list_models_journals_nothing_of_the_sent_environment(
    lead, lado_home, entry, path, monkeypatch, capsys
):
    def listed(session, provider=None):
        runtime.agent_layers(None)
        raise ValueError("a mistake of LADO's")

    monkeypatch.setattr(runtime, "list_models", listed)
    status, said = _call(path, _tool("list_models"), _token(), environ=_front_environ())
    assert status in (200, 500), said
    assert _journal(lado_home)
    assert FRONT_CANARY not in _written(lado_home)
    assert FRONT_CANARY not in capsys.readouterr().err


def test_a_failing_spawn_takes_the_sent_environment_once_and_journals_nothing_of_it(
    lead, lado_home, entry, path, monkeypatch, capsys
):
    resolved = []
    real = agent_env.layers  # a resolve; one bound for the call is not resolved again

    def layers(project=None):
        resolved.append(real(project))
        return resolved[-1]

    def start(*args, **kwargs):
        raise ValueError("a mistake of LADO's")

    monkeypatch.setattr(agent_env, "layers", layers)
    monkeypatch.setattr(runtime, "_worker_start", start)
    front = {**_front_environ(), "PATH": os.environ["PATH"]}
    spawn = _tool("spawn_worker", task="t", name="w2")
    status, said = _call(path, spawn, _token(), environ=front)
    assert status in (200, 500), said
    assert [(r.shell["PATH"], r.shell["SOME_KEY"]) for r in resolved] == [
        (os.environ["PATH"], FRONT_CANARY)
    ]
    assert _journal(lado_home)
    assert FRONT_CANARY.encode() not in agent_helpers.database()
    assert FRONT_CANARY not in _written(lado_home)
    assert FRONT_CANARY not in capsys.readouterr().err
    assert state.get_agent("s", "w2") is None


def test_a_failing_run_start_takes_the_sent_environment_once_and_journals_nothing_of_it(
    lead, lado_home, entry, path, monkeypatch, capsys
):
    resolved = []
    real = runtime.agent_layers

    def layers(project):
        resolved.append(real(project))
        return resolved[-1]

    def start(*args, **kwargs):
        git_workspace._git(str(state.get_session("s").repo), "status")  # on the sent env
        raise ValueError("a mistake of LADO's")

    monkeypatch.setattr(runtime, "agent_layers", layers)
    monkeypatch.setattr(runs, "start", start)
    front = {**_front_environ(), "PATH": os.environ["PATH"]}
    status, said = _call(path, _tool("flow_start", flow="f", task="t"), _token(), environ=front)
    assert status in (200, 500), said
    assert [(r.shell["PATH"], r.shell["SOME_KEY"]) for r in resolved] == [
        (os.environ["PATH"], FRONT_CANARY)
    ]
    assert _journal(lado_home)
    assert FRONT_CANARY.encode() not in agent_helpers.database()
    assert FRONT_CANARY not in _written(lado_home)
    assert FRONT_CANARY not in capsys.readouterr().err
    assert state.list_runs("s") == []


def test_list_models_of_a_session_started_before_the_record_is_refused(
    lead, entry, path, monkeypatch
):
    monkeypatch.setattr(
        model_settings, "cli_models", lambda *args: pytest.fail("a CLI's list was read")
    )
    _set_record("s", {"LADO_TMUX_SOCKET": tmux.socket(), OLD_MODE_VARIABLE: "server"})
    status, said = _call(path, _tool("list_models"), _token(), environ=_front_environ())
    assert status == 200 and said["message"]["result"]["isError"] is True
    assert _text_of(said).endswith(
        ': session "s" was started by an earlier LADO and has no recorded environment for '
        "list_models; restart it: lado stop s, then lado start"
    )


def test_a_call_needs_its_id_and_its_wait(lead, entry, path):
    body = _call_body(_tool("list_agents"))
    for headers, error in (
        ({}, "Lado-Call-Id: not 32 hex digits"),
        ({"Lado-Call-Id": "x" * 32}, "Lado-Call-Id: not 32 hex digits"),
    ):
        assert call(path, "POST", "/mcp/call", _token("w1"), body, **headers) == (
            400,
            {"error": error},
        )
    ids = {"Lado-Call-Id": secrets.token_hex(16)}
    said = call(path, "POST", "/mcp/call", _token("w1"), body, wait=None, **ids)
    assert said == (400, {"error": "Lado-Wait: missing"})


def test_a_call_takes_a_body_over_the_other_routes_cap_up_to_a_file_s(lead, entry, path):
    worktree = Path(state.get_agent("s", "w1").cwd)
    data = b"x" * (agent_socket.MAX_BODY + 1)
    file = {"path": str(worktree / "big.bin"), "data": base64.b64encode(data).decode()}
    request = _tool("write_artifact", name="big", file="big.bin")
    status, said = _call(path, request, file=file)
    assert status == 200, said
    assert json.loads(_text_of(said))["size"] == len(data)
    assert not (worktree / "big.bin").exists()  # never written, never read: given
    # One write: the server refuses the length from the headers and closes without reading a
    # body over the cap, so a body written after them may meet a closed socket.
    over = agent_socket.CALL_MAX_BODY + 1
    headers = _headers(_token("w1"), **{"Lado-Call-Id": secrets.token_hex(16)})
    head = "".join(f"{name}: {value}\r\n" for name, value in headers.items())
    request = f"POST /mcp/call HTTP/1.1\r\nHost: x\r\n{head}Content-Length: {over}\r\n\r\nx"
    status, said = raw(path, request.encode())
    assert (status, said) == (413, {"error": f"body over {agent_socket.CALL_MAX_BODY} bytes"})


def test_a_file_the_agent_s_side_refused_is_the_tool_s_error(lead, entry, path):
    request = _tool("write_artifact", name="a", file="/etc/hosts")
    status, said = _call(path, request, file={"error": "/etc/hosts is outside your folders"})
    assert status == 200
    assert said["message"]["result"]["isError"] is True
    assert "/etc/hosts is outside your folders" in _text_of(said)
    assert artifacts.of_session("s") == []


def test_a_given_path_outside_the_agent_s_folders_is_refused_by_the_server(lead, entry, path):
    file = {"path": "/etc/hosts", "data": base64.b64encode(b"x").decode()}
    status, said = _call(path, _tool("write_artifact", name="a", file="/etc/hosts"), file=file)
    assert said["message"]["result"]["isError"] is True
    assert "/etc/hosts is outside your folders" in _text_of(said)
    assert artifacts.of_session("s") == []


def test_a_repeat_while_the_call_is_made_waits_then_is_told_it_is_in_progress(
    lead, entry, path, monkeypatch
):
    came, go = threading.Event(), threading.Event()
    real = agent_api.mcp_call

    def held(*args, **kwargs):
        came.set()
        assert go.wait(10)
        return real(*args, **kwargs)

    monkeypatch.setattr(agent_api, "mcp_call", held)
    call_id = secrets.token_hex(16)
    request = _tool("send_message", to="supervisor", summary="x")
    first = {}
    thread = threading.Thread(
        target=lambda: first.update(said=_call(path, request, call_id=call_id))
    )
    thread.start()
    try:
        assert came.wait(5)
        assert _call(path, request, call_id=call_id, wait="0.5") == (
            503,
            {"error": "call in progress"},
        )
    finally:
        go.set()
        thread.join(10)
    assert first["said"][0] == 200
    assert len(_from_w1()) == 1


def test_a_call_whose_id_cannot_be_recorded_is_not_made(lead, lado_home, entry, path, monkeypatch):
    def busy(*args):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(state, "start_request", busy)
    said = _call(path, _tool("send_message", to="supervisor", summary="x"))
    assert said == (503, {"error": "call not made"})
    assert _from_w1() == []
    assert _journal(lado_home)[-1]["where"] == "server:agent-api"


@pytest.mark.parametrize(
    "request_",
    [
        _tool("send_message", to="supervisor", summary="x"),
        _tool("read_messages"),
        _tool("list_agents"),
    ],
    ids=lambda r: r["params"]["name"],
)
def test_a_call_on_another_schema_is_the_tool_s_reason_as_in_one_process(
    lead, lado_home, entry, path, request_
):
    """LADO upgraded under the running session: the tool's own error says why, nothing is
    journaled and the database is left as it is."""
    token = _token("w1")
    agent_helpers.previous_schema()
    before = agent_helpers.database()
    status, said = _call(path, request_, token)
    assert status == 200, said
    assert said["message"]["result"]["isError"] is True
    assert "LADO was upgraded under a running session" in _text_of(said)
    assert agent_helpers.database() == before
    assert _journal(lado_home) == []


def test_a_value_error_of_a_call_is_the_server_s_failure(
    lead, lado_home, entry, path, monkeypatch, capsys
):
    def build(session, agent, instance="", carry=True):
        raise ValueError("a mistake of LADO's")

    monkeypatch.setattr(agent_api, "_built", {})
    monkeypatch.setattr(mcp_server, "build", build)
    assert _call(path, _tool("list_agents")) == (500, {"error": "internal error"})
    assert _journal(lado_home)[-1]["where"] == "agent-api:/mcp/call"
    assert "a mistake of LADO's" in capsys.readouterr().err


def test_a_started_call_that_failed_keeps_its_failure_for_a_repeat(
    lead, lado_home, entry, path, monkeypatch, capsys
):
    made = []

    def broken(server, request, initialize):
        made.append(request["params"]["name"])
        raise ValueError("a mistake of LADO's")

    monkeypatch.setattr(mcp_server, "call", broken)
    call_id = secrets.token_hex(16)
    finish = _tool("finish_worker", name="w1")
    environ = {**os.environ, "ONLY_IN_THE_FRONT": "a secret of the front"}
    first = _call(path, finish, _token(), call_id, environ=environ)
    assert first == (500, {"error": "internal error"})
    assert _rows(call_id) == [state.ANSWERED]
    status, said = _call(path, finish, _token(), call_id, environ=environ)
    assert status == 200
    assert said["message"] == {
        "jsonrpc": "2.0",
        "id": 7,
        "error": {
            "code": agent_client.INTERNAL_ERROR,
            "message": "LADO server failed during finish_worker; check list_agents before"
            " calling it again",
        },
    }
    assert made == ["finish_worker"]  # not made again
    assert state.get_agent("s", "w1") is not None
    [journaled] = _journal(lado_home)
    assert journaled["where"] == "agent-api:/mcp/call"
    assert "a secret of the front" not in (lado_home / "errors.jsonl").read_text()
    assert "a secret of the front" not in capsys.readouterr().err


# A long call (agent_client.LONG_TOOLS): its result within 2 s, else 202 with its own id as
# the operation's, which `POST /mcp/operation` answers by the state of the call.

FINISHED = {"jsonrpc": "2.0", "id": 7, "result": {"content": [], "isError": False}}


@pytest.fixture
def held(monkeypatch):
    """The SDK's call of a tool held until `release` is set, then answered FINISHED; the
    tools it made in `made`."""
    held = SimpleNamespace(release=threading.Event(), made=[])

    def call(server, request, initialize):
        held.made.append(request["params"]["name"])
        held.release.wait(30)
        return {**FINISHED, "id": request["id"]}

    monkeypatch.setattr(mcp_server, "call", call)
    yield held
    held.release.set()


def _poll(path, call_id, token=None, wait="5"):
    """(status, answer) of `POST /mcp/operation` for `call_id`, with no body."""
    ids = {"Lado-Call-Id": call_id}
    return call(path, "POST", "/mcp/operation", token or _token(), None, wait=wait, **ids)


def test_a_quick_long_call_answers_its_result_with_no_operation(lead, entry, path, held):
    held.release.set()
    began = time.monotonic()
    status, said = _call(path, _tool("finish_worker", name="w1"), _token(), wait="50")
    assert time.monotonic() - began < 1
    assert (status, said) == (200, {"message": FINISHED})


def test_a_long_call_held_past_2_s_answers_its_id_and_the_poll_gets_the_result(
    lead, entry, path, held
):
    call_id = secrets.token_hex(16)
    began = time.monotonic()
    status, said = _call(path, _tool("finish_worker", name="w1"), _token(), call_id, wait="50")
    took = time.monotonic() - began
    assert (status, said) == (202, {"operation": call_id})
    assert agent_client.LONG_ANSWER_WITHIN - 0.1 < took < 2.5
    assert _poll(path, call_id, wait="0.5") == (202, {"operation": call_id})
    threading.Timer(0.3, held.release.set).start()
    began = time.monotonic()
    assert _poll(path, call_id, wait="5") == (200, {"message": FINISHED})
    assert time.monotonic() - began < 2  # answered as soon as it was done
    assert _poll(path, call_id) == (200, {"message": FINISHED})  # kept
    assert held.made == ["finish_worker"]
    assert _rows(call_id) == [state.ANSWERED]


def test_a_repeat_of_a_long_call_under_way_answers_its_id_and_makes_nothing(
    lead, entry, path, held
):
    call_id = secrets.token_hex(16)
    finish = _tool("finish_worker", name="w1")
    assert _call(path, finish, _token(), call_id, wait="50")[0] == 202
    assert _call(path, finish, _token(), call_id, wait="50") == (202, {"operation": call_id})
    held.release.set()
    assert _poll(path, call_id) == (200, {"message": FINISHED})
    assert held.made == ["finish_worker"]


def test_another_launch_s_operation_is_unknown(lead, entry, path, held):
    call_id = secrets.token_hex(16)
    assert _call(path, _tool("finish_worker", name="w1"), _token(), call_id, wait="50")[0] == 202
    assert _poll(path, call_id, _token("w1")) == (404, {"error": "unknown operation"})
    held.release.set()
    assert _poll(path, call_id)[0] == 200
    assert _poll(path, call_id, _token("w1")) == (404, {"error": "unknown operation"})


def test_an_unknown_id_is_unknown_and_reads_nothing_more(lead, entry, path):
    assert _poll(path, secrets.token_hex(16)) == (404, {"error": "unknown operation"})


def test_a_call_started_by_a_server_that_died_is_told_restarted(lead, entry, path):
    call_id = secrets.token_hex(16)
    state.start_request("s", "supervisor", lead, call_id, state.TOOL_REQUEST)
    assert _poll(path, call_id) == (409, {"error": "restarted"})
    assert _rows(call_id) == [state.STARTED]  # nothing made, nothing written


def test_a_result_is_kept_10_minutes_then_unknown(lead, entry, path, held):
    held.release.set()
    call_id = secrets.token_hex(16)
    assert _call(path, _tool("finish_worker", name="w1"), _token(), call_id)[0] == 200
    with state.connect() as db:
        db.execute("UPDATE agent_requests SET at = at - 590 WHERE id = ?", (call_id,))
    assert _poll(path, call_id) == (200, {"message": FINISHED})
    with state.connect() as db:
        db.execute("UPDATE agent_requests SET at = at - 70 WHERE id = ?", (call_id,))
    assert _poll(path, call_id) == (404, {"error": "unknown operation"})


def test_a_hook_event_s_id_is_no_operation(lead, entry, path):
    event_id = secrets.token_hex(16)
    state.store_request("s", "supervisor", lead, event_id, state.HOOK_REQUEST, "{}")
    assert _poll(path, event_id) == (404, {"error": "unknown operation"})


def test_a_poll_takes_no_body(lead, entry, path):
    ids = {"Lado-Call-Id": secrets.token_hex(16)}
    status, said = call(path, "POST", "/mcp/operation", _token(), {}, **ids)
    assert (status, said) == (400, {"error": "body: none expected"})


def test_a_poll_the_database_cannot_answer_is_not_read(lead, lado_home, entry, path, monkeypatch):
    def busy(*args):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(state, "request_row", busy)
    assert _poll(path, secrets.token_hex(16)) == (503, {"error": "operation not read"})


def test_a_long_call_that_fails_after_2_s_is_journaled_and_keeps_its_failure(
    lead, lado_home, entry, path, monkeypatch, capsys
):
    release = threading.Event()

    def broken(server, request, initialize):
        release.wait(30)
        raise ValueError("a mistake of LADO's")

    monkeypatch.setattr(mcp_server, "call", broken)
    call_id = secrets.token_hex(16)
    assert _call(path, _tool("finish_worker", name="w1"), _token(), call_id, wait="50")[0] == 202
    release.set()
    status, said = _poll(path, call_id)
    assert status == 200
    assert said["message"]["error"]["message"] == agent_client.cut(
        agent_client.FAILED, "finish_worker"
    )
    [journaled] = _journal(lado_home)
    assert journaled["where"] == "agent-api:/mcp/call"
    assert "a mistake of LADO's" in capsys.readouterr().err


def test_a_long_call_carries_no_queue_past_its_first_answer(lead, entry, path, held):
    """A finish done after its 2 s answer keeps no messages of the agent's queue: nobody may
    poll for them."""
    queued = _busy_lead(lead)
    call_id = secrets.token_hex(16)
    assert _call(path, _tool("finish_worker", name="w1"), _token(), call_id, wait="50")[0] == 202
    held.release.set()
    status, said = _poll(path, call_id)
    assert status == 200 and runtime.MID_TURN not in json.dumps(said)
    [waiting] = [m for m in state.list_messages("s") if m.id == queued.id]
    assert waiting.state == state.PENDING


def test_a_quick_long_call_carries_the_queue(lead, entry, path, held):
    queued = _busy_lead(lead)
    held.release.set()
    status, said = _call(path, _tool("finish_worker", name="w1"), _token(), wait="50")
    assert status == 200 and runtime.MID_TURN in _text_of(said)
    [taken] = [m for m in state.list_messages("s") if m.id == queued.id]
    assert taken.channel == state.TOOL_RESULT


def test_a_tool_outside_the_agent_s_set_gets_the_default_mode_s_error(lead, entry, path):
    status, said = _call(path, _tool("recommend", text="x", gate=1))
    assert status == 200
    expected = mcp_server.call(
        mcp_server.build("s", "w1", carry=False), _tool("recommend", text="x", gate=1), HANDSHAKE
    )
    assert said["message"] == expected
    assert said["message"]["result"]["isError"] is True


def test_two_calls_of_one_agent_are_made_side_by_side(lead, entry, path, monkeypatch):
    came, go = threading.Event(), threading.Event()
    real = runtime.status_reasons

    def held(session):
        came.set()
        assert go.wait(10)
        return real(session)

    monkeypatch.setattr(runtime, "status_reasons", held)
    slow = {}
    thread = threading.Thread(target=lambda: slow.update(said=_call(path, _tool("list_agents"))))
    thread.start()
    try:
        assert came.wait(5)
        quick = _within(2, lambda: _call(path, _tool("list_artifacts")))
        assert quick[0] == 200 and quick[1]["message"]["result"]["structuredContent"] == {
            "result": []
        }
        assert thread.is_alive()
    finally:
        go.set()
        thread.join(10)
    assert slow["said"][0] == 200


# The agent's queue rides on a call's answer (agent_api.mcp_call), taken in the transaction
# that keeps it, and only while its client waits.


def _busy_lead(lead):
    state.take_pending("s", "supervisor", state.DELIVERED)
    state.set_status("s", "supervisor", state.BUSY)
    runtime.send_message("s", "w1", "supervisor", "DONE", "the report")
    [queued] = [m for m in state.list_messages("s") if m.state == state.PENDING]
    return queued


def _lead_call(request, call_id=None, until=None):
    me = state.get_agent("s", "supervisor")
    return agent_api.mcp_call(
        _token(),
        agent_client.McpCall("s", "supervisor", me.instance),
        call_id or secrets.token_hex(16),
        request,
        HANDSHAKE,
        None,
        until,
    )


def test_a_call_carries_the_queue_and_its_repeat_takes_no_more(lead):
    queued = _busy_lead(lead)
    call_id = secrets.token_hex(16)
    said = _lead_call(_tool("list_agents"), call_id)
    line = f"{runtime.MID_TURN}\n{runtime.format_messages([queued])}"
    assert said["result"]["structuredContent"]["lado_messages"] == line
    assert said["result"]["content"][-1] == {"type": "text", "text": line}
    [taken] = [m for m in state.list_messages("s") if m.id == queued.id]
    assert (taken.state, taken.channel) == (state.DELIVERED, state.TOOL_RESULT)
    runtime.send_message("s", "w1", "supervisor", "more")
    assert _lead_call(_tool("list_agents"), call_id) == said  # the kept answer
    assert [m.summary for m in state.list_messages("s") if m.state == state.PENDING] == ["more"]


def test_an_error_carries_the_queue_in_its_text(lead):
    queued = _busy_lead(lead)
    said = _lead_call(_tool("read_artifact", name="nothing"))
    assert said["result"]["isError"] is True
    text = said["result"]["content"][0]["text"]
    assert 'no artifact "nothing"' in text
    assert text.endswith(f"{runtime.MID_TURN}\n{runtime.format_messages([queued])}")


def test_a_call_finished_after_its_client_stopped_waiting_takes_nothing(lead):
    queued = _busy_lead(lead)
    said = _lead_call(_tool("list_agents"), until=time.monotonic() - 1)
    assert "lado_messages" not in said["result"]["structuredContent"]
    [left] = [m for m in state.list_messages("s") if m.id == queued.id]
    assert left.state == state.PENDING  # for the turn's end


def test_read_messages_returns_a_waiting_body_and_carries_the_rest(lead):
    report = _busy_lead(lead)
    runtime.send_message("s", "w1", "supervisor", "a line only")
    [line] = [m for m in state.list_messages("s") if m.summary == "a line only"]
    said = _lead_call(_tool("read_messages"))
    [read] = said["result"]["structuredContent"]["result"]
    assert (read["id"], read["body"]) == (report.id, "the report")
    assert said["result"]["structuredContent"]["lado_messages"] == (
        f"{runtime.MID_TURN}\n{runtime.format_messages([line])}"
    )


def test_read_messages_past_the_client_s_wait_leaves_everything_unread(lead):
    report = _busy_lead(lead)
    with pytest.raises(agent_api.NotMade):
        _lead_call(_tool("read_messages"), until=time.monotonic() - 1)
    [left] = [m for m in state.list_messages("s") if m.id == report.id]
    assert left.state == state.PENDING
    said = _lead_call(_tool("read_messages"))  # made again
    assert [r["id"] for r in said["result"]["structuredContent"]["result"]] == [report.id]


class _Death(BaseException):
    """The stand-in for the server's death inside the call's transaction."""


def test_read_messages_cut_before_its_commit_leaves_nothing_read(lead, monkeypatch):
    report = _busy_lead(lead)

    def dies(*args):
        raise _Death

    with monkeypatch.context() as dying:
        dying.setattr(state, "store_request", dies)
        with pytest.raises(_Death):
            _lead_call(_tool("read_messages"))
    [left] = [m for m in state.list_messages("s") if m.id == report.id]
    assert left.state == state.PENDING
    said = _lead_call(_tool("read_messages"))  # its repeat reads it, once
    assert [r["id"] for r in said["result"]["structuredContent"]["result"]] == [report.id]


def test_read_messages_whose_answer_was_lost_after_its_commit_gives_it_again(lead):
    """The server died after the commit that marked the messages read, before its answer
    reached the client: the repeat of the id gets the kept answer, so none is lost."""
    report = _busy_lead(lead)
    call_id = secrets.token_hex(16)
    first = _lead_call(_tool("read_messages"), call_id)  # its answer lost on the way
    [read] = [m for m in state.list_messages("s") if m.id == report.id]
    assert read.state == state.READ
    again = _lead_call(_tool("read_messages"), call_id)
    assert again == first
    [body] = again["result"]["structuredContent"]["result"]
    assert (body["id"], body["body"]) == (report.id, "the report")


# The body's cap is the route's: a call's carries a file, every other route's stays 8 MiB,
# and a request with a token refused is answered before its body is read as JSON.


def _sized(path, route, size, token):
    """(status, answer) of a request whose body is `size` bytes of no JSON."""
    ids = {"Lado-Call-Id": secrets.token_hex(16)}
    return call(path, "POST", route, token, b"x" * size, **ids)


def test_only_a_call_takes_a_body_over_8_mib(lead, entry, path):
    over = agent_socket.MAX_BODY + 1
    token = _token("w1")
    for route in ("/mcp/answer", "/mcp/ready", "/hook/event", "/errors"):
        request = (  # its headers alone: the refusal comes before the body is sent
            f"POST {route} HTTP/1.1\r\nHost: x\r\nLado-Api-Version: 1\r\nLado-Age: 0\r\n"
            f"Lado-Wait: 5\r\nLado-Event-Id: {secrets.token_hex(16)}\r\n"
            f"Authorization: Bearer {token}\r\n{_identity_lines(token)}"
            f"Content-Length: {over}\r\n\r\n"
        ).encode()
        said = raw(path, request, timeout=2)
        assert said == (413, {"error": f"body over {agent_socket.MAX_BODY} bytes"}), route
    assert _sized(path, "/mcp/call", over, token) == (400, {"error": "body: not JSON"})


def test_a_call_with_a_refused_token_is_refused_before_its_body_is_read(lead, entry, path):
    over = agent_socket.MAX_BODY + 1  # within the call's cap, no JSON
    forged = _token("w1")[:-4] + "AAAA"
    assert _sized(path, "/mcp/call", over, forged)[0] == 401
    assert _sized(path, "/mcp/call", over, None) == (401, {"error": "no agent token"})
