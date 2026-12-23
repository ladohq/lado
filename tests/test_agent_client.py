"""The client of the Agent API (lado.agent_client) in `server` mode: its switch, its
requests over the socket and their headers, the budgets of each event's class, the refusals
and the server's own failures, the front of `lado mcp`'s calls and the client's error
reports. A small fake server on a socket in a short folder of /tmp answers a scripted list of
statuses and records each request; the clock and the sleep between attempts are fakes, so a
budget of 10 s runs at once against a socket that is not there."""

import dataclasses
import http.server
import json
import os
import shutil
import socketserver
import stat
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import agent_helpers
import pytest

from lado import (
    agent_api,
    agent_client,
    agent_queue,
    mcp_stdio,
    runtime,
    server_start,
    state,
    telemetry,
)
from lado.agent_client import HookCall, McpCall
from lado.providers import base
from lado.server import agent_socket
from lado.server import run as server_run

TOKEN = "1.k.secret-token-text.mac"


class _Fake(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True


class Server:
    """A fake Agent API on `path`: each request gets the next of `answers`, (status, body),
    the last one again when they run out; `requests` records (method, route, headers, body)."""

    def __init__(self, path: Path):
        self.path = path
        self.answers: list[tuple[int, dict]] = [(200, {"answer": None})]
        self.requests: list[tuple[str, str, dict, dict | None]] = []
        self.delay = 0.0
        server = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def _serve(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else None
                server.requests.append((self.command, self.path, dict(self.headers), body))
                status, said = (
                    server.answers.pop(0) if len(server.answers) > 1 else server.answers[0]
                )
                time.sleep(server.delay)
                if status is None:  # read whole, then gone without an answer
                    self.close_connection = True
                    return
                data = json.dumps(said).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Connection", "close")
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = _serve

            def log_message(self, *args):
                pass

        self._listener = _Fake(str(path), Handler)
        threading.Thread(target=self._listener.serve_forever, daemon=True).start()

    def close(self):
        self._listener.shutdown()
        self._listener.server_close()

    def routes(self):
        return [(method, route) for method, route, _, _ in self.requests]


@pytest.fixture
def short():
    folder = Path(tempfile.mkdtemp(dir="/tmp", prefix="lc-"))
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
def server_mode(short, lado_home, monkeypatch):
    """`server` mode with the address of a socket in `short`; the in-process server half
    and lado.db may not be used. The socket's path."""
    lado_home.mkdir(parents=True, exist_ok=True)
    path = short / "api.sock"
    monkeypatch.setenv(agent_client.MODE_VARIABLE, agent_client.SERVER)
    monkeypatch.setenv(agent_client.ADDRESS_VARIABLE, str(path))
    monkeypatch.setenv(agent_client.TOKEN_VARIABLE, TOKEN)

    def refuse(*args, **kwargs):
        raise AssertionError("the server half ran in the client's process")

    for name in (
        "hook_event",
        "hook_done",
        "mcp_refusal",
        "mcp_tool_set",
        "mcp_ready",
        "mcp_call",
        "mcp_folders",
    ):
        monkeypatch.setattr(agent_api, name, refuse)
    monkeypatch.setattr(state, "_open", refuse)
    monkeypatch.setattr(agent_client, "_tool_sets", {})
    monkeypatch.setattr(agent_client, "_folders", {})
    monkeypatch.setattr(agent_client, "_server_asked", False)
    monkeypatch.setattr(agent_client, "_started", None)
    monkeypatch.setattr(agent_client, "_runs", lambda pid: False)  # Starts' pids run nowhere
    monkeypatch.setattr(server_start, "start", Starts())
    return path


class Starts:
    """lado.server_start.start as a recorder: who asked, and what it gives (`started`:
    a process's pid, None for nothing started)."""

    def __init__(self):
        self.who: list[str] = []
        self.started: int | None = None

    def __call__(self, who, **kwargs):
        self.who.append(who)
        return None if self.started is None else server_start.Started(self.started, 0)


@pytest.fixture
def fake(server_mode):
    server = Server(server_mode)
    yield server
    server.close()


class Clock:
    """time.monotonic and time.sleep for agent_client: sleeping moves the clock."""

    def __init__(self):
        self.now = 1000.0
        self.slept: list[float] = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.slept.append(seconds)
        self.now += seconds


@pytest.fixture
def clock(monkeypatch):
    fake = Clock()
    monkeypatch.setattr(
        agent_client,
        "time",
        SimpleNamespace(monotonic=fake.monotonic, sleep=fake.sleep, time=time.time),
    )
    return fake


def _call(began=None, kind=agent_client.NEEDS_ANSWER, limit=None, native="Stop"):
    began = time.monotonic() if began is None else began
    return HookCall(native, "s", "w1", "i1", "{}", began, 0.0, None, "ab" * 16, kind, limit)


def _log(home):
    path = home / "hooks.log"
    return path.read_text().splitlines() if path.exists() else []


# An agent of an older launch: one that an older LADO ran in its own process has no server's
# address and no queue folder, and may still have the old variable.


@pytest.fixture
def older_launch(lado_home, monkeypatch):
    """The environment of such an agent's hooks: its token, no address, no queue folder; a
    server it asked for would be recorded."""
    lado_home.mkdir(parents=True, exist_ok=True)
    monkeypatch.delenv(agent_client.ADDRESS_VARIABLE, raising=False)
    monkeypatch.delenv(agent_queue.VARIABLE, raising=False)
    monkeypatch.setenv(agent_client.TOKEN_VARIABLE, TOKEN)
    monkeypatch.setattr(server_start, "start", Starts())


@pytest.mark.xfail(strict=True, reason="red until the client has one way")
@pytest.mark.parametrize("variable", [None, agent_helpers.OLD_MODE], ids=["unset", "old"])
def test_an_older_launch_s_hook_writes_the_notice_once_and_queues_nothing(
    older_launch, lado_home, clock, tmp_path, monkeypatch, variable
):
    if variable is not None:
        monkeypatch.setenv(agent_helpers.OLD_MODE_VARIABLE, variable)
    folder = tmp_path / "queue"  # even with one, nothing goes there
    folder.mkdir()
    monkeypatch.setenv(agent_queue.VARIABLE, str(folder))
    call = _call(clock.now)
    answer = agent_client.hook_event(TOKEN, call)
    agent_client.hook_done(TOKEN, call, answer, None)
    agent_client.hook_done(TOKEN, call, None, ValueError("the client's own"))
    assert answer is None
    assert _log(lado_home) == [f"Stop s/w1: {agent_client.OLDER_LAUNCH}"]
    assert clock.slept == [] and list(folder.iterdir()) == []
    assert server_start.start.who == []


@pytest.mark.xfail(strict=True, reason="red until the client has one way")
def test_an_older_launch_s_error_report_sends_and_writes_nothing(older_launch, lado_home, clock):
    agent_client.report_error("hook:Stop", ValueError("x"), session="s", agent="w1")
    assert _log(lado_home) == [] and clock.slept == []
    assert not (lado_home / "errors.jsonl").exists()


# The switch.


def test_the_mode_is_inprocess_unless_the_launch_says_server(monkeypatch):
    """Every launch writes its mode: only an agent launched by a LADO whose default was
    `inprocess` lacks the variable, and it was launched so."""
    monkeypatch.delenv(agent_client.MODE_VARIABLE, raising=False)
    assert agent_client.mode() == agent_client.INPROCESS
    for value in ("inprocess", "server", "remote"):
        monkeypatch.setenv(agent_client.MODE_VARIABLE, value)
        assert agent_client.mode() == value


def test_an_unknown_mode_is_an_unreachable_server_never_this_process(
    server_mode, lado_home, clock, monkeypatch
):
    monkeypatch.setenv(agent_client.MODE_VARIABLE, "remote")
    assert agent_client.hook_event(TOKEN, _call(clock.now)) is None
    assert clock.slept == []  # another attempt would find the same
    [line] = _log(lado_home)
    assert "LADO_AGENT_API is remote: use inprocess or server" in line


def test_no_address_is_an_unreachable_server_named_in_the_log(
    server_mode, lado_home, clock, monkeypatch
):
    monkeypatch.delenv(agent_client.ADDRESS_VARIABLE)
    assert agent_client.hook_event(TOKEN, _call(clock.now)) is None
    [line] = _log(lado_home)
    assert line == (
        "Stop s/w1: agent-api /hook/event: unreachable: LADO_AGENT_API_ADDRESS is not set;"
        " not queued: no queue folder"
    )


# The request and its headers.


def test_a_hook_s_request_carries_the_protocol_s_headers(fake):
    fake.answers = [
        (200, {"answer": {"output": "go on", "provider": "claude", "where": "turn_end"}})
    ]
    call = _call(time.monotonic() - 1.5, limit=60)
    answer = agent_client.hook_event(TOKEN, call)
    assert answer == agent_client.Answer("go on", "claude", "turn_end")
    [(method, route, headers, body)] = fake.requests
    assert (method, route) == ("POST", "/hook/event")
    assert body == {"native": "Stop", "payload": "{}", "snapshot": None}
    assert headers["Authorization"] == f"Bearer {TOKEN}"
    assert headers["Lado-Api-Version"] == "1"
    assert headers["Content-Type"] == "application/json"
    assert headers["Lado-Event-Id"] == "ab" * 16
    assert 1.5 <= float(headers["Lado-Age"]) < 3
    # What is left of the budget: 25 s from the start, within 60 s less the reserves.
    assert 23 < float(headers["Lado-Wait"]) <= 23.5
    assert all(len(v.split(".")[1]) == 3 for v in (headers["Lado-Age"], headers["Lado-Wait"]))


def _named(headers) -> tuple[str, str, str]:
    return tuple(headers[name] for name in ("Lado-Session", "Lado-Agent", "Lado-Instance"))


def test_every_request_names_its_agent_percent_encoded(fake):
    fake.answers = [(200, {"answer": None}), (200, {"tool_set": "worker"}), (200, {}), (200, {})]
    call = dataclasses.replace(_call(), session="проект 1", agent="w/1")
    agent_client.hook_event(TOKEN, call)
    front = McpCall("проект 1", "w/1", "")
    agent_client.mcp_refusal(TOKEN, front)
    agent_client.mcp_ready(TOKEN, front)
    agent_client.report_error("mcp:cache", ValueError("x"), None, "проект 1", "w/1", "i1")
    session = "%D0%BF%D1%80%D0%BE%D0%B5%D0%BA%D1%82%201"
    assert [_named(headers) for _, _, headers, _ in fake.requests] == [
        (session, "w%2F1", "i1"),
        (session, "w%2F1", ""),
        (session, "w%2F1", ""),
        (session, "w%2F1", "i1"),
    ]


def test_the_session_start_s_request_waits_25_s_within_a_long_limit(fake):
    """Its server half holds the answer up to 20 s for LADO's MCP tools."""
    agent_client.hook_event(TOKEN, _call(native="SessionStart", limit=600))
    [(_, _, headers, _)] = fake.requests
    assert 24.5 < float(headers["Lado-Wait"]) <= 25


def test_without_a_limit_a_call_that_needs_an_answer_waits_10_s(fake):
    agent_client.hook_event(TOKEN, _call(limit=None))
    [(_, _, headers, _)] = fake.requests
    assert 9.5 < float(headers["Lado-Wait"]) <= 10


def test_the_event_and_its_confirmation_carry_one_id(fake):
    fake.answers = [
        (503, {"error": "server stopping"}),
        (200, {"answer": {"output": "x", "provider": "claude", "where": "turn_end"}}),
        (200, {}),
    ]
    call = _call(limit=60)
    answer = agent_client.hook_event(TOKEN, call)
    agent_client.hook_done(TOKEN, call, answer, None)
    assert fake.routes() == [("POST", "/hook/event")] * 2 + [("POST", "/hook/done")]
    assert {headers["Lado-Event-Id"] for _, _, headers, _ in fake.requests} == {"ab" * 16}
    assert fake.requests[2][3] == {
        "native": "Stop",
        "answer": {"provider": "claude", "where": "turn_end"},
        "failure": None,
    }


# Needs an answer: tried again while unreachable, within its budget.


def test_503_is_tried_again_and_the_next_answer_printed(fake, lado_home):
    fake.answers = [
        (503, {"error": "server stopping"}),
        (503, {"error": "server stopping"}),
        (200, {"answer": {"output": "hi", "provider": "claude", "where": "turn_end"}}),
    ]
    answer = agent_client.hook_event(TOKEN, _call(limit=60))
    assert answer.output == "hi"
    assert len(fake.requests) == 3
    assert _log(lado_home) == []


def test_an_unreachable_server_is_tried_until_10_s_and_never_after(
    server_mode, lado_home, clock, monkeypatch
):
    """No socket at the address: attempts back off 0.1 s doubling to 1 s, and none starts
    10 s after the hook's start; no sleep goes past it."""
    began = clock.now
    starts = []
    real = agent_client._request

    def counted(*args, **kwargs):
        starts.append(clock.now - began)
        return real(*args, **kwargs)

    monkeypatch.setattr(agent_client, "_request", counted)
    assert agent_client.hook_event(TOKEN, _call(began, limit=600)) is None
    assert clock.slept[:5] == [0.1, 0.2, 0.4, 0.8, 1.0]
    assert all(d <= 1.0 for d in clock.slept)
    assert starts[-1] <= agent_client.RETRY_FOR
    assert clock.now - began <= agent_client.RETRY_FOR
    assert clock.now - began + 1.0 > agent_client.RETRY_FOR  # another delay would pass it
    [line] = _log(lado_home)
    assert line == (
        "Stop s/w1: agent-api /hook/event: unreachable: no socket at the address;"
        " not queued: no queue folder"
    )


def test_a_short_limit_ends_the_attempts_before_10_s(server_mode, lado_home, clock):
    """Codex's read-only Interrupt (3 s): its deadline less the reserves is 1.5 s."""
    began = clock.now
    agent_client.hook_event(TOKEN, _call(began, limit=3))
    assert clock.now - began <= 1.5


def test_a_request_without_an_answer_in_time_spends_the_budget(fake, lado_home, monkeypatch):
    """The request went out: the server may be handling it, so it is not sent again."""
    monkeypatch.setattr(agent_client, "ANSWER_WITHIN", 0.3)
    fake.delay = 1.0
    began = time.monotonic()
    assert agent_client.hook_event(TOKEN, _call(began, limit=60)) is None
    assert len(fake.requests) == 1
    assert time.monotonic() - began < 0.9
    assert _log(lado_home) == [
        "Stop s/w1: agent-api /hook/event: no answer within the hook's budget;"
        " not queued: no queue folder"
    ]


# A notification: one attempt.


@pytest.mark.parametrize("status", [503, 500])
def test_a_notification_makes_one_attempt(fake, lado_home, status):
    fake.answers = [(status, {"error": "x"}), (200, {"answer": None})]
    assert agent_client.hook_event(TOKEN, _call(kind=agent_client.NOTIFICATION)) is None
    assert len(fake.requests) == 1
    [line] = _log(lado_home)
    assert ("not queued" in line) == (status == 503)


def test_an_unreachable_notification_makes_one_attempt(server_mode, lado_home, clock):
    agent_client.hook_event(TOKEN, _call(clock.now, kind=agent_client.NOTIFICATION))
    assert clock.slept == []
    assert _log(lado_home)[0].endswith("not queued: no queue folder")


def test_a_notification_waits_2_s_at_most(fake):
    agent_client.hook_event(TOKEN, _call(kind=agent_client.NOTIFICATION, limit=600))
    [(_, _, headers, _)] = fake.requests
    assert 1.9 < float(headers["Lado-Wait"]) <= 2


def test_claude_code_s_exit_ends_within_2_5_s_of_the_hook_s_start(fake):
    """SessionEnd's limit 4 s less the reserves: 1 s gone, the attempt waits 1.5 s at most."""
    call = _call(time.monotonic() - 1, kind=agent_client.NOTIFICATION, limit=4, native="SessionEnd")
    agent_client.hook_event(TOKEN, call)
    [(_, _, headers, _)] = fake.requests
    assert 1.4 < float(headers["Lado-Wait"]) <= 1.5


def test_no_time_left_is_no_attempt(fake, lado_home):
    call = _call(time.monotonic() - 2.5, kind=agent_client.NOTIFICATION, limit=4)
    assert agent_client.hook_event(TOKEN, call) is None
    assert fake.requests == []
    assert _log(lado_home) == [
        "Stop s/w1: agent-api /hook/event: unreachable: no time left in the hook;"
        " not queued: no queue folder"
    ]


# Refusals and the server's own failures: logged once, never tried again or queued.


@pytest.mark.parametrize("status", [400, 401, 404, 409, 413])
@pytest.mark.parametrize("kind", [agent_client.NEEDS_ANSWER, agent_client.NOTIFICATION])
def test_a_refusal_is_logged_once_never_tried_again_or_queued(fake, lado_home, status, kind):
    said = {"error": "why", **({"versions": [2, 1]} if status == 409 else {})}
    fake.answers = [(status, said), (200, {"answer": None})]
    assert agent_client.hook_event(TOKEN, _call(kind=kind, limit=60)) is None
    assert len(fake.requests) == 1
    [line] = _log(lado_home)
    assert line.startswith(f"Stop s/w1: agent-api /hook/event: refused {status} why")
    assert "not queued" not in line and TOKEN not in line and "secret-token-text" not in line
    if status == 409:
        assert line.endswith("why: the client's 1, the server's [2, 1]")


@pytest.mark.parametrize("status", [500, 502])
@pytest.mark.parametrize("kind", [agent_client.NEEDS_ANSWER, agent_client.NOTIFICATION])
def test_a_5xx_but_503_is_the_server_s_failure_never_tried_again(fake, lado_home, status, kind):
    fake.answers = [(status, {"error": "internal error"}), (200, {"answer": None})]
    assert agent_client.hook_event(TOKEN, _call(kind=kind, limit=60)) is None
    assert len(fake.requests) == 1
    assert _log(lado_home) == [f"Stop s/w1: agent-api /hook/event: {status} internal error"]


# The confirmation and the client's own errors.


def test_a_failure_before_any_answer_is_reported_as_the_client_s_error(fake, lado_home):
    fake.answers = [(200, {})]
    try:
        raise OSError("stdin is gone")
    except OSError as error:
        agent_client.hook_done(TOKEN, _call(), None, error)
    [(method, route, headers, body)] = fake.requests
    assert (method, route) == ("POST", "/errors")
    assert "Lado-Age" not in headers and "Lado-Event-Id" not in headers
    assert set(body) == {
        "where",
        "lado",
        "type",
        "message",
        "traceback",
        "chain",
        "stack",
        "fingerprint",
        "provider",
    }
    assert body["where"] == "hook:Stop"
    assert (body["type"], body["message"]) == ("OSError", "stdin is gone")
    assert "stdin is gone" in body["traceback"]
    assert body["lado"] and body["provider"] is None


def test_a_failure_after_the_answer_goes_with_its_confirmation(fake):
    fake.answers = [(200, {})]
    answer = agent_client.Answer("x", "claude", "turn_end")
    agent_client.hook_done(TOKEN, _call(), answer, BrokenPipeError("stdout closed"))
    [(_, route, _, body)] = fake.requests
    assert route == "/hook/done"
    assert body["failure"] == "BrokenPipeError: stdout closed"


def test_an_error_report_sends_the_innermost_frames_the_server_takes(fake, monkeypatch):
    fake.answers = [(200, {})]
    scrub = agent_client.error_lines.scrub
    frames = [f"lado/x.py:f:{n}" for n in range(250)]
    monkeypatch.setattr(
        agent_client.error_lines, "scrub", lambda *a: {**scrub(*a), "stack": frames}
    )
    agent_client.report_error("mcp:cache", ValueError("x"))
    [(_, _, _, body)] = fake.requests
    assert body["stack"] == frames[-agent_client.STACK_MAX :]


def test_an_error_report_the_server_does_not_take_is_logged(server_mode, lado_home):
    agent_client.report_error("mcp:cache", ValueError("x"), session="s", agent="w1")
    assert _log(lado_home) == [
        "mcp:cache s/w1: agent-api /errors: unreachable: no socket at the address;"
        " not queued: no queue folder"
    ]


def test_in_process_an_error_report_is_a_journal_line(lado_home, monkeypatch):
    monkeypatch.delenv(agent_client.MODE_VARIABLE, raising=False)
    recorded = []
    monkeypatch.setattr(
        telemetry, "record", lambda *args, **kwargs: recorded.append((args, kwargs))
    )
    error = ValueError("x")
    agent_client.report_error("mcp:cache", error, None, "s", "w1")
    assert recorded == [(("mcp:cache", error), {"provider": None, "session": "s", "agent": "w1"})]


# The front of `lado mcp`.


def test_the_front_s_start_makes_one_request_for_its_refusal_and_tool_set(fake):
    fake.answers = [(200, {"tool_set": "worker"}), (200, {})]
    call = McpCall("s", "w1", "i1")
    assert agent_client.mcp_refusal(TOKEN, call) is None
    assert agent_client.mcp_tool_set(TOKEN, call) == "worker"
    agent_client.mcp_ready(TOKEN, call)
    assert fake.routes() == [("GET", "/mcp/tools"), ("POST", "/mcp/ready")]
    assert fake.requests[1][3] == {}
    assert "Lado-Age" not in fake.requests[0][2]


def test_the_front_asks_the_server_for_the_sdk_s_answer(fake):
    request = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
    listed = {"jsonrpc": "2.0", "id": 2, "result": {"tools": []}}
    fake.answers = [(200, {"messages": [listed]})]
    initialize = {"protocolVersion": "2025-06-18"}
    said = agent_client.mcp_answer(TOKEN, McpCall("s", "w1", "i1"), request, initialize)
    assert said == [listed]
    assert fake.routes() == [("POST", "/mcp/answer")]
    assert fake.requests[0][3] == {"request": request, "initialize": initialize}


@pytest.mark.parametrize("answer", [{}, {"messages": {}}, {"messages": [1]}])
def test_an_answer_without_its_messages_is_the_server_s_failure(fake, answer):
    fake.answers = [(200, answer)]
    with pytest.raises(agent_client.Failed, match="200 no messages"):
        agent_client.mcp_answer(TOKEN, McpCall("s", "w1", "i1"), {"id": 1}, None)


def test_a_refused_answer_is_refused(fake):
    fake.answers = [(401, {"error": "another launch"})]
    with pytest.raises(agent_client.Refused, match="another launch"):
        agent_client.mcp_answer(TOKEN, McpCall("s", "w1", "i1"), {"id": 1}, None)


def test_a_refused_token_is_the_front_s_refusal(fake):
    fake.answers = [(401, {"error": "another launch"})]
    call = McpCall("s", "w1", "i1")
    assert agent_client.mcp_refusal(TOKEN, call) == "another launch"
    with pytest.raises(agent_client.Refused, match="another launch"):
        agent_client.mcp_tool_set(TOKEN, call)


def test_the_front_s_attempt_waits_only_what_is_left_of_its_10_s(fake, clock):
    """Tried again after a 503: the second attempt's `Lado-Wait` is the 10 s less the delay."""
    fake.answers = [(503, {"error": "server stopping"}), (200, {})]
    agent_client.mcp_ready(TOKEN, McpCall("s", "w1", "i1"))
    waits = [float(headers["Lado-Wait"]) for _, _, headers, _ in fake.requests]
    assert waits == [agent_client.MCP_RETRY_FOR, agent_client.MCP_RETRY_FOR - 0.1]


def test_the_front_s_call_the_server_failed_ends_with_its_error(fake):
    fake.answers = [(500, {"error": "internal error"})]
    with pytest.raises(agent_client.Failed, match="500 internal error"):
        agent_client.mcp_ready(TOKEN, McpCall("s", "w1", "i1"))
    assert len(fake.requests) == 1


def test_lado_mcp_exits_when_the_server_stays_unreachable(
    server_mode, lado_home, clock, monkeypatch, capsys
):
    monkeypatch.setenv("LADO_SESSION", "s")
    monkeypatch.setenv("LADO_AGENT", "w1")
    with pytest.raises(SystemExit) as exited:
        mcp_stdio.main()
    assert str(exited.value) == "lado mcp: LADO server is unreachable"
    assert sum(clock.slept) <= agent_client.MCP_RETRY_FOR
    assert sum(clock.slept) + 1 > agent_client.MCP_RETRY_FOR
    assert _log(lado_home)[0].startswith("mcp s/w1: agent-api /mcp/tools: unreachable")


# A tool call of the front in `server` mode (agent_client.mcp_call): one request of its own
# id, tried again while unreachable, and when the server never answers, the text that says
# whether it may have been made.


def _tool(tool, **arguments):
    params = {"name": tool, "arguments": arguments}
    return {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": params}


ANSWERED = {"jsonrpc": "2.0", "id": 9, "result": {"content": [], "isError": False}}
W1 = McpCall("s", "w1", "i1")


def _ids(fake) -> list[str]:
    return [headers["Lado-Call-Id"] for _, _, headers, _ in fake.requests]


def test_a_call_is_one_request_whose_id_stays_the_same_in_each_attempt(fake, clock):
    fake.answers = [(503, {"error": "server stopping"}), (200, {"message": ANSWERED})]
    said = agent_client.mcp_call(TOKEN, W1, _tool("list_agents"), {"protocolVersion": "x"})
    assert said == ANSWERED
    assert fake.routes() == [("POST", "/mcp/call")] * 2
    first, again = _ids(fake)
    assert first == again and len(first) == 32 and int(first, 16) >= 0
    body = fake.requests[0][3]
    assert body == {
        "request": _tool("list_agents"),
        "initialize": {"protocolVersion": "x"},
        "file": None,
    }
    assert float(fake.requests[0][2]["Lado-Wait"]) == agent_client.TOOL_ANSWER_WITHIN == 50
    agent_client.mcp_call(TOKEN, W1, _tool("list_agents"), None)
    assert _ids(fake)[2] != first  # a call of its own


def test_a_call_of_a_tool_that_needs_the_environment_carries_the_front_s(fake, clock, monkeypatch):
    monkeypatch.setenv("ONLY_IN_THE_FRONT", "1")
    fake.answers = [(None, None), (200, {"message": ANSWERED})]
    assert agent_client.mcp_call(TOKEN, W1, _tool("list_models"), None) == ANSWERED
    bodies = [body for _, _, _, body in fake.requests]
    assert [body["environ"] for body in bodies] == [dict(os.environ)] * 2
    assert bodies[0]["request"] == _tool("list_models")
    assert agent_client.ENVIRONMENT_TOOLS == (
        "list_models",
        "finish_worker",
        "spawn_worker",
        "flow_start",
        "flow_advance",
        "start_session",
    )
    assert set(agent_client.ENVIRONMENT_TOOLS) <= set(agent_client.SERVER_TOOLS)
    assert "list_models" not in agent_client.WHERE_SEEN  # a cut one can be repeated


def test_a_finish_goes_to_the_server_with_the_front_s_environment(fake, clock):
    fake.answers = [(200, {"message": ANSWERED})]
    finish = _tool("finish_worker", name="w1", discard=True)
    assert agent_client.mcp_call(TOKEN, W1, finish, None) == ANSWERED
    [(_, route, _, body)] = fake.requests
    assert route == "/mcp/call"
    assert body["request"] == finish and body["environ"] == dict(os.environ)


def test_a_spawn_goes_to_the_server_with_the_front_s_environment(fake, clock):
    fake.answers = [(200, {"message": ANSWERED})]
    spawn = _tool("spawn_worker", task="t", name="w2")
    assert agent_client.mcp_call(TOKEN, W1, spawn, None) == ANSWERED
    [(_, route, _, body)] = fake.requests
    assert route == "/mcp/call"
    assert body["request"] == spawn and body["environ"] == dict(os.environ)
    assert agent_client.WHERE_SEEN["spawn_worker"] == "list_agents"


def test_a_run_s_start_goes_to_the_server_with_the_front_s_environment_its_cancel_without(
    fake, clock
):
    fake.answers = [(200, {"message": ANSWERED})] * 2
    start = _tool("flow_start", flow="f", task="t")
    cancel = _tool("flow_cancel", run="f/t", reason="r")
    assert agent_client.mcp_call(TOKEN, W1, start, None) == ANSWERED
    assert agent_client.mcp_call(TOKEN, W1, cancel, None) == ANSWERED
    [(_, route, _, started), (_, again, _, cancelled)] = fake.requests
    assert route == again == "/mcp/call"
    assert started["request"] == start and started["environ"] == dict(os.environ)
    assert cancelled["request"] == cancel and cancelled.get("environ") is None
    assert (
        agent_client.WHERE_SEEN["flow_start"]
        == agent_client.WHERE_SEEN["flow_cancel"]
        == ("flow_status")
    )


def test_a_call_that_never_reached_the_server_is_not_made(server_mode, lado_home, clock):
    with pytest.raises(agent_client.CallFailed) as failed:
        agent_client.mcp_call(TOKEN, W1, _tool("send_message", to="x", summary="y"), None)
    assert str(failed.value) == (
        "LADO server is unreachable; the call was not made; it can be repeated"
    )
    assert agent_client.MCP_RETRY_FOR - 1 < sum(clock.slept) <= agent_client.MCP_RETRY_FOR
    assert _log(lado_home)[-1].startswith("mcp s/w1: agent-api /mcp/call: unreachable")


@pytest.mark.parametrize(
    "delivered",
    [(None, None), (503, {"error": "call in progress"})],
    ids=["connection-ended", "in-progress"],
)
def test_a_call_delivered_before_the_server_went_away_may_have_been_made(fake, clock, delivered):
    fake.answers = [delivered, (503, {"error": "server stopping"})]
    with pytest.raises(agent_client.CallFailed) as failed:
        agent_client.mcp_call(TOKEN, W1, _tool("write_artifact", name="a", content="x"), None)
    assert str(failed.value) == (
        "LADO server went away during write_artifact; check list_artifacts before calling it again"
    )
    assert len(set(_ids(fake))) == 1


def test_a_call_that_changes_nothing_cut_so_can_be_repeated(fake, clock):
    fake.answers = [(None, None), (503, {"error": "server stopping"})]
    with pytest.raises(agent_client.CallFailed) as failed:
        agent_client.mcp_call(TOKEN, W1, _tool("list_agents"), None)
    assert str(failed.value) == "LADO server went away during list_agents; it can be repeated"


def test_a_call_delivered_then_answered_on_a_repeat_is_made_once(fake, clock):
    fake.answers = [(None, None), (200, {"message": ANSWERED})]
    assert agent_client.mcp_call(TOKEN, W1, _tool("flow_advance", run="r"), None) == ANSWERED
    assert len(fake.requests) == 2 and len(set(_ids(fake))) == 1


def test_no_answer_within_the_wait_says_where_to_check(fake, monkeypatch):
    monkeypatch.setattr(agent_client, "TOOL_ANSWER_WITHIN", 0.2)
    fake.delay = 0.6
    with pytest.raises(agent_client.CallFailed) as failed:
        agent_client.mcp_call(TOKEN, W1, _tool("flow_advance", run="r", outcome="ok"), None)
    assert str(failed.value) == agent_client.cut(agent_client.NO_ANSWER, "flow_advance")
    assert len(fake.requests) == 1  # not tried again: it may be under way


def test_the_texts_of_a_call_that_may_have_been_made():
    assert agent_client.cut(agent_client.NO_ANSWER, "flow_advance") == (
        "LADO server did not answer flow_advance within 50 s; check flow_status before"
        " calling it again"
    )
    assert agent_client.cut(agent_client.RESTARTED, "ask_human") == (
        "LADO server restarted during ask_human; check with the human whether the question"
        ' arrived (send_message to="human") before calling it again'
    )
    assert agent_client.cut(agent_client.RESTARTED, "recommend").endswith(
        "check with the human whether the recommendation shows on the question before"
        " calling it again"
    )
    assert agent_client.cut(agent_client.RESTARTED, "finish_worker") == (
        "LADO server restarted during finish_worker; check list_agents before calling it again"
    )
    # The agent lists no sessions: the human does.
    assert agent_client.cut(agent_client.RESTARTED, "start_session") == (
        "LADO server restarted during start_session; check with the human whether the new "
        "session runs (lado ls) before calling it again"
    )
    assert set(agent_client.WHERE_SEEN) < set(agent_client.SERVER_TOOLS)
    assert len(agent_client.SERVER_TOOLS) == 16


def test_the_text_of_a_server_s_failure_says_where_to_check_for_a_call_that_changes_state():
    failed = agent_client.Failed(500, "internal error")
    assert agent_client.server_failed("finish_worker", failed) == (
        "LADO server failed: 500 internal error; check list_agents before calling it again"
    )
    assert agent_client.server_failed("list_agents", failed) == (
        "LADO server failed: 500 internal error"
    )
    refused = agent_client.Failed(409, "unsupported version")  # nothing of the call ran
    assert agent_client.server_failed("finish_worker", refused) == (
        "LADO server failed: 409 unsupported version"
    )
    assert agent_client.cut(agent_client.FAILED, "finish_worker") == (
        "LADO server failed during finish_worker; check list_agents before calling it again"
    )


def test_a_refused_call_is_refused_and_a_failed_one_fails(fake):
    fake.answers = [(401, {"error": "another launch"})]
    with pytest.raises(agent_client.Refused, match="another launch"):
        agent_client.mcp_call(TOKEN, W1, _tool("list_agents"), None)
    fake.answers = [(500, {"error": "internal error"})]
    with pytest.raises(agent_client.Failed, match="500 internal error"):
        agent_client.mcp_call(TOKEN, W1, _tool("list_agents"), None)
    assert len(fake.requests) == 2


def test_a_call_with_no_server_to_try_is_not_made_at_once(server_mode, monkeypatch, clock):
    monkeypatch.delenv(agent_client.ADDRESS_VARIABLE)
    with pytest.raises(agent_client.CallFailed, match="the call was not made"):
        agent_client.mcp_call(TOKEN, W1, _tool("list_agents"), None)
    assert clock.slept == []


# A long call (LONG_TOOLS): the server's 202 names the operation, the call's own id, which
# the front polls until the result or the tool's deadline.

RUNNING = (202, {"operation": "x"})  # the fake's id is not checked by the front


def test_the_long_tools_and_their_deadlines():
    assert agent_client.LONG_TOOLS == {
        "finish_worker": 120.0,
        "spawn_worker": 120.0,
        "flow_start": 120.0,
        "flow_cancel": 120.0,
        "start_session": 120.0,
    }
    assert set(agent_client.LONG_TOOLS) <= set(agent_client.WHERE_SEEN)
    assert agent_client.LONG_ANSWER_WITHIN == 2.0
    assert agent_client.OPERATION_POLL == 10.0
    assert agent_client.KEEP_OPERATION == 600.0


def test_a_long_call_s_operation_is_polled_under_the_call_s_id_until_its_result(fake):
    fake.answers = [RUNNING, RUNNING, (200, {"message": ANSWERED})]
    finish = _tool("finish_worker", name="w1")
    assert agent_client.mcp_call(TOKEN, W1, finish, None) == ANSWERED
    assert fake.routes() == [("POST", "/mcp/call")] + [("POST", "/mcp/operation")] * 2
    assert len(set(_ids(fake))) == 1
    polls = fake.requests[1:]
    assert [body for _, _, _, body in polls] == [None, None]
    assert [float(h["Lado-Wait"]) for _, _, h, _ in polls] == [agent_client.OPERATION_POLL] * 2


def test_a_poll_waits_no_longer_than_the_deadline_left(fake, monkeypatch):
    monkeypatch.setitem(agent_client.LONG_TOOLS, "finish_worker", 3.0)
    fake.answers = [RUNNING, (200, {"message": ANSWERED})]
    assert agent_client.mcp_call(TOKEN, W1, _tool("finish_worker", name="w1"), None) == ANSWERED
    assert 2.5 < float(fake.requests[1][2]["Lado-Wait"]) <= 3.0


def test_a_long_call_past_its_deadline_says_it_still_runs(fake, lado_home, monkeypatch):
    monkeypatch.setitem(agent_client.LONG_TOOLS, "finish_worker", 0.5)
    fake.answers, fake.delay = [RUNNING], 0.05
    began = time.monotonic()
    with pytest.raises(agent_client.CallFailed) as failed:
        agent_client.mcp_call(TOKEN, W1, _tool("finish_worker", name="w1"), None)
    assert 0.5 - agent_client.NO_TIME <= time.monotonic() - began < 1.5
    assert str(failed.value) == (
        "LADO server is still running finish_worker after 0.5 s; check list_agents before"
        " calling it again"
    )
    assert _log(lado_home)[-1] == ("mcp s/w1: agent-api /mcp/operation: still running after 0.5 s")


@pytest.mark.parametrize(
    ("answer", "text", "line"),
    [
        (
            (409, {"error": "restarted"}),
            "LADO server restarted during finish_worker; check list_agents before calling it again",
            "mcp s/w1: agent-api /mcp/operation: refused 409 restarted",
        ),
        (
            (404, {"error": "unknown operation"}),
            "LADO server no longer knows finish_worker's operation; check list_agents before"
            " calling it again",
            "mcp s/w1: agent-api /mcp/operation: refused 404 unknown operation",
        ),
    ],
    ids=["restarted", "unknown"],
)
def test_a_poll_the_server_cannot_answer_says_where_to_check(fake, lado_home, answer, text, line):
    fake.answers = [RUNNING, answer]
    with pytest.raises(agent_client.CallFailed) as failed:
        agent_client.mcp_call(TOKEN, W1, _tool("finish_worker", name="w1"), None)
    assert str(failed.value) == text
    assert _log(lado_home)[-1] == line
    assert len(fake.requests) == 2


def test_a_server_gone_during_the_poll_is_tried_10_s_then_went_away(fake, lado_home, clock):
    fake.answers = [RUNNING, (503, {"error": "server stopping"})]
    with pytest.raises(agent_client.CallFailed) as failed:
        agent_client.mcp_call(TOKEN, W1, _tool("finish_worker", name="w1"), None)
    assert str(failed.value) == agent_client.cut(agent_client.WENT_AWAY, "finish_worker")
    assert agent_client.MCP_RETRY_FOR - 1 < sum(clock.slept) <= agent_client.MCP_RETRY_FOR
    assert _log(lado_home)[-1].startswith("mcp s/w1: agent-api /mcp/operation: unreachable")


def test_a_server_back_within_10_s_answers_the_poll(fake, clock):
    fake.answers = [RUNNING, (None, None), (503, {"error": "server stopping"}), RUNNING]
    fake.answers.append((200, {"message": ANSWERED}))
    assert agent_client.mcp_call(TOKEN, W1, _tool("finish_worker", name="w1"), None) == ANSWERED
    assert len(set(_ids(fake))) == 1


def test_a_poll_with_no_answer_in_its_wait_polls_again(fake, monkeypatch):
    monkeypatch.setattr(agent_client, "OPERATION_POLL", 0.2)
    fake.answers = [RUNNING, (200, {"message": ANSWERED})]
    calls = []
    original = agent_client._request

    def no_answer_once(*args, **kwargs):
        calls.append(args[1])
        if args[1] == "/mcp/operation" and calls.count("/mcp/operation") == 1:
            raise agent_client.NoAnswer()
        return original(*args, **kwargs)

    monkeypatch.setattr(agent_client, "_request", no_answer_once)
    assert agent_client.mcp_call(TOKEN, W1, _tool("finish_worker", name="w1"), None) == ANSWERED
    assert calls == ["/mcp/call", "/mcp/operation", "/mcp/operation"]


def test_the_texts_of_a_long_call():
    assert agent_client.cut(agent_client.STILL_RUNNING, "finish_worker") == (
        "LADO server is still running finish_worker after 120 s; check list_agents before"
        " calling it again"
    )
    assert agent_client.cut(agent_client.UNKNOWN_OPERATION, "finish_worker") == (
        "LADO server no longer knows finish_worker's operation; check list_agents before"
        " calling it again"
    )
    assert agent_client.cut(agent_client.STILL_RUNNING, "spawn_worker") == (
        "LADO server is still running spawn_worker after 120 s; check list_agents before"
        " calling it again"
    )
    assert agent_client.cut(agent_client.RESTARTED, "spawn_worker") == (
        "LADO server restarted during spawn_worker; check list_agents before calling it again"
    )
    assert agent_client.cut(agent_client.STILL_RUNNING, "flow_start") == (
        "LADO server is still running flow_start after 120 s; check flow_status before"
        " calling it again"
    )
    assert agent_client.cut(agent_client.RESTARTED, "flow_cancel") == (
        "LADO server restarted during flow_cancel; check flow_status before calling it again"
    )


@pytest.fixture
def sent(fake):
    """The `file` of each /mcp/call body the fake server got."""
    return lambda: [body["file"] for _, route, _, body in fake.requests if route == "/mcp/call"]


@pytest.fixture
def folders(fake, tmp_path):
    """The front's start got the agent's folders: its worktree and temporary folder."""
    cwd, temp, home = tmp_path / "wt", tmp_path / "tmp", tmp_path / "home"
    for folder in (cwd, temp, home):
        folder.mkdir()
    where = {"cwd": str(cwd), "temp": str(temp), "home": str(home)}
    fake.answers = [(200, {"tool_set": "worker", "folders": where})]
    assert agent_client.mcp_refusal(TOKEN, W1) is None
    fake.answers = [(200, {"message": ANSWERED})]
    fake.requests.clear()
    return cwd, temp, home


def test_a_file_of_the_worktree_is_read_here_and_sent_as_bytes(folders, sent):
    cwd, _, _ = folders
    (cwd / "out").mkdir()
    (cwd / "out" / "report.md").write_bytes(b"# report\n")
    request = _tool("write_artifact", name="r", file="out/report.md")
    agent_client.mcp_call(TOKEN, W1, request, None)
    assert sent() == [{"path": str((cwd / "out" / "report.md").resolve()), "data": "IyByZXBvcnQK"}]


def test_a_file_outside_is_refused_here_and_none_of_it_is_sent(folders, sent):
    cwd, temp, home = folders
    secret = cwd.parent / "secret.txt"
    secret.write_text("not the agent's")
    agent_client.mcp_call(TOKEN, W1, _tool("write_artifact", name="r", file=str(secret)), None)
    [refused] = sent()
    assert refused == {
        "error": f"{secret} is outside your folders: write_artifact takes a file only from the"
        f" folder LADO started you in ({cwd}) or your temporary folder ({temp}), never from"
        f" LADO's own folder ({home}); copy a file from elsewhere, such as a skill's"
        " template, into your temporary folder first"
    }


def test_a_file_over_the_limit_is_refused_before_it_is_read(folders, sent, monkeypatch):
    cwd, _, _ = folders
    (cwd / "big.bin").write_bytes(b"x" * 11)
    monkeypatch.setattr(agent_client, "MAX_FILE", 10)

    def unread(self):
        raise AssertionError("read")

    monkeypatch.setattr(Path, "read_bytes", unread)
    agent_client.mcp_call(TOKEN, W1, _tool("write_artifact", name="b", file="big.bin"), None)
    assert sent() == [{"error": "the content is 11 bytes, the limit is 10 bytes"}]


def test_the_folders_are_asked_for_when_the_start_did_not_keep_them(fake, sent, tmp_path):
    folders = {"cwd": str(tmp_path), "temp": None, "home": str(tmp_path / "home")}
    (tmp_path / "a.md").write_text("a")
    fake.answers = [(200, {"tool_set": "worker", "folders": folders}), (200, {"message": ANSWERED})]
    agent_client.mcp_call(TOKEN, W1, _tool("write_artifact", name="a", file="a.md"), None)
    assert fake.routes() == [("GET", "/mcp/tools"), ("POST", "/mcp/call")]
    assert sent()[-1]["path"] == str((tmp_path / "a.md").resolve())


def test_no_folders_known_sends_the_call_for_the_tool_to_say_why(fake, sent, tmp_path):
    """The server knows no folders of the agent (no row, a database of another schema): the
    call still goes, with the file refused, so the tool's own error names the cause."""
    (tmp_path / "a.md").write_text("a")
    fake.answers = [(200, {"tool_set": "none", "folders": None}), (200, {"message": ANSWERED})]
    said = agent_client.mcp_call(TOKEN, W1, _tool("write_artifact", name="a", file="a.md"), None)
    assert said == ANSWERED
    assert fake.routes() == [("GET", "/mcp/tools"), ("POST", "/mcp/call")]
    [refused] = sent()
    assert list(refused) == ["error"]


def test_a_call_with_content_sends_no_file(fake, sent):
    fake.answers = [(200, {"message": ANSWERED})]
    agent_client.mcp_call(TOKEN, W1, _tool("write_artifact", name="a", content="x"), None)
    assert fake.routes() == [("POST", "/mcp/call")]
    assert sent() == [None]


# The launch gives the switch and the address.


@pytest.fixture
def worker(repo, fake_tmux):
    """A worker launched in `inprocess` mode (tests/conftest.py sets it for unit tests)."""
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    return state.get_agent("s", "w1")


def test_an_inprocess_launch_writes_its_mode_and_no_address(worker):
    env = base.agent_env(worker)
    assert env[agent_client.MODE_VARIABLE] == agent_client.INPROCESS
    assert agent_client.ADDRESS_VARIABLE not in env


def test_a_launch_without_the_variable_is_in_server_mode(repo, fake_tmux, lado_home, monkeypatch):
    monkeypatch.delenv(agent_client.MODE_VARIABLE)
    asked = []
    monkeypatch.setattr(server_run, "ensure", lambda who: asked.append(who))  # a server runs
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    w1 = state.get_agent("s", "w1")
    env = base.agent_env(w1)
    assert env[agent_client.MODE_VARIABLE] == agent_client.SERVER
    address = agent_socket.socket_path(state.home(), os.getuid())
    assert env[agent_client.ADDRESS_VARIABLE] == str(address)
    assert env[agent_queue.VARIABLE] == str(base.queue_path(w1))
    assert len(asked) == 1  # lado start brought the server up


def test_a_launch_in_server_mode_gives_the_switch_and_the_server_s_own_socket(
    worker, lado_home, monkeypatch
):
    monkeypatch.setenv(agent_client.MODE_VARIABLE, "server")
    env = base.agent_env(worker)
    assert env[agent_client.MODE_VARIABLE] == "server"
    address = agent_socket.socket_path(state.home(), os.getuid())
    assert env[agent_client.ADDRESS_VARIABLE] == str(address)
    # lado mcp's config gets them too: its front reaches the server by them.
    assert base.mcp_server(worker).env[agent_client.ADDRESS_VARIABLE] == str(address)
    monkeypatch.setenv(agent_client.MODE_VARIABLE, "inprocess")
    assert base.agent_env(worker)[agent_client.MODE_VARIABLE] == "inprocess"
    assert agent_client.ADDRESS_VARIABLE not in base.agent_env(worker)


def test_an_inprocess_launch_gives_no_queue_and_makes_no_folder(worker):
    assert agent_queue.VARIABLE not in base.agent_env(worker)
    assert not (base.state_path(worker) / base.QUEUES).exists()


def test_a_launch_in_server_mode_names_and_makes_its_own_queue_folder(repo, fake_tmux, monkeypatch):
    monkeypatch.setenv(agent_client.MODE_VARIABLE, "server")
    monkeypatch.setattr(server_run, "ensure", lambda who: None)  # a server runs
    runtime.start_session(str(repo), "s", None, provider="claude")
    # An earlier launch of w1 left its folder, with an entry in it.
    earlier = base.state_path(state.Agent("s", "w1", "", "", None, None, "", "")) / base.QUEUES
    (earlier / "0ld1aunch").mkdir(parents=True)
    (earlier / "0ld1aunch" / "1-a-event.json").write_text("{}")
    runtime.spawn_worker("s", "task", name="w1")
    w1 = state.get_agent("s", "w1")
    folder = base.queue_path(w1)
    assert folder == base.state_path(w1) / "agent-api-queue" / w1.instance
    assert stat.S_IMODE(folder.stat().st_mode) == 0o700
    assert base.agent_env(w1)[agent_queue.VARIABLE] == str(folder)
    assert base.mcp_server(w1).env[agent_queue.VARIABLE] == str(folder)
    assert [p.name for p in earlier.iterdir()] == [w1.instance]


def test_an_unknown_mode_refuses_the_launch_and_leaves_nothing(
    repo, fake_tmux, agents_tmp, monkeypatch
):
    """No window, no session, no temporary folder of its agents: the check comes first."""
    monkeypatch.setenv(agent_client.MODE_VARIABLE, "remote")
    with pytest.raises(runtime.LadoError) as refused:
        runtime.start_session(str(repo), "s", None, provider="claude")
    assert str(refused.value) == "LADO_AGENT_API is remote: use inprocess or server"
    assert fake_tmux == []
    assert state.get_session("s") is None
    assert list(agents_tmp.rglob("*")) == []


def test_an_unknown_mode_refuses_a_worker_and_leaves_nothing(
    repo, fake_tmux, agents_tmp, monkeypatch
):
    runtime.start_session(str(repo), "s", None, provider="claude")
    before = sorted(agents_tmp.rglob("*"))
    calls = len(fake_tmux)
    monkeypatch.setenv(agent_client.MODE_VARIABLE, "remote")
    with pytest.raises(runtime.LadoError, match="LADO_AGENT_API is remote"):
        runtime.spawn_worker("s", "task", name="w1")
    assert state.get_agent("s", "w1") is None
    assert sorted(agents_tmp.rglob("*")) == before and len(fake_tmux) == calls


# The queue (lado.agent_queue): what the server did not take waits on disk.


@pytest.fixture
def queue(server_mode, tmp_path, monkeypatch):
    """The launch's queue folder, named by its variable."""
    folder = tmp_path / "agent-api-queue" / "i1"
    folder.mkdir(parents=True, mode=0o700)
    monkeypatch.setenv(agent_queue.VARIABLE, str(folder))
    return folder


def _queued(folder) -> list[dict]:
    return [e.body for e in agent_queue.read(folder, ("s", "w1", "i1"), (1,)).entries]


def test_an_event_the_server_never_took_is_queued_after_its_budget(queue, lado_home, clock):
    began = clock.now
    call = dataclasses.replace(_call(began, limit=600), snapshot={"failed": "no git"})
    before = time.time()
    assert agent_client.hook_event(TOKEN, call) is None
    assert clock.now - began + 1.0 > agent_client.RETRY_FOR  # after its attempts
    [entry] = _queued(queue)
    assert entry == {
        "format": agent_queue.FORMAT,
        "api": agent_client.API_VERSION,
        "kind": agent_queue.EVENT,
        "session": "s",
        "agent": "w1",
        "instance": "i1",
        "token": TOKEN,
        "id": "ab" * 16,
        "written": entry["written"],
        "age": entry["age"],
        "cause": agent_queue.UNREACHABLE,
        "native": "Stop",
        "payload": "{}",
        "snapshot": {"failed": "no git"},
        "class": agent_client.NEEDS_ANSWER,
    }
    assert before <= entry["written"] <= time.time()
    assert entry["age"] == pytest.approx(clock.now - began)
    assert _log(lado_home) == [
        "Stop s/w1: agent-api /hook/event: unreachable: no socket at the address; queued"
    ]


def test_an_unreachable_notification_is_queued_at_once(queue, clock):
    agent_client.hook_event(TOKEN, _call(clock.now, kind=agent_client.NOTIFICATION))
    assert clock.slept == []
    [entry] = _queued(queue)
    assert entry["class"] == agent_client.NOTIFICATION


def test_a_503_to_the_end_of_the_budget_is_queued(fake, queue, monkeypatch):
    monkeypatch.setattr(agent_client, "RETRY_FOR", 0.3)
    fake.answers = [(503, {"error": "event not processed"})]
    assert agent_client.hook_event(TOKEN, _call(limit=60)) is None
    assert len(fake.requests) > 1
    assert [e["id"] for e in _queued(queue)] == ["ab" * 16]


def test_a_request_without_an_answer_is_queued_too(fake, queue, lado_home, monkeypatch):
    """The server may have applied it: its id makes a second application nothing."""
    monkeypatch.setattr(agent_client, "ANSWER_WITHIN", 0.3)
    fake.delay = 1.0
    agent_client.hook_event(TOKEN, _call(limit=60))
    assert [(e["id"], e["cause"]) for e in _queued(queue)] == [("ab" * 16, agent_queue.LATE)]
    assert _log(lado_home) == [
        "Stop s/w1: agent-api /hook/event: no answer within the hook's budget; queued (late)"
    ]


@pytest.mark.parametrize("status", [400, 401, 409, 500])
def test_a_refusal_or_the_server_s_failure_is_never_queued(fake, queue, status):
    fake.answers = [(status, {"error": "why"})]
    agent_client.hook_event(TOKEN, _call(limit=60))
    assert list(queue.iterdir()) == []


def test_a_confirmation_the_server_never_took_is_queued_with_the_event_s_id(queue, lado_home):
    answer = agent_client.Answer("x", "claude", "turn_end")
    agent_client.hook_done(TOKEN, _call(), answer, None)
    [entry] = _queued(queue)
    assert (entry["kind"], entry["id"], entry["native"]) == (agent_queue.PRINTED, "ab" * 16, "Stop")
    assert (entry["answer"], entry["failure"]) == (
        {"provider": "claude", "where": "turn_end"},
        None,
    )
    assert _log(lado_home)[0].endswith(
        "agent-api /hook/done: unreachable: no socket at the address; queued"
    )


def test_an_error_report_the_server_never_took_is_queued(queue, lado_home):
    agent_client.report_error("hook:Stop", ValueError("x"), None, "s", "w1", "i1")
    [entry] = _queued(queue)
    assert entry["kind"] == agent_queue.ERROR and len(entry["id"]) == 32
    assert entry["error"]["where"] == "hook:Stop" and entry["error"]["type"] == "ValueError"
    assert entry["age"] == 0


def test_an_entry_that_cannot_be_written_is_one_line_and_the_hook_goes_on(queue, lado_home, clock):
    queue.rmdir()
    assert agent_client.hook_event(TOKEN, _call(clock.now, kind=agent_client.NOTIFICATION)) is None
    [line] = _log(lado_home)
    assert line.startswith(
        "Stop s/w1: agent-api /hook/event: unreachable: no socket at the address;"
    )
    assert "not queued: FileNotFoundError" in line and TOKEN not in line


def test_an_entry_over_the_caps_is_counted_not_written(queue, lado_home, clock):
    call = dataclasses.replace(
        _call(clock.now, kind=agent_client.NOTIFICATION), payload="x" * agent_queue.ENTRY_MAX
    )
    agent_client.hook_event(TOKEN, call)
    assert _queued(queue) == []
    assert agent_queue.dropped(queue) == (1, False)
    assert _log(lado_home)[0].endswith("; not queued: over the queue's caps")


def test_no_token_is_not_queued(queue, lado_home, clock):
    agent_client.hook_event(None, _call(clock.now, kind=agent_client.NOTIFICATION))
    assert list(queue.iterdir()) == []
    assert _log(lado_home)[0].endswith("; not queued: no agent token")


# The server started on demand.


def test_no_socket_starts_the_server_once_and_the_attempts_go_on(server_mode, lado_home, clock):
    server_start.start.started = 4242
    began = clock.now
    assert agent_client.hook_event(TOKEN, _call(began, limit=600)) is None
    assert server_start.start.who == ["hook:s/w1"]
    assert clock.slept[:5] == [0.1, 0.2, 0.4, 0.8, 1.0]  # the budget as before
    assert clock.now - began <= agent_client.RETRY_FOR
    assert _log(lado_home)[0] == "Stop s/w1: started lado server (pid 4242)"
    assert len(_log(lado_home)) == 2  # and the call's own line


def test_a_process_starts_the_server_once(server_mode, lado_home, clock):
    server_start.start.started = 4242
    call = _call(clock.now, kind=agent_client.NOTIFICATION)
    agent_client.hook_event(TOKEN, call)
    agent_client.hook_done(TOKEN, call, agent_client.Answer("x", "claude", "turn_end"), None)
    assert server_start.start.who == ["hook:s/w1"]


def test_a_start_that_started_nothing_is_asked_again(server_mode, lado_home, clock):
    """The lock held or the throttle: nothing started, so a later attempt of the same
    process (the long-lived front of `lado mcp`) may start it."""
    call = _call(clock.now, kind=agent_client.NOTIFICATION)
    agent_client.hook_event(TOKEN, call)
    server_start.start.started = 4242
    agent_client.hook_done(TOKEN, call, agent_client.Answer("x", "claude", "turn_end"), None)
    agent_client.hook_done(TOKEN, call, agent_client.Answer("x", "claude", "turn_end"), None)
    assert server_start.start.who == ["hook:s/w1", "hook:s/w1"]


def test_an_agents_stop_starts_no_server_and_waits_in_the_queue(queue, server_mode, clock):
    """`lado stop` with the server down: the stop hook's event and its confirmation are
    queued, and no server is started for them."""
    server_start.start.started = 4242
    call = dataclasses.replace(_call(clock.now, kind=agent_client.NOTIFICATION), stop=True)
    agent_client.hook_event(TOKEN, call)
    agent_client.hook_done(TOKEN, call, agent_client.Answer("x", "claude", "session_end"), None)
    assert server_start.start.who == []
    assert [e["kind"] for e in _queued(queue)] == [agent_queue.EVENT, agent_queue.PRINTED]


def test_a_notification_starts_the_server_and_makes_its_one_attempt(server_mode, clock):
    agent_client.hook_event(TOKEN, _call(clock.now, kind=agent_client.NOTIFICATION))
    assert server_start.start.who == ["hook:s/w1"]
    assert clock.slept == []


def test_nothing_listening_starts_the_server(server_mode, lado_home, clock):
    import socket

    bound = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    bound.bind(str(server_mode))  # a socket no one listens on: connect is refused
    try:
        agent_client.hook_event(TOKEN, _call(clock.now, kind=agent_client.NOTIFICATION))
    finally:
        bound.close()
    assert server_start.start.who == ["hook:s/w1"]
    assert "nothing listens at the address" in _log(lado_home)[-1]


def test_no_start_is_no_line(server_mode, lado_home, clock):
    # The lock held, the throttle, no LADO_HOME: the recorder's default.
    agent_client.hook_event(TOKEN, _call(clock.now, kind=agent_client.NOTIFICATION))
    assert server_start.start.who == ["hook:s/w1"]
    assert not any("started lado server" in line for line in _log(lado_home))


def test_a_failing_start_is_one_line_and_the_hook_goes_on(
    server_mode, lado_home, clock, monkeypatch
):
    def fails(who, **kwargs):
        raise PermissionError("not allowed")

    monkeypatch.setattr(server_start, "start", fails)
    agent_client.hook_event(TOKEN, _call(clock.now, kind=agent_client.NOTIFICATION))
    log = _log(lado_home)
    assert log[0] == "Stop s/w1: could not start lado server: PermissionError: not allowed"
    assert "unreachable: no socket at the address" in log[1]


def test_a_stopping_server_is_not_started(fake, lado_home):
    fake.answers = [(503, {"error": "server stopping"})]
    agent_client.hook_event(TOKEN, _call(kind=agent_client.NOTIFICATION))
    assert server_start.start.who == []


def test_no_answer_in_time_starts_nothing(fake, monkeypatch):
    monkeypatch.setattr(agent_client, "ANSWER_WITHIN", 0.3)
    fake.delay = 1.0
    agent_client.hook_event(TOKEN, _call(limit=60))
    assert server_start.start.who == []


def test_no_address_starts_nothing(server_mode, monkeypatch):
    monkeypatch.delenv(agent_client.ADDRESS_VARIABLE)
    agent_client.hook_event(TOKEN, _call())
    assert server_start.start.who == []


def test_the_front_of_lado_mcp_starts_the_server(server_mode, lado_home, clock):
    server_start.start.started = 4242
    with pytest.raises(agent_client.Unreachable):
        agent_client.mcp_ready(TOKEN, McpCall("s", "w1", "i1"))
    assert server_start.start.who == ["mcp:s/w1"]
    assert sum(clock.slept) <= agent_client.MCP_RETRY_FOR
    assert _log(lado_home)[0] == "mcp s/w1: started lado server (pid 4242)"


def test_an_error_report_starts_nothing(server_mode):
    agent_client.report_error("hook:Stop", RuntimeError("x"), session="s", agent="w1")
    assert server_start.start.who == []


def test_in_process_the_hook_never_asks_for_a_server(lado_home, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("the starter was called in process")

    monkeypatch.setattr(server_start, "start", refuse)
    monkeypatch.setattr(agent_api, "hook_event", lambda token, call: None)
    assert agent_client.hook_event(TOKEN, _call()) is None


def test_the_in_process_hook_does_not_load_the_starter(lado_home):
    """A hook of `inprocess` mode does no new work: its process never imports the starter."""
    import subprocess
    import sys

    code = (
        "import atexit, runpy, sys;"
        " atexit.register(lambda: print('lado.server_start' in sys.modules, file=sys.stderr));"
        " sys.argv = ['hook_entry', 'Stop', '--session', 's', '--agent', 'a', '--instance', 'i',"
        " '--class', 'needs_answer'];"
        " runpy.run_module('lado.hook_entry', run_name='__main__')"
    )
    env = {k: v for k, v in os.environ.items() if k != agent_client.MODE_VARIABLE}
    done = subprocess.run(
        [sys.executable, "-c", code], input="{}", capture_output=True, text=True, env=env
    )
    assert done.stderr.strip().splitlines()[-1] == "False"


# While lado update or lado uninstall keeps the server down: both locks held.


@pytest.fixture
def kept_down(server_mode, lado_home):
    """The server's lock and the update's lock of the LADO_HOME held, as `lado update` and
    `lado uninstall` hold them (open files of their own: flock tells them from ours)."""
    import fcntl

    held = []
    for name in ("server.lock", "update.lock"):
        lock = open(lado_home / name, "a")
        fcntl.flock(lock, fcntl.LOCK_EX)
        held.append(lock)
    yield
    for lock in held:
        lock.close()


def test_a_hook_queues_at_once_while_lado_keeps_the_server_down(kept_down, queue, lado_home):
    began = time.monotonic()
    assert agent_client.hook_event(TOKEN, _call(began, limit=600)) is None
    assert time.monotonic() - began < 0.5
    assert server_start.start.who == []
    assert [e["kind"] for e in _queued(queue)] == [agent_queue.EVENT]
    [line] = _log(lado_home)
    assert line == (
        "Stop s/w1: agent-api /hook/event: unreachable: LADO keeps the server down"
        " (lado update or lado uninstall runs); queued (starting)"
    )


def test_the_front_of_lado_mcp_waits_out_its_budget_while_lado_keeps_the_server_down(
    kept_down, lado_home, clock
):
    """A real update keeps the server down longer than the front's budget: it tries again to
    its end, asks for no server, and fails as before."""
    began = clock.now
    with pytest.raises(agent_client.Unreachable, match="LADO keeps the server down"):
        agent_client.mcp_ready(TOKEN, McpCall("s", "w1", "i1"))
    assert clock.now - began + 1.0 > agent_client.MCP_RETRY_FOR
    assert clock.now - began <= agent_client.MCP_RETRY_FOR
    assert server_start.start.who == []


def test_the_front_of_lado_mcp_gets_its_tools_from_a_server_moved_while_kept_down(
    server_mode, lado_home, clock, monkeypatch
):
    """0.51.0's update moves the server (`lado ui --port`) while it holds the update's
    lock: for a second or two LADO keeps the server down. An agent's `lado mcp` starting
    then gets its tools once the moved server answers."""
    kept = {"down": True}
    monkeypatch.setattr(server_start, "kept_down", lambda folder: kept["down"])
    asked = []

    def request(method, route, body, timeout, token, who):
        asked.append(route)
        if len(asked) < 4:
            raise agent_client.NotListening("no socket at the address")
        return {"tool_set": "worker", "folders": {}}

    def sleep(seconds):
        Clock.sleep(clock, seconds)
        kept["down"] = clock.now - began < 2.0  # the move takes about 2 s

    began = clock.now
    monkeypatch.setattr(agent_client, "_request", request)
    monkeypatch.setattr(clock, "sleep", sleep)
    assert agent_client.mcp_refusal(TOKEN, McpCall("s", "w1", "i1")) is None
    assert asked == ["/mcp/tools"] * 4
    assert server_start.start.who == []  # LADO brings the server back itself


def test_the_server_s_lock_alone_is_a_server_starting_and_tried_again(
    server_mode, lado_home, clock
):
    """`lado ui`'s restart holds the server's lock without the update's: the new server
    comes within a second or two, so the hook tries again as for any start."""
    with server_run.take_lock():
        began = clock.now
        agent_client.hook_event(TOKEN, _call(began, limit=600))
    assert clock.slept[:3] == [0.1, 0.2, 0.4]
    assert server_start.start.who[0] == "hook:s/w1"  # asked again: it started nothing
    assert "keeps the server down" not in "".join(_log(lado_home))


def test_an_agent_s_stop_hook_queues_at_once_while_lado_keeps_the_server_down(
    kept_down, queue, lado_home
):
    """`lado uninstall` stops the agents after the server: their stop hooks start no server
    and end at once."""
    call = dataclasses.replace(_call(time.monotonic(), limit=600), stop=True)
    began = time.monotonic()
    agent_client.hook_event(TOKEN, call)
    assert time.monotonic() - began < 0.5
    assert server_start.start.who == []


# Why an entry waits (lado.agent_queue's causes), and a server starting.


def _notification(began: float, stop: bool = False) -> HookCall:
    return dataclasses.replace(_call(began, kind=agent_client.NOTIFICATION), stop=stop)


def _causes(folder) -> list[str]:
    return [agent_queue.cause(entry) for entry in _queued(folder)]


@pytest.fixture
def lock_held(server_mode, lado_home):
    """The server's lock held by another process's server, starting or running."""
    with server_run.take_lock():
        yield


def test_a_notification_tries_again_while_its_own_server_starts(
    queue, lado_home, clock, monkeypatch
):
    """It started the server, whose process runs: within its 2 s, never past them, and
    what the server did not take by then waits as a server starting."""
    server_start.start.started = 4242
    monkeypatch.setattr(agent_client, "_runs", lambda pid: pid == 4242)
    began = clock.now
    assert agent_client.hook_event(TOKEN, _notification(began)) is None
    assert clock.slept == [0.1, 0.2, 0.4, 0.8]  # another 1 s would pass the 2 s
    assert clock.now - began <= agent_client.ONE_ATTEMPT
    assert server_start.start.who == ["hook:s/w1"]  # asked once
    assert _causes(queue) == [agent_queue.STARTING]
    assert _log(lado_home)[-1] == (
        "Stop s/w1: agent-api /hook/event: unreachable: no socket at the address; queued (starting)"
    )


def test_a_notification_tries_again_while_another_process_s_server_starts(
    lock_held, queue, lado_home, clock
):
    began = clock.now
    agent_client.hook_event(TOKEN, _notification(began))
    assert clock.slept == [0.1, 0.2, 0.4, 0.8]
    assert clock.now - began <= agent_client.ONE_ATTEMPT
    assert _causes(queue) == [agent_queue.STARTING]


def test_a_notification_is_answered_on_its_attempt_after_the_server_came_up(
    lock_held, queue, lado_home, clock, monkeypatch
):
    tries = []

    def request(*args, **kwargs):
        tries.append(1)
        if len(tries) == 1:
            raise agent_client.NotListening("nothing listens at the address")
        return {"answer": {"output": "hi", "provider": "claude", "where": "turn_end"}}

    monkeypatch.setattr(agent_client, "_request", request)
    answer = agent_client.hook_event(TOKEN, _notification(clock.now))
    assert answer.output == "hi"
    assert clock.slept == [0.1]
    assert list(queue.iterdir()) == [] and _log(lado_home) == []


def test_a_started_server_that_died_is_no_server_starting(queue, lado_home, clock):
    """Its process ended before it listened: no second start in this process, one attempt,
    and the event waits as an outage."""
    server_start.start.started = 4242  # `_runs` says it runs nowhere
    agent_client.hook_event(TOKEN, _notification(clock.now))
    call = _notification(clock.now)
    agent_client.hook_done(TOKEN, call, agent_client.Answer("x", "claude", "turn_end"), None)
    assert clock.slept == []
    assert server_start.start.who == ["hook:s/w1"]
    assert _causes(queue) == [agent_queue.UNREACHABLE] * 2
    assert _log(lado_home)[1].endswith("no socket at the address; queued")


def test_a_server_kept_down_is_waited_for_by_no_hook_and_queues_as_starting(
    kept_down, queue, clock
):
    """A hook does not wait for a server LADO keeps down, but the server LADO brings back
    applies its event with no notice of an outage, as one that was starting."""
    agent_client.hook_event(TOKEN, _notification(clock.now))
    assert clock.slept == []
    assert _causes(queue) == [agent_queue.STARTING]


def test_without_lado_home_no_server_is_seen_starting(lock_held, queue, clock, monkeypatch):
    """An agent in a container cannot see the server's lock."""
    monkeypatch.setattr(server_start, "home", lambda env=None: None)
    agent_client.hook_event(TOKEN, _notification(clock.now))
    assert clock.slept == []
    assert _causes(queue) == [agent_queue.UNREACHABLE]


def test_an_agent_s_stop_hook_tries_again_while_a_server_starts_and_starts_none(
    lock_held, queue, clock
):
    began = clock.now
    agent_client.hook_event(TOKEN, _notification(began, stop=True))
    assert clock.slept == [0.1, 0.2, 0.4, 0.8]
    assert server_start.start.who == []
    assert _causes(queue) == [agent_queue.STARTING]


def test_a_process_s_own_pid_runs_and_a_reaped_one_does_not():
    import subprocess
    import sys

    assert agent_client._runs(os.getpid())
    ended = subprocess.Popen([sys.executable, "-c", "pass"])
    ended.wait()
    assert not agent_client._runs(ended.pid)


@pytest.mark.parametrize(
    "answers, cause",
    [
        ([(503, {"error": "event not processed"})], agent_queue.LATE),
        ([(503, {"error": "event in progress"})], agent_queue.LATE),
        ([(503, {})], agent_queue.LATE),
        ([(503, {"error": "server stopping"})], agent_queue.UNREACHABLE),
        ([(None, {})], agent_queue.UNREACHABLE),  # the connection ended before the answer
    ],
)
def test_a_server_s_answer_but_one_gives_its_cause(fake, queue, lado_home, answers, cause):
    fake.answers = answers
    agent_client.hook_event(TOKEN, _call(kind=agent_client.NOTIFICATION))
    assert _causes(queue) == [cause]
    queued = "; queued" + ("" if cause == agent_queue.UNREACHABLE else f" ({cause})")
    assert _log(lado_home)[-1].endswith(queued)


def test_a_503_after_a_server_starting_is_late(lock_held, queue, lado_home, clock, monkeypatch):
    """The last attempt's outcome is the cause: the server came up and was busy."""
    outcomes = [
        agent_client.NotListening("nothing listens at the address"),
        agent_client.Late("503 event not processed"),
    ]

    def request(*args, **kwargs):
        raise outcomes.pop(0) if len(outcomes) > 1 else outcomes[0]

    monkeypatch.setattr(agent_client, "_request", request)
    agent_client.hook_event(TOKEN, _notification(clock.now))
    assert _causes(queue) == [agent_queue.LATE]


def test_a_connect_that_timed_out_is_late(server_mode, queue, lado_home, monkeypatch):
    """Something holds the socket and does not take the connection: its backlog full."""
    import socket

    class Full(socket.socket):
        def connect(self, address):
            raise TimeoutError("timed out")

    monkeypatch.setattr(agent_client.socket, "socket", Full)
    agent_client.hook_event(TOKEN, _call(kind=agent_client.NOTIFICATION))
    assert _causes(queue) == [agent_queue.LATE]
    assert _log(lado_home)[-1].endswith("unreachable: the connection timed out; queued (late)")


def test_no_address_is_unreachable(server_mode, queue, clock, monkeypatch):
    monkeypatch.delenv(agent_client.ADDRESS_VARIABLE)
    agent_client.hook_event(TOKEN, _notification(clock.now))
    assert _causes(queue) == [agent_queue.UNREACHABLE]


def test_no_time_left_without_an_attempt_is_unreachable(fake, queue):
    agent_client.hook_event(
        TOKEN, _call(time.monotonic() - 2.5, kind=agent_client.NOTIFICATION, limit=4)
    )
    assert fake.requests == []
    assert _causes(queue) == [agent_queue.UNREACHABLE]


def test_no_time_left_after_an_attempt_keeps_its_cause(
    lock_held, queue, lado_home, clock, monkeypatch
):
    """A sleep that overslept the budget (a loaded machine): the attempt before says why."""

    def oversleep(seconds):
        clock.sleep(seconds + 5.0)

    monkeypatch.setattr(
        agent_client,
        "time",
        SimpleNamespace(monotonic=clock.monotonic, sleep=oversleep, time=time.time),
    )
    agent_client.hook_event(TOKEN, _notification(clock.now))
    assert len(clock.slept) == 1
    assert _causes(queue) == [agent_queue.STARTING]
    assert _log(lado_home)[-1].endswith("unreachable: no time left in the hook; queued (starting)")


def test_an_error_report_the_server_did_not_answer_in_time_is_late(fake, queue, monkeypatch):
    monkeypatch.setattr(agent_client, "ONE_ATTEMPT", 0.3)
    fake.delay = 1.0
    agent_client.report_error("hook:Stop", ValueError("x"), None, "s", "w1", "i1")
    assert _causes(queue) == [agent_queue.LATE]
