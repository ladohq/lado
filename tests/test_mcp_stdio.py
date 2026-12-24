import dataclasses
import io
import json
import os
import queue
import subprocess
import sys
import threading
import time
import types

import agent_helpers
import pytest

from lado import agent_api, agent_token, mcp_server, mcp_stdio, runtime, state, telemetry


def _modules_after(code: str) -> set[str]:
    """The modules a fresh Python has loaded after `code`."""
    shown = f"{code}; import sys; print(' '.join(sys.modules))"
    done = subprocess.run([sys.executable, "-c", shown], capture_output=True, text=True, check=True)
    return set(done.stdout.split())


def test_the_tool_set_is_what_the_agent_s_row_says(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    agent_helpers.forget_tasks("s")
    lead, worker = state.get_agent("s", "supervisor"), state.get_agent("s", "w1")
    assert agent_api.tool_set(None) == "none"
    assert agent_api.tool_set(worker) == "worker"
    assert agent_api.tool_set(dataclasses.replace(worker, read_only=True)) == "read-only"
    assert agent_api.tool_set(lead) == "supervisor"
    lead_read_only = dataclasses.replace(lead, read_only=True)
    assert agent_api.tool_set(lead_read_only) == "read-only-supervisor"


def test_the_supervisor_s_name_is_the_runtime_s():
    """agent_api keeps its own copy of the name: it does not import lado.runtime."""
    assert agent_api.SUPERVISOR == runtime.SUPERVISOR


def test_the_instructions_name_the_agent_and_its_session():
    assert mcp_stdio.instructions("s", "w1") == 'You are agent "w1" in LADO session "s".'


def test_the_front_imports_neither_the_sdk_nor_lado_s_heavy_modules():
    loaded = _modules_after("import lado.mcp_stdio")
    assert not {"mcp", "mcp_types", "pydantic", "lado.mcp_server", "lado.runtime"} & loaded


def test_the_server_half_loads_no_front():
    """`lado server` and an in-process hook load lado.agent_api; the front is lado mcp's."""
    assert "lado.mcp_stdio" not in _modules_after("import lado.agent_api")


def test_the_sdk_s_server_still_has_the_private_server_the_server_half_runs():
    """MCPServer.run_stdio_async runs it; the server half does the same on its own streams
    (mcp_server.answer). The SDK is pinned below 3: this fails first when it goes."""
    assert hasattr(mcp_server.build("s", "a"), "_lowlevel_server")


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


def _request(id, method, params=None):
    return {"jsonrpc": "2.0", "id": id, "method": method, **({"params": params} if params else {})}


_held = []
_clients = []


@pytest.fixture(autouse=True)
def _release_held():
    """Every held call is let go when its test ends, passed or failed, and each
    front's run is waited for, so no thread of the front outlives its test and fails in the
    next one."""
    yield
    while _held:
        _held.pop().release()
    while _clients:
        _clients.pop().ended()


def _hold(monkeypatch, module, name):
    """`module.name` held, each call, until `go` is set or its test ends; `came` is set once
    a call has come. One let go by its test's end is refused instead of calling the real
    one, which on a thread nobody waits for would read the next test's LADO_HOME; the front
    answers a refusal and touches nothing."""
    came, go, ended = threading.Event(), threading.Event(), threading.Event()

    def release():
        ended.set()
        go.set()

    _held.append(types.SimpleNamespace(release=release))
    real = getattr(module, name)

    def held(*args, **kwargs):
        came.set()
        assert go.wait(10), "never let go"
        if ended.is_set():
            raise mcp_stdio.agent_client.Refused("the test ended")
        return real(*args, **kwargs)

    monkeypatch.setattr(module, name, held)
    return came, go


class _HeldWire:
    """The wire to the client (`around`), each write held until `go` is set or its test
    ends; `came` is set once a write has begun."""

    def __init__(self):
        self._wire = None
        self.came, self.go = threading.Event(), threading.Event()
        _held.append(types.SimpleNamespace(release=self.go.set))

    def around(self, wire):
        self._wire = wire
        return self

    def write(self, data):
        self.came.set()
        assert self.go.wait(10), "never let go"
        return self._wire.write(data)

    def flush(self):
        self._wire.flush()

    def close(self):
        self._wire.close()


class _Client:
    """A client of a front that runs in a thread, over two pipes, for `agent` of session s
    with its launch's token; its server half the test's entry (agent_api_here)."""

    def __init__(self, agent="supervisor", wire=None):
        """`wire` wraps the wire to the client, if given."""
        instance = state.get_agent("s", agent).instance
        front_in, to_front = os.pipe()
        from_front, front_out = os.pipe()
        self._to_front, self._from_front = os.fdopen(to_front, "w"), os.fdopen(from_front)
        self.code = queue.Queue()  # what run() returned or raised
        # How the process would end, in order: ("die", code), ("run", what run() gave).
        self.ends = queue.Queue()
        self.how = None  # by close: "die" or "run", whichever ended the process first
        wire_out = os.fdopen(front_out, "wb")
        self.front = mcp_stdio.Front(
            "s",
            agent,
            instance,
            os.fdopen(front_in, "rb"),
            wire(wire_out) if wire else wire_out,
            die=lambda code: self.ends.put(("die", code)),  # not the test's process
            token=agent_token.mint("s", agent, instance),
        )
        self._done = threading.Event()  # run() has returned or raised
        self._received = queue.Queue()
        _clients.append(self)
        threading.Thread(target=self._run, daemon=True).start()
        threading.Thread(target=self._receive, daemon=True).start()

    def _run(self):
        try:
            outcome = self.front.run()
        except BaseException as error:
            outcome = error
        self.code.put(outcome)
        self.ends.put(("run", outcome))
        self._done.set()

    def _receive(self):
        for line in self._from_front:
            self._received.put(json.loads(line))
        self._received.put(None)

    def send(self, *messages):
        for message in messages:
            self._to_front.write(json.dumps(message) + "\n")
        self._to_front.flush()

    def receive(self, timeout=10):
        return self._received.get(timeout=timeout)

    def nothing_yet(self):
        """Nothing is sent to the client within a moment."""
        with pytest.raises(queue.Empty):
            self._received.get(timeout=0.3)
        return True

    def close_input(self):
        if not self._to_front.closed:
            self._to_front.close()

    def no_end_yet(self):
        """The process does not end within a moment."""
        with pytest.raises(queue.Empty):
            self.ends.get(timeout=0.3)
        return True

    def close(self, timeout=10):
        """End the client's input: what the front sent that the test did not take, and the
        code the process ends with within `timeout`, by the front's `die` or by its run()'s
        return, whichever comes first (in `how`). A recorded `die` ends nothing, so after it
        the stream's end is not waited for."""
        self.close_input()
        how, code = self.ends.get(timeout=timeout)
        self.how = how
        rest = []
        if how == "run":
            while (message := self.receive()) is not None:
                rest.append(message)
        while not self._received.empty():
            if (message := self._received.get()) is not None:
                rest.append(message)
        return rest, code

    def ended(self):
        """Wait for run() to end, the client's input closed: nothing holds the front."""
        self.close_input()
        assert self._done.wait(10), "the front's run never ended"


def _ready(agent="supervisor"):
    instance = state.get_agent("s", agent).instance
    return [e for e in state.list_events("s") if (e.kind, e.detail) == (state.MCP_READY, instance)]


@pytest.fixture
def session(repo, fake_tmux, agent_api_here, monkeypatch):
    """Session s with its supervisor and w1, no listing recorded yet; the server half the
    test's entry, and the supervisor's token in the environment, as its `lado mcp` has it
    (its error reports take it)."""
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    agent_helpers.forget_tasks("s")
    with state.connect() as db:
        db.execute("DELETE FROM events WHERE kind = ?", (state.MCP_READY,))
    instance = state.get_agent("s", "supervisor").instance
    monkeypatch.setenv(agent_token.VARIABLE, agent_token.mint("s", "supervisor", instance))


# At the end of its client's input the front ends the process at once, in each state: the
# client closes the input to end its server and reads nothing after it (on macOS no signal
# follows, LAD-338).


def test_the_front_ends_at_the_end_of_its_input_before_any_line(session):
    client = _Client()
    assert (client.close(timeout=1), client.how) == (([], 0), "die")


def test_the_front_ends_at_the_end_of_its_input_after_an_answer(session):
    client = _Client()
    client.send(INITIALIZE)
    assert client.receive()["id"] == 1
    assert (client.close(timeout=1), client.how) == (([], 0), "die")


def test_the_front_ends_at_the_end_of_its_input_during_a_tool_call(session, monkeypatch):
    came, _ = _hold(monkeypatch, state, "status_since")  # list_agents' first read
    client = _Client()
    client.send(INITIALIZE, INITIALIZED)
    assert client.receive()["id"] == 1
    client.send(_request(2, "tools/call", {"name": "list_agents", "arguments": {}}))
    assert came.wait(10)
    # The call gets no answer.
    assert (client.close(timeout=1), client.how) == (([], 0), "die")


def test_the_front_ends_only_after_the_line_it_writes_to_the_client(session):
    wire = _HeldWire()
    client = _Client(wire=wire.around)
    client.send(_request(1, "ping"))
    assert wire.came.wait(10)
    client.close_input()
    assert client.no_end_yet()
    wire.go.set()
    assert client.receive() == {"jsonrpc": "2.0", "id": 1, "result": {}}  # whole
    assert (client.close(timeout=1), client.how) == (([], 0), "die")


def test_a_client_that_stopped_reading_does_not_hold_the_front_s_end(session):
    wire = _HeldWire()  # never let go: the client reads nothing
    client = _Client(wire=wire.around)
    client.send(INITIALIZE)
    assert wire.came.wait(10)
    began = time.monotonic()
    assert (client.close(timeout=2), client.how) == (([], 0), "die")
    assert time.monotonic() - began < 2


# The front sends each request of the client to the server half, whose SDK answers it, and
# never loads the SDK.

META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
}
CALL = {"name": "list_agents", "arguments": {}}  # a tool the server runs
# The last tool the front's SDK once ran: no such question, so it changes nothing.
OTHER = {"name": "start_session", "arguments": {"name": "x", "question": 999999}}
FINISH_W1 = {"name": "w1", "discard": True}


