"""`lado mcp` in two halves in one process: the front (lado.mcp_stdio) holds the client's
stdio and the answer cache, and reaches LADO's state only through lado.agent_client; the
server half (lado.agent_api) checks the token before it reads anything. The front talks to
the MCP SDK through one backend interface (mcp_stdio.McpBackend)."""

import json
import os
import queue
import shutil
import threading

import agent_helpers
import pytest

from lado import agent_api, agent_client, agent_token, mcp_stdio, runtime, state
from lado.agent_client import McpCall


def _journal(home):
    path = home / "errors.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def _log(home):
    path = home / "hooks.log"
    return path.read_text() if path.exists() else ""


def _me(agent):
    return McpCall("s", agent, state.get_agent("s", agent).instance)


def _token(agent):
    return agent_token.mint("s", agent, state.get_agent("s", agent).instance)


def _ready():
    return [e for e in state.list_events("s") if e.kind == state.MCP_READY]


@pytest.fixture
def session(repo, fake_tmux):
    """Session "s" with its supervisor and a worker w1, no mcp_ready recorded."""
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    agent_helpers.forget_tasks("s")
    with state.connect() as db:
        db.execute("DELETE FROM events WHERE kind = ?", (state.MCP_READY,))


@pytest.fixture
def spies(monkeypatch):
    """The calls of state.get_agent and state.add_event, still made."""
    calls = []
    get_agent, add_event = state.get_agent, state.add_event

    def spied_get(*args, **kwargs):
        calls.append("get_agent")
        return get_agent(*args, **kwargs)

    def spied_add(*args, **kwargs):
        calls.append("add_event")
        return add_event(*args, **kwargs)

    monkeypatch.setattr(state, "get_agent", spied_get)
    monkeypatch.setattr(state, "add_event", spied_add)
    return calls


def test_each_agent_s_own_token_is_not_refused(session, lado_home):
    for agent in ("supervisor", "w1"):
        assert agent_api.mcp_refusal(_token(agent), _me(agent)) is None
    assert "token" not in _log(lado_home)


def test_no_token_is_not_refused_and_logged_once(session, lado_home):
    assert agent_api.mcp_refusal(None, _me("w1")) is None
    assert agent_api.mcp_refusal(None, _me("w1")) is None
    lines = [line for line in _log(lado_home).splitlines() if "token" in line]
    assert lines == [
        "mcp s/w1: no agent token: launched by an earlier LADO, accepted until its next launch"
    ]


def test_without_a_token_only_the_start_s_check_writes_the_no_token_line(session, lado_home):
    """As before the halves: one line per `lado mcp`, also when the agent's config folder
    (which keeps it to one per launch) is gone."""
    shutil.rmtree(lado_home / "agents" / "s" / "w1")
    me = _me("w1")
    assert agent_api.mcp_refusal(None, me) is None
    assert agent_api.mcp_tool_set(None, me) == "worker"
    agent_api.mcp_ready(None, me)
    assert len(_ready()) == 1
    assert len([line for line in _log(lado_home).splitlines() if "no agent token" in line]) == 1


def test_a_token_of_another_launch_is_refused(session, lado_home):
    token = _token("w1")
    assert agent_api.mcp_refusal(token, _me("supervisor")) == "another launch"
    assert "mcp s/supervisor: agent token refused: another launch" in _log(lado_home)
    assert [line["where"] for line in _journal(lado_home)] == ["mcp:token"]
    assert token not in _log(lado_home) + json.dumps(_journal(lado_home))


def test_a_token_whose_key_is_gone_is_refused_with_its_way_out(session, lado_home):
    token = _token("supervisor")
    for key in agent_token.keys_dir().iterdir():
        key.unlink()
    why = agent_api.mcp_refusal(token, _me("supervisor"))
    assert why.startswith("unknown key")
    assert why.endswith("restart the session: lado stop, then lado start")


def test_the_tool_set_is_the_agent_s_row_s(session):
    assert agent_api.mcp_tool_set(_token("supervisor"), _me("supervisor")) == "supervisor"
    assert agent_api.mcp_tool_set(_token("w1"), _me("w1")) == "worker"
    assert agent_api.mcp_tool_set(None, McpCall("s", "gone", "")) == "none"
    with state.connect() as db:
        db.execute("UPDATE agents SET read_only = 1 WHERE name = 'w1'")
    assert agent_api.mcp_tool_set(_token("w1"), _me("w1")) == "read-only"


def test_the_tool_set_of_a_database_of_another_schema_is_none(session, monkeypatch):
    def other_schema(*_):
        raise state.SchemaError("newer")

    token, me = _token("w1"), _me("w1")
    monkeypatch.setattr(state, "get_agent", other_schema)
    assert agent_api.mcp_tool_set(token, me) == "none"


def test_a_token_of_another_launch_gets_no_tool_set_and_reads_no_row(session, lado_home, spies):
    token, me = _token("w1"), _me("supervisor")
    spies.clear()
    with pytest.raises(agent_client.Refused, match="^another launch$"):
        agent_api.mcp_tool_set(token, me)
    assert spies == []
    assert "mcp s/supervisor: agent token refused: another launch" in _log(lado_home)
    assert [line["where"] for line in _journal(lado_home)] == ["mcp:token"]
    assert token not in _log(lado_home) + json.dumps(_journal(lado_home))


def test_mcp_ready_is_recorded_with_the_launch_s_instance(session):
    me = _me("w1")
    agent_api.mcp_ready(_token("w1"), me)
    assert [(e.agent, e.detail) for e in _ready()] == [("w1", me.instance)]


def test_mcp_ready_without_an_instance_records_nothing(session, spies):
    agent_api.mcp_ready(None, McpCall("s", "w1", ""))
    assert _ready() == []
    assert "add_event" not in spies


def test_mcp_ready_of_a_token_of_another_launch_records_nothing(session, lado_home, spies):
    token, me = _token("w1"), _me("supervisor")
    spies.clear()
    agent_api.mcp_ready(token, me)
    assert spies == []
    assert _ready() == []
    assert "mcp s/supervisor: agent token refused: another launch" in _log(lado_home)
    assert [line["where"] for line in _journal(lado_home)] == ["mcp:token"]
    assert token not in _log(lado_home) + json.dumps(_journal(lado_home))


def test_mcp_ready_of_a_database_of_another_schema_does_not_raise(session, monkeypatch):
    def other_schema(*_):
        raise state.SchemaError("newer")

    token, me = _token("w1"), _me("w1")
    monkeypatch.setattr(state, "add_event", other_schema)
    agent_api.mcp_ready(token, me)


# The front, with the server half's calls replaced by recorders and the SDK by a fake backend.

VERSION = "2025-06-18"
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": VERSION,
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "1"},
    },
}
INITIALIZED = {"jsonrpc": "2.0", "method": "notifications/initialized"}
GREETING = {"protocolVersion": VERSION, "capabilities": {}, "serverInfo": {"name": "fake"}}
TOOLS = {"tools": [{"name": "only_a_worker_s", "inputSchema": {"type": "object"}}]}
TOKEN = "the front's token"


def _request(id, method):
    return {"jsonrpc": "2.0", "id": id, "method": method}


def _answer(id, result):
    return {"jsonrpc": "2.0", "id": id, "result": result}


class _Released(Exception):
    """A held backend let go by its test's end: the front stops instead of going on."""


_held = []


@pytest.fixture(autouse=True)
def _release_held():
    """Every backend is let go when its test ends, passed or failed, so no thread of the
    front outlives its test."""
    yield
    while _held:
        _held.pop().release()


class _Backend:
    """An MCP backend held at `load` until `go` is set; what the front sends it is in `got`,
    its answers are what the test `answer`s, and its `run` ends with the front's input or
    raises `fails`."""

    def __init__(self, fails=None):
        self.go = threading.Event()
        self.got = queue.Queue()
        self.opened = []
        self._out = queue.Queue()
        self._ended = threading.Event()
        self._fails = fails
        self._released = False
        _held.append(self)

    def release(self):
        self._released = True
        self.go.set()
        self._ended.set()

    def load(self):
        assert self.go.wait(10), "never let go"
        if self._released:
            raise _Released

    def open(self, token, call, record_ready):
        self.opened.append((token, call, record_ready))
        return mcp_stdio.McpStream(self._send, self._out.get, self._run)

    def _send(self, line):
        if line is None:
            self._ended.set()
        else:
            self.got.put(json.loads(line))

    def _run(self):
        if self._fails:
            raise self._fails
        assert self._ended.wait(10), "the front never ended the backend's input"
        if self._released:
            raise _Released
        self._out.put(b"")

    def answer(self, message):
        self._out.put(json.dumps(message).encode() + b"\n")


class _Client:
    """A client of a front on `backend` that runs in a thread, over two pipes."""

    def __init__(self, backend):
        front_in, to_front = os.pipe()
        from_front, front_out = os.pipe()
        self._to_front, self._from_front = os.fdopen(to_front, "w"), os.fdopen(from_front)
        self.code = queue.Queue()
        self.front = mcp_stdio.Front(
            "s",
            "supervisor",
            "abc",
            os.fdopen(front_in, "rb"),
            os.fdopen(front_out, "wb"),
            die=self.code.put,  # not the test's process
            token=TOKEN,
            backend=backend,
        )
        self._received = queue.Queue()
        threading.Thread(target=self._run, daemon=True).start()
        threading.Thread(target=self._receive, daemon=True).start()

    def _run(self):
        try:
            self.code.put(self.front.run())
        except BaseException as error:
            self.code.put(error)

    def _receive(self):
        for line in self._from_front:
            self._received.put(json.loads(line))
        self._received.put(None)

    def send(self, *messages):
        for message in messages:
            self._to_front.write(json.dumps(message) + "\n")
        self._to_front.flush()

    def receive(self):
        return self._received.get(timeout=10)

    def close(self):
        self._to_front.close()
        rest = []
        while (message := self.receive()) is not None:
            rest.append(message)
        return rest, self.code.get(timeout=10)