def test_the_front_relays_the_housekeeping_to_the_server(session):
    client = _Client()
    client.send(INITIALIZE, INITIALIZED, _request(2, "tools/list"), _request(3, "ping"))
    client.send(_request(4, "tools/list"))
    answers = [client.receive() for _ in range(4)]
    assert client.nothing_yet()
    assert len(_ready()) == 1  # by the front, after its first tools/list
    assert client.close() == ([], 0)
    initialized, tools = answers[:2]
    assert initialized["id"] == 1 and initialized["result"]["protocolVersion"] == VERSION
    assert initialized["result"]["instructions"] == mcp_stdio.instructions("s", "supervisor")
    assert tools["id"] == 2 and "spawn_worker" in {t["name"] for t in tools["result"]["tools"]}
    assert answers[2] == {"jsonrpc": "2.0", "id": 3, "result": {}}
    assert answers[3] == {**answers[1], "id": 4}


def test_a_2026_client_is_answered_and_its_listen_held(session):
    client = _Client()
    listen = _request("L", "subscriptions/listen", {"_meta": META, "notifications": {}})
    client.send(_request(1, "server/discover", {"_meta": META}), listen)
    client.send(_request(2, "tools/list", {"_meta": META}))
    discovered, acknowledged, tools = (client.receive() for _ in range(3))
    assert discovered["id"] == 1 and "2026-07-28" in discovered["result"]["supportedVersions"]
    assert acknowledged["method"] == "notifications/subscriptions/acknowledged"
    assert tools["id"] == 2 and "spawn_worker" in {t["name"] for t in tools["result"]["tools"]}
    assert client.nothing_yet()  # the listen stays open
    assert len(_ready()) == 1
    assert client.close() == ([], 0)