@pytest.fixture
def calls(monkeypatch, lado_home):
    """The front's calls of the server half, recorded: the supervisor's tool set is a
    worker's, so the front's cache key can only come from this call."""
    made = []

    def tool_set(token, call):
        made.append(("mcp_tool_set", token, call))
        return "worker"

    monkeypatch.setattr(agent_client, "mcp_tool_set", tool_set)
    monkeypatch.setattr(agent_client, "mcp_ready", lambda *args: made.append(("mcp_ready", *args)))
    lado_home.mkdir(parents=True, exist_ok=True)
    return made


def _warm():
    mcp_stdio.write_cache(
        mcp_stdio.cache_key("worker"), {VERSION: {"initialize": GREETING, "tools/list": TOOLS}}
    )


def test_the_front_keys_its_cache_by_the_tool_set_of_the_server_half(calls):
    _warm()
    backend = _Backend()
    client = _Client(backend)
    client.send(INITIALIZE)
    greeting = {**GREETING, "instructions": mcp_stdio.instructions("s", "supervisor")}
    assert client.receive() == _answer(1, greeting)
    client.send(INITIALIZED, _request(2, "tools/list"))
    assert client.receive() == _answer(2, TOOLS)
    me = McpCall("s", "supervisor", "abc")
    assert calls[0] == ("mcp_tool_set", TOKEN, me)
    backend.go.set()
    assert client.close() == ([], 0)


def test_the_front_records_mcp_ready_through_the_server_half_once(calls):
    _warm()
    backend = _Backend()
    client = _Client(backend)
    client.send(INITIALIZE)
    client.receive()
    client.send(INITIALIZED, _request(2, "tools/list"), _request(3, "tools/list"))
    assert [client.receive()["id"], client.receive()["id"]] == [2, 3]
    me = McpCall("s", "supervisor", "abc")
    assert [call for call in calls if call[0] == "mcp_ready"] == [("mcp_ready", TOKEN, me)]
    backend.go.set()
    assert client.close() == ([], 0)
    assert backend.opened == [(TOKEN, me, False)]


def test_a_cold_front_hands_the_backend_the_client_s_lines_in_order(calls):
    backend = _Backend()
    client = _Client(backend)
    client.send(INITIALIZE, INITIALIZED, _request(2, "tools/list"))
    backend.go.set()
    assert [backend.got.get(timeout=10) for _ in range(3)] == [
        INITIALIZE,
        INITIALIZED,
        _request(2, "tools/list"),
    ]
    backend.answer(_answer(1, GREETING))
    backend.answer(_answer(2, TOOLS))
    assert [client.receive(), client.receive()] == [_answer(1, GREETING), _answer(2, TOOLS)]
    assert client.close() == ([], 0)
    assert backend.opened == [(TOKEN, McpCall("s", "supervisor", "abc"), True)]
    assert [call[0] for call in calls] == ["mcp_tool_set"]  # the backend records it


def test_the_backend_s_answers_to_what_the_front_answered_do_not_reach_the_client(calls):
    _warm()
    backend = _Backend()
    client = _Client(backend)
    client.send(INITIALIZE)
    client.receive()
    client.send(INITIALIZED, _request(2, "tools/list"))
    client.receive()
    backend.go.set()
    got = [backend.got.get(timeout=10) for _ in range(3)]
    assert got == [INITIALIZE, INITIALIZED, _request("lado-check-1", "tools/list")]
    backend.answer(_answer(1, {**GREETING, "instructions": "the SDK's"}))
    backend.answer(_answer("lado-check-1", TOOLS))
    client.send(_request(3, "ping"))
    assert backend.got.get(timeout=10) == _request(3, "ping")
    backend.answer(_answer(3, {}))
    assert client.receive() == _answer(3, {})  # the first the client gets from the backend
    assert client.close() == ([], 0)


def test_an_error_of_the_backend_s_run_ends_the_front_with_it(calls):
    backend = _Backend(fails=RuntimeError("the SDK failed"))
    client = _Client(backend)
    backend.go.set()
    error = client.code.get(timeout=10)
    assert isinstance(error, RuntimeError) and str(error) == "the SDK failed"