def test_start_session_is_the_server_s(session):
    client = _Client()
    client.send(INITIALIZE, INITIALIZED, _request(2, "tools/list"))
    assert [client.receive()["id"], client.receive()["id"]] == [1, 2]
    client.send(_request(3, "tools/call", OTHER))
    called = client.receive()
    assert called["id"] == 3 and called["result"]["isError"] is True
    assert "no question #999999" in json.dumps(called["result"])
    client.send(_request(4, "ping"))
    assert client.receive() == {"jsonrpc": "2.0", "id": 4, "result": {}}
    assert client.close() == ([], 0)
    assert len(_ready()) == 1


def test_a_2026_tool_call_is_the_server_s_without_a_handshake(session):
    client = _Client()
    client.send(_request(1, "server/discover", {"_meta": META}))
    assert client.receive()["id"] == 1
    client.send(_request(2, "tools/call", {**OTHER, "_meta": META}))
    called = client.receive()
    assert called["id"] == 2 and called["result"]["resultType"] == "complete"
    assert client.close() == ([], 0)


@pytest.mark.parametrize(
    "request_",
    [
        _request(3, "tools/call", {"name": "no_such_tool", "arguments": {}}),
        _request(3, "resources/read", {"uri": "lado://nothing"}),
        _request(3, "no/such/method"),
    ],
)
def test_any_other_request_is_the_server_s(session, request_):
    client = _Client()
    client.send(INITIALIZE, INITIALIZED)
    assert client.receive()["id"] == 1
    client.send(request_)
    said = client.receive()
    assert client.close() == ([], 0)
    assert said["id"] == 3 and ("error" in said or said["result"]["isError"] is True), said


def test_a_notification_an_answer_and_a_line_that_is_no_request_go_nowhere(session):
    client = _Client()
    cancelled = {"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"x": 1}}
    answer = {"jsonrpc": "2.0", "id": "s-1", "result": {}}  # to a request of a server's
    client.send(cancelled, INITIALIZE, INITIALIZED, answer, "not a request", [1, 2])
    client.send(_request(2, "tools/call", OTHER), cancelled, _request(3, "ping"))
    assert client.receive()["id"] == 1
    assert {client.receive()["id"], client.receive()["id"]} == {2, 3}  # a call in any order
    assert client.nothing_yet()
    assert client.close() == ([], 0)


def test_a_tool_call_without_a_tool_s_name_gets_the_front_s_error(session):
    client = _Client()
    client.send(INITIALIZE, INITIALIZED, _request(2, "tools/call", {"arguments": {}}))
    assert client.receive()["id"] == 1
    error = {"code": mcp_stdio.INVALID_PARAMS, "message": "tools/call without a tool's name"}
    assert client.receive() == {"jsonrpc": "2.0", "id": 2, "error": error}
    assert client.close() == ([], 0)


def test_a_call_of_a_tool_is_the_server_s(session):
    client = _Client()
    client.send(INITIALIZE, INITIALIZED, _request(2, "tools/list"))
    assert [client.receive()["id"], client.receive()["id"]] == [1, 2]
    client.send(_request(3, "tools/call", CALL))
    called = client.receive()
    assert called["id"] == 3
    assert called["result"]["structuredContent"]["result"][0]["name"] == "supervisor"
    assert client.close() == ([], 0)


def test_list_models_is_the_server_s(session):
    client = _Client()
    client.send(INITIALIZE, INITIALIZED)
    assert client.receive()["id"] == 1
    listed = {"name": "list_models", "arguments": {}}
    client.send(_request(2, "tools/call", listed))
    called = client.receive()
    assert called["id"] == 2 and called["result"]["isError"] is False, called
    assert client.close() == ([], 0)
    assert "builtin" in json.dumps(called["result"])


def test_finish_worker_is_the_server_s(session):
    client = _Client()
    client.send(INITIALIZE, INITIALIZED)
    assert client.receive()["id"] == 1
    nobody = {"name": "finish_worker", "arguments": {"name": "nobody"}}
    client.send(_request(2, "tools/call", nobody))
    refused = client.receive()
    assert refused["result"]["isError"] is True
    assert 'no worker "nobody"' in refused["result"]["content"][0]["text"]
    client.send(_request(3, "tools/call", {"name": "finish_worker", "arguments": FINISH_W1}))
    finished = client.receive()
    assert client.close() == ([], 0)
    text = finished["result"]["content"][0]["text"]
    assert json.loads(text)["finished"] == "discarded", finished
    assert state.get_agent("s", "w1") is None


def test_a_slow_call_holds_up_no_quick_one_and_answers_come_as_they_are_made(session, monkeypatch):
    came, go = threading.Event(), threading.Event()
    _held.append(types.SimpleNamespace(release=go.set))
    real = mcp_stdio.agent_client.mcp_call

    def call(token, call, request, initialize):
        if request["params"]["name"] == "list_agents":
            came.set()
            assert go.wait(10)
        return real(token, call, request, initialize)

    monkeypatch.setattr(mcp_stdio.agent_client, "mcp_call", call)
    client = _Client()
    client.send(INITIALIZE, INITIALIZED)
    assert client.receive()["id"] == 1
    client.send(_request(2, "tools/call", CALL))
    assert came.wait(5)
    client.send(_request(3, "tools/call", {"name": "list_artifacts", "arguments": {}}))
    client.send(_request(4, "ping"))
    assert {client.receive()["id"], client.receive()["id"]} == {3, 4}  # not waiting for 2
    go.set()
    assert client.receive()["id"] == 2
    assert client.close() == ([], 0)


@pytest.mark.parametrize(
    ("error", "said"),
    [
        (
            mcp_stdio.agent_client.CallFailed(mcp_stdio.agent_client.NOT_MADE),
            mcp_stdio.agent_client.NOT_MADE,
        ),
        (
            mcp_stdio.agent_client.Refused("another launch"),
            "the agent's token is refused: another launch",
        ),
        (
            mcp_stdio.agent_client.Failed(500, "internal error"),
            "LADO server failed: 500 internal error",
        ),
    ],
)
def test_a_call_the_server_does_not_answer_gets_an_error_and_the_front_goes_on(
    session, monkeypatch, error, said
):
    journaled = []
    monkeypatch.setattr(
        telemetry, "record_client", lambda error, *_: journaled.append(error["where"])
    )
    real = mcp_stdio.agent_client.mcp_call
    failing = [error, error]

    def call(token, call, request, initialize):
        if failing:
            raise failing.pop()
        return real(token, call, request, initialize)

    monkeypatch.setattr(mcp_stdio.agent_client, "mcp_call", call)
    client = _Client()
    client.send(INITIALIZE, INITIALIZED)
    assert client.receive()["id"] == 1
    client.send(_request(2, "tools/call", CALL))
    refused = {"code": mcp_stdio.INTERNAL_ERROR, "message": said}
    assert client.receive() == {"jsonrpc": "2.0", "id": 2, "error": refused}
    client.send(_request(3, "tools/call", CALL))
    assert client.receive()["error"] == refused
    client.send(_request(4, "tools/call", CALL))
    assert "result" in client.receive()
    assert client.close() == ([], 0)
    failed = isinstance(error, mcp_stdio.agent_client.Failed)
    assert journaled == (["mcp:stdio"] if failed else [])  # once


def test_a_failure_of_a_call_that_changes_state_says_where_to_check(session, monkeypatch):
    journaled = []
    monkeypatch.setattr(
        telemetry,
        "record_client",
        lambda error, *_: journaled.append((error["where"], error["message"])),
    )

    def call(token, call, request, initialize):
        raise mcp_stdio.agent_client.Failed(500, "internal error")

    monkeypatch.setattr(mcp_stdio.agent_client, "mcp_call", call)
    monkeypatch.setenv("ONLY_IN_THE_FRONT", "a secret of the front")
    client = _Client()
    client.send(INITIALIZE, INITIALIZED)
    assert client.receive()["id"] == 1
    client.send(_request(2, "tools/call", {"name": "finish_worker", "arguments": FINISH_W1}))
    assert client.receive()["error"]["message"] == (
        "LADO server failed: 500 internal error; check list_agents before calling it again"
    )
    client.send(_request(3, "tools/call", CALL))
    assert client.receive()["error"]["message"] == "LADO server failed: 500 internal error"
    assert client.close() == ([], 0)
    assert journaled == [("mcp:stdio", "500 internal error")]
    assert "a secret of the front" not in json.dumps(journaled)


def test_a_call_without_an_id_goes_nowhere_and_the_front_goes_on(session):
    """A notification-shaped tools/call is no request the server can answer: nothing is due,
    and the front neither fails nor stops answering."""
    client = _Client()
    client.send(INITIALIZE, INITIALIZED)
    assert client.receive()["id"] == 1
    client.send({"jsonrpc": "2.0", "method": "tools/call", "params": CALL})
    client.send(_request(2, "ping"))
    assert client.receive() == {"jsonrpc": "2.0", "id": 2, "result": {}}
    assert client.no_end_yet()
    assert client.close() == ([], 0)


def test_the_front_ends_at_once_while_a_call_is_made(session, monkeypatch):
    came, _ = _hold(monkeypatch, mcp_stdio.agent_client, "mcp_call")
    client = _Client()
    client.send(INITIALIZE)
    assert client.receive()["id"] == 1
    client.send(_request(2, "tools/call", CALL))
    assert came.wait(10)
    assert (client.close(timeout=1), client.how) == (([], 0), "die")


def test_a_failed_record_of_the_listing_is_tried_again_at_the_next(session, monkeypatch):
    real, failing = mcp_stdio.agent_client.mcp_ready, [mcp_stdio.agent_client.Unreachable("x")]

    def ready(token, call):
        if failing:
            raise failing.pop()
        return real(token, call)

    monkeypatch.setattr(mcp_stdio.agent_client, "mcp_ready", ready)
    client = _Client()
    client.send(INITIALIZE, INITIALIZED, _request(2, "tools/list"))
    assert [client.receive()["id"], client.receive()["id"]] == [1, 2]
    assert _ready() == []  # the record failed; the listing was answered all the same
    client.send(_request(3, "tools/list"))
    assert client.receive()["id"] == 3
    assert len(_ready()) == 1
    client.send(_request(4, "tools/list"))
    assert client.receive()["id"] == 4
    assert len(_ready()) == 1  # once
    assert client.close() == ([], 0)


@pytest.mark.parametrize(
    ("error", "said"),
    [
        (mcp_stdio.agent_client.Unreachable("gone"), "LADO server is unreachable"),
        (mcp_stdio.agent_client.NoAnswer(), "LADO server did not answer"),
        (
            mcp_stdio.agent_client.Refused("another launch"),
            "the agent's token is refused: another launch",
        ),
        (mcp_stdio.agent_client.Failed(404, "not found"), "LADO server failed: 404 not found"),
    ],
)
def test_a_request_the_server_does_not_answer_gets_an_error_and_the_front_goes_on(
    session, monkeypatch, error, said
):
    journaled = []
    monkeypatch.setattr(
        telemetry, "record_client", lambda error, *_: journaled.append(error["where"])
    )
    real = mcp_stdio.agent_client.mcp_answer
    failing = [error, error]  # the first listing, and the second

    def answer(token, call, request, initialize):
        if request["method"] == "tools/list" and failing:
            raise failing.pop()
        return real(token, call, request, initialize)

    monkeypatch.setattr(mcp_stdio.agent_client, "mcp_answer", answer)
    client = _Client()
    client.send(INITIALIZE, INITIALIZED)
    assert client.receive()["id"] == 1
    client.send(_request(2, "tools/list"), _request(3, "tools/list"))
    for id in (2, 3):
        refused = {"code": mcp_stdio.INTERNAL_ERROR, "message": said}
        assert client.receive() == {"jsonrpc": "2.0", "id": id, "error": refused}
    assert _ready() == []
    client.send(_request(4, "tools/list"))
    assert "tools" in client.receive()["result"]
    assert len(_ready()) == 1
    assert client.close() == ([], 0)
    failed = isinstance(error, mcp_stdio.agent_client.Failed)
    assert journaled == (["mcp:stdio"] if failed else [])  # once


def test_the_front_ends_at_once_while_the_server_is_asked(session, monkeypatch):
    came, _ = _hold(monkeypatch, mcp_stdio.agent_client, "mcp_answer")
    client = _Client()
    client.send(INITIALIZE)
    assert came.wait(10)
    assert (client.close(timeout=1), client.how) == (([], 0), "die")


def test_a_failure_of_the_front_s_threads_is_journaled_and_ends_the_process(session, monkeypatch):
    journaled, ended = [], queue.Queue()
    monkeypatch.setattr(
        telemetry, "record_client", lambda error, *_: journaled.append(error["where"])
    )

    class Broken(io.BytesIO):
        def readline(self, *_):
            raise RuntimeError("broken")

    instance = state.get_agent("s", "supervisor").instance
    token = agent_token.mint("s", "supervisor", instance)
    front = mcp_stdio.Front(
        "s", "supervisor", instance, Broken(), io.BytesIO(), die=ended.put, token=token
    )
    threading.Thread(target=front.run, daemon=True).start()
    assert ended.get(timeout=10) == 1
    assert journaled == ["mcp:stdio"]


def test_the_front_owns_the_process_s_stdin_and_stdout():
    """As the SDK's stdio_server does: a tool's child process reads no input of the client
    and writes nothing onto the wire."""
    code = (
        "import os; from lado import mcp_stdio; wire_in, wire_out = mcp_stdio.claim_stdio(); "
        "os.write(1, b'stray'); assert os.read(0, 9) == b''; "
        "wire_out.write(wire_in.readline()); wire_out.flush()"
    )
    done = subprocess.run(
        [sys.executable, "-c", code], input=b"line\n", capture_output=True, check=True
    )
    assert (done.stdout, done.stderr) == (b"line\n", b"stray")


def _hooks_log(home) -> str:
    path = home / "hooks.log"
    return path.read_text() if path.exists() else ""


def _main_with(monkeypatch, agent, token, claimed):
    """mcp_stdio.main for `agent` of session s with `token` (None: without), stdio claimed
    into `claimed` and the front not run."""
    me = state.get_agent("s", agent)
    monkeypatch.setenv("LADO_SESSION", "s")
    monkeypatch.setenv("LADO_AGENT", agent)
    monkeypatch.setenv("LADO_INSTANCE", me.instance)
    if token is None:
        monkeypatch.delenv(agent_token.VARIABLE, raising=False)
    else:
        monkeypatch.setenv(agent_token.VARIABLE, token)
    monkeypatch.setattr(mcp_stdio, "claim_stdio", lambda: claimed.append(1) or (None, None))
    monkeypatch.setattr(mcp_stdio.Front, "run", lambda self: 0)
    return mcp_stdio.main()


def test_lado_mcp_with_a_wrong_token_ends_before_it_serves(session, lado_home, monkeypatch):
    w1 = state.get_agent("s", "w1")
    claimed = []
    with pytest.raises(SystemExit, match="token is refused: another launch") as ended:
        _main_with(monkeypatch, "supervisor", agent_token.mint("s", "w1", w1.instance), claimed)
    assert claimed == []
    assert "token" in str(ended.value)
    log = (lado_home / "hooks.log").read_text()
    assert "mcp s/supervisor: agent token refused: another launch" in log
    journal = [json.loads(line) for line in (lado_home / "errors.jsonl").read_text().splitlines()]
    assert [line["where"] for line in journal] == ["mcp:token"]


def test_lado_mcp_whose_key_is_gone_says_to_restart_the_session(session, lado_home, monkeypatch):
    me = state.get_agent("s", "supervisor")
    token = agent_token.mint("s", "supervisor", me.instance)
    for key in agent_token.keys_dir().iterdir():
        key.unlink()
    claimed = []
    with pytest.raises(SystemExit, match="the agent's token is refused: unknown key"):
        _main_with(monkeypatch, "supervisor", token, claimed)
    assert claimed == []
    assert "restart the session: lado stop, then lado start" in _hooks_log(lado_home)


def test_lado_mcp_whose_key_cannot_be_read_says_to_restart_the_session(
    session, lado_home, monkeypatch
):
    me = state.get_agent("s", "supervisor")
    token = agent_token.mint("s", "supervisor", me.instance)
    [key] = agent_token.keys_dir().iterdir()
    key.unlink()
    key.mkdir()
    claimed = []
    with pytest.raises(SystemExit, match="the agent's token is refused: unknown key"):
        _main_with(monkeypatch, "supervisor", token, claimed)
    assert claimed == []
    assert "restart the session: lado stop, then lado start" in _hooks_log(lado_home)


def test_lado_mcp_with_its_token_serves(session, lado_home, monkeypatch):
    me = state.get_agent("s", "supervisor")
    claimed = []
    token = agent_token.mint("s", "supervisor", me.instance)
    assert _main_with(monkeypatch, "supervisor", token, claimed) == 0
    assert claimed == [1]
    log = lado_home / "hooks.log"
    assert not log.exists() or "token" not in log.read_text()


# A front of an agent an older LADO launched in its own process: no server's address.


def _older_front(lado_home, *messages: dict, lines: tuple[bytes, ...] = ()) -> tuple:
    """`lado mcp` of such an agent of session s, w1, in a process of its own, fed `messages`
    then `lines`, its input then closed: its answers, its exit code, its stderr and the
    modules it had loaded at its end."""
    lado_home.mkdir(parents=True, exist_ok=True)
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("LADO_AGENT_API_ADDRESS", "LADO_AGENT_API_QUEUE")
    }
    env.update(LADO_HOME=str(lado_home), LADO_SESSION="s", LADO_AGENT="w1", LADO_INSTANCE="i1")
    env[agent_helpers.OLD_MODE_VARIABLE] = agent_helpers.OLD_MODE
    code = (
        "import sys; from lado import mcp_stdio; code = mcp_stdio.main(); "
        "print('MODULES', ' '.join(sys.modules), file=sys.stderr); sys.exit(code)"
    )
    sent = b"".join(json.dumps(m).encode() + b"\n" for m in messages) + b"".join(lines)
    done = subprocess.run(
        [sys.executable, "-c", code], input=sent, capture_output=True, env=env, timeout=30
    )
    answers = [json.loads(line) for line in done.stdout.splitlines()]
    stderr = done.stderr.decode()
    loaded = set(stderr.rsplit("MODULES ", 1)[1].split()) if "MODULES " in stderr else set()
    return answers, done.returncode, stderr, loaded


def test_a_front_without_the_server_s_address_answers_with_the_restart_notice(lado_home):
    notice = mcp_stdio.agent_client.OLDER_LAUNCH
    call = _request(3, "tools/call", {"name": "send_message", "arguments": {}})
    answers, code, stderr, loaded = _older_front(
        lado_home,
        INITIALIZE,
        INITIALIZED,
        _request(2, "tools/list"),
        call,
        _request(4, "ping"),
        _request(5, "prompts/list"),
        _request(6, "resources/list"),
        _request(7, "resources/templates/list"),
        _request("x", "server/discover"),
        lines=(b"no json\n",),
    )
    assert code == 0, stderr
    greeted, tools, called, pinged, prompts, resources, templates, other = answers
    assert greeted["id"] == 1
    assert greeted["result"]["protocolVersion"] == VERSION
    assert greeted["result"]["capabilities"] == {"tools": {}}
    assert greeted["result"]["serverInfo"]["name"] == "lado"
    assert greeted["result"]["instructions"] == notice
    assert tools == {"jsonrpc": "2.0", "id": 2, "result": {"tools": []}}
    assert called == {
        "jsonrpc": "2.0",
        "id": 3,
        "result": {"content": [{"type": "text", "text": notice}], "isError": True},
    }
    assert pinged == {"jsonrpc": "2.0", "id": 4, "result": {}}
    assert prompts["result"] == {"prompts": []} and resources["result"] == {"resources": []}
    assert templates["result"] == {"resourceTemplates": []}
    assert other == {"jsonrpc": "2.0", "id": "x", "error": {"code": -32601, "message": notice}}
    assert not {"mcp", "mcp_types", "pydantic", "lado.mcp_server", "lado.runtime"} & loaded
    log = (lado_home / "hooks.log").read_text().splitlines()
    assert log == [f"mcp s/w1: {notice}"]
