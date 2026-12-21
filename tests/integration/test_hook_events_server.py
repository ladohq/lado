"""Hook events in the suite's Agent API mode (tests/agent_api_mode.py), in `server` mode
through the test's own `lado server` (tests/integration/conftest.py, `isolated`): a turn's
end that reaches LADO after the next turn's start changes nothing; and, only through the
server, an answer lost on its way and asked for again hands nothing over twice, and a
session held in the server does not slow another session's hooks."""

import dataclasses
import json
import os
import secrets
import shutil
import socket
import statistics
import subprocess
import sys
import threading
import time

import agent_helpers
import fake_provider
import pytest

from lado import agent_client, agent_token, loop, runtime, state, tmux
from lado.providers import base

pytestmark = pytest.mark.integration

SESSION = "itest"


def wait_for(check, what: str, timeout: float = agent_helpers.TIMEOUT):
    return agent_helpers.wait_for(check, what, SESSION, timeout)


def status(agent: str) -> str:
    return state.get_agent(SESSION, agent).status


def hooks_log() -> list[str]:
    path = state.home() / "hooks.log"
    return path.read_text().splitlines() if path.exists() else []


def hook_call(agent: state.Agent, native: str, payload: dict, age: float) -> agent_client.HookCall:
    """A hook run of `agent` for `native` that began `age` seconds ago."""
    return agent_client.HookCall(
        native,
        agent.session,
        agent.name,
        agent.instance,
        json.dumps(payload),
        time.monotonic() - age,
        time.time() - age,
        event_id=secrets.token_hex(16),
        kind=agent_client.NEEDS_ANSWER,
    )


def run_hook(agent: state.Agent, native: str, payload: dict, age: float):
    """The hook's client half as hook_entry runs it, in this process: in `server` mode it
    sends the request to the server's socket with the age as `Lado-Age`."""
    token = agent_token.mint(agent.session, agent.name, agent.instance)
    return agent_client.hook_event(token, hook_call(agent, native, payload, age))


def _worker(repo) -> state.Agent:
    """A session of the fake agent with an idle worker w1."""
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    runtime.spawn_worker(SESSION, "lines 1", name="w1")
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle after its task")
    return state.get_agent(SESSION, "w1")


def test_a_turn_end_from_before_the_next_turn_start_leaves_the_agent_busy(repo):
    w1 = _worker(repo)
    # The next turn's start, whose hook began 1 s ago, reaches LADO first.
    assert run_hook(w1, base.PROMPT_SUBMIT, {"prompt": "next"}, age=1.0) is None
    assert status("w1") == state.BUSY
    runtime.send_message(SESSION, "supervisor", "w1", "queued meanwhile")
    # Then the previous turn's end, whose hook began 2 s ago.
    answer = run_hook(w1, base.TURN_END, {}, age=2.0)
    assert answer is None
    assert status("w1") == state.BUSY
    [queued] = [m for m in state.list_messages(SESSION) if m.summary == "queued meanwhile"]
    assert queued.state == state.PENDING
    late = [line for line in hooks_log() if "from before its latest turn's start" in line]
    assert len(late) == 1 and f"{SESSION}/w1" in late[0]
    # The running turn's own end hands the queue over.
    answer = run_hook(w1, base.TURN_END, {}, age=0.0)
    assert answer is not None and "queued meanwhile" in answer.output
    runtime.stop_session(SESSION)


def _send_and_go(call: agent_client.HookCall, token: str) -> None:
    """The hook's request written whole to the server's socket, and the connection closed
    before its answer: a hook its CLI killed, or an answer lost on the way."""
    body = json.dumps({"native": call.native, "payload": call.payload, "snapshot": None})
    head = (
        "POST /hook/event HTTP/1.1\r\nHost: agent-api\r\nLado-Api-Version: 1\r\n"
        f"Lado-Age: 0\r\nLado-Wait: 20\r\nLado-Event-Id: {call.event_id}\r\n"
        f"Authorization: Bearer {token}\r\nContent-Type: application/json\r\n"
        f"Lado-Session: {call.session}\r\nLado-Agent: {call.agent}\r\n"
        f"Lado-Instance: {call.instance}\r\n"
        f"Content-Length: {len(body)}\r\n\r\n"
    )
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.connect(os.environ[agent_client.ADDRESS_VARIABLE])
        sock.sendall(head.encode() + body.encode())


@pytest.mark.agent_api("server", reason="an answer lost on the socket, asked for again by its id")
def test_a_lost_answer_asked_for_again_hands_nothing_over_twice(repo):
    w1 = _worker(repo)
    assert run_hook(w1, base.PROMPT_SUBMIT, {"prompt": "work"}, age=0.0) is None
    runtime.send_message(SESSION, "supervisor", "w1", "report")
    token = agent_token.mint(SESSION, "w1", w1.instance)
    end = hook_call(w1, base.TURN_END, {}, age=0.0)
    _send_and_go(end, token)

    def handed_over():
        [report] = [m for m in state.list_messages(SESSION) if m.summary == "report"]
        return report.state == state.SENT

    wait_for(handed_over, "the first attempt's hand-over")
    # The client tries again with the same id and gets the answer it lost.
    answer = agent_client.hook_event(token, dataclasses.replace(end, began=time.monotonic()))
    assert answer is not None and answer.output.count("report") == 1
    [report] = [m for m in state.list_messages(SESSION) if m.summary == "report"]
    assert (report.state, report.attempts, report.channel) == (state.SENT, 1, state.HOOK_OUTPUT)
    # A new event of the same turn's end, by another id, has nothing to hand over.
    assert run_hook(w1, base.TURN_END, {}, age=0.0) is None
    runtime.stop_session(SESSION)


# One session held in the server does not slow another's hooks.


def _hook_process(agent: state.Agent, native: str) -> float:
    """The seconds of `agent`'s hook process for `native`, from its spawn to its exit, as
    hook_argv writes it (with the fake providers known)."""
    argv = [sys.executable, str(fake_provider.LADO), "hook", native, "--session", agent.session]
    argv += ["--agent", agent.name, "--instance", agent.instance, "--class", "needs_answer"]
    env = {
        **os.environ,
        agent_client.TOKEN_VARIABLE: agent_token.mint(agent.session, agent.name, agent.instance),
    }
    began = time.monotonic()
    done = subprocess.run(argv, input=b'{"prompt": "go"}', capture_output=True, env=env)
    took = time.monotonic() - began
    assert done.returncode == 0, done.stderr
    return took


def _median_of_hooks(agent: state.Agent, runs: int = 10) -> float:
    return statistics.median(_hook_process(agent, base.PROMPT_SUBMIT) for _ in range(runs))


@pytest.mark.agent_api("server", reason="a session-start hook held in the server's wait")
def test_a_session_held_in_the_server_does_not_slow_another_session_s_hooks(repo, tmp_path):
    other = agent_helpers.init_repo(tmp_path / "other")
    for session, where in (("held", other), (SESSION, repo)):
        runtime.start_session(str(where), session, None, "fake")
        agent_helpers.wait_for(
            lambda s=session: state.get_agent(s, "supervisor").status == state.IDLE,
            "the supervisor idle",
            session,
        )
    b = state.get_agent(SESSION, "supervisor")
    baseline = _median_of_hooks(b)
    # Session A: an agent starting whose LADO MCP server never lists its tools, its
    # session-start hook held in the server's wait for them.
    starting = state.Agent("held", "w9", "worker", str(other), None, None, state.STARTING, "fake")
    state.add_agent(starting)
    start = hook_call(starting, base.SESSION_START, {}, age=0.0)
    token = agent_token.mint("held", "w9", starting.instance)
    held = threading.Thread(target=agent_client.hook_event, args=(token, start), daemon=True)
    held.start()
    try:
        time.sleep(0.5)  # in the server's wait by now
        assert held.is_alive()
        during = _median_of_hooks(b)
        assert held.is_alive()  # A is still held
    finally:
        state.add_event("held", "w9", state.MCP_READY, starting.instance)
        held.join(5)
    print(
        f"\nhook of session B: baseline {baseline * 1000:.0f} ms,"
        f" while session A is held {during * 1000:.0f} ms"
    )
    assert during <= 2 * baseline and during < 1.0
    for session in ("held", SESSION):
        runtime.stop_session(session)


def _hanging_tmux(folder, flag, sock: str) -> str:
    """A PATH whose tmux answers no command on the socket `sock` while the file `flag` is
    there (tmux.TIMEOUT ends such a call), and is the real tmux otherwise."""
    folder.mkdir()
    script = folder / "tmux"
    script.write_text(
        "#!/bin/sh\n"
        f'while [ "$2" = "{sock}" ] && [ -e "{flag}" ]; do sleep 0.1; done\n'
        f'exec "{shutil.which("tmux")}" "$@"\n'
    )
    script.chmod(0o755)
    return f"{folder}{os.pathsep}{os.environ['PATH']}"


@pytest.mark.own_server  # its PATH's tmux hangs on session A's socket
@pytest.mark.agent_api("server", reason="the sessions' passes run in the server")
def test_a_hung_pass_of_one_session_holds_up_neither_the_passes_nor_the_hooks_of_another(
    repo, tmp_path, monkeypatch, server_on_path, kill_tmux_server
):
    suite = tmux.socket()
    hung, flag = f"{suite}-hung", tmp_path / "hang"
    server_on_path(_hanging_tmux(tmp_path / "tools", flag, hung))
    monkeypatch.setenv("LADO_TMUX_SOCKET", hung)  # session A's windows on a socket of their own
    try:
        runtime.start_session(str(agent_helpers.init_repo(tmp_path / "a")), "held", None, "fake")
        agent_helpers.wait_for(
            lambda: state.get_agent("held", "supervisor").status == state.IDLE,
            "A's supervisor idle",
            "held",
        )
        monkeypatch.setenv("LADO_TMUX_SOCKET", suite)
        _worker(repo)  # session B, with w1
        b = state.get_agent(SESSION, "supervisor")
        baseline = _median_of_hooks(b)
        flag.touch()  # A's next pass hangs in its window list, for tmux.TIMEOUT each time
        time.sleep(4 * loop.INTERVAL)
        during = _median_of_hooks(b)
        # B's window check goes on: w1's window closed without a hook, noticed in two passes.
        tmux.kill_window(SESSION, "w1")
        closed = time.monotonic()
        wait_for(lambda: status("w1") == state.STOPPED, "w1 stopped by B's window check")
        noticed = time.monotonic() - closed
        assert flag.exists()
    finally:
        flag.unlink(missing_ok=True)
        kill_tmux_server(hung)
    print(
        f"\nsession A hung: B's hook baseline {baseline * 1000:.0f} ms, during "
        f"{during * 1000:.0f} ms; B's closed window noticed in {noticed:.2f} s"
    )
    assert during <= 2 * baseline and during < 1.0
    assert noticed < 2 * loop.INTERVAL + 1
    runtime.stop_session(SESSION)


def _journaled() -> list[dict]:
    journal = state.home() / "errors.jsonl"
    lines = journal.read_text().splitlines() if journal.exists() else []
    return [json.loads(line) for line in lines]


def _inputs(agent: str) -> list[str]:
    log = agent_helpers.fake_logs(SESSION, agent) / "inputs.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def test_a_session_on_its_own_tmux_socket_gets_its_messages_there(
    repo, monkeypatch, kill_tmux_server
):
    suite = tmux.socket()  # the test's lado server runs on it in `server` mode
    other = f"{suite}-other"
    monkeypatch.setenv("LADO_TMUX_SOCKET", other)
    try:
        runtime.start_session(str(repo), SESSION, None, "fake-paste")
        wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
        runtime.send_message(SESSION, "lado", "supervisor", "pause")
        wait_for(lambda: agent_helpers.paused(SESSION, "supervisor", 1), "the pause")
        runtime.send_message(SESSION, "lado", "supervisor", "on its own socket")
        # Its turn's end hook types the queued message in.
        agent_helpers.release(SESSION, "supervisor", 1)
        wait_for(
            lambda: "[from lado] on its own socket" in _inputs("supervisor"), "the message typed"
        )
        assert "on its own socket" in tmux.capture(SESSION, "supervisor")
        assert not [e for e in _journaled() if e["where"] == "state:after-commit"]
        assert not tmux.server_running(suite) or "itest" not in tmux._run_once(
            ["list-sessions", "-F", "#{session_name}"], None, suite
        )
        runtime.stop_session(SESSION)
    finally:
        kill_tmux_server(other)


def test_a_hook_with_another_agent_s_token_changes_nothing(repo):
    w1 = _worker(repo)
    supervisor = state.get_agent(SESSION, "supervisor")
    runtime.send_message(SESSION, "lado", "supervisor", "pause")
    wait_for(lambda: status("supervisor") == state.BUSY, "the supervisor busy")
    # The turn-start hook confirms the messages it received only after it set the agent
    # busy: the snapshot waits for that too, and for the pause the supervisor stays in.
    wait_for(
        lambda: (
            [m.state for m in state.list_messages(SESSION) if m.summary == "pause"]
            == [state.DELIVERED]
        ),
        "the pause delivered",
    )
    wait_for(lambda: agent_helpers.paused(SESSION, "supervisor", 1), "the pause")
    before = {name: (status(name), state.list_messages(SESSION)) for name in ("w1", "supervisor")}
    # The supervisor's hook of its turn's end, with w1's valid token of w1's current launch.
    token = agent_token.mint(SESSION, "w1", w1.instance)
    call = hook_call(supervisor, base.TURN_END, {}, age=0.0)
    assert agent_client.hook_event(token, call) is None
    after = {name: (status(name), state.list_messages(SESSION)) for name in ("w1", "supervisor")}
    assert after == before
    refused = [line for line in hooks_log() if "agent token refused" in line]
    assert refused == [f"hook {SESSION}/supervisor: agent token refused: another launch"]
    assert [e["where"] for e in _journaled() if e["where"].endswith(":token")] == ["hook:token"]
    agent_helpers.release(SESSION, "supervisor", 1)
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("server", reason="the session's recorded socket is read in the server")
def test_a_session_without_a_recorded_socket_gets_its_message_from_the_loop(repo):
    runtime.start_session(str(repo), SESSION, None, "fake-paste")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    with state.connect() as db:  # as a session started before LADO recorded its socket
        db.execute("UPDATE sessions SET environment = '{}' WHERE name = ?", (SESSION,))
    # Such a session has its `lado loop`, as that LADO started it; the server's thread
    # leaves it with its record.
    assert loop.wait_stopped(SESSION, timeout=agent_helpers.TIMEOUT)
    loop.start(SESSION)
    runtime.send_message(SESSION, "lado", "supervisor", "pause")
    wait_for(lambda: agent_helpers.paused(SESSION, "supervisor", 1), "the pause")
    runtime.send_message(SESSION, "lado", "supervisor", "typed by the loop")
    agent_helpers.release(SESSION, "supervisor", 1)
    wait_for(lambda: "[from lado] typed by the loop" in _inputs("supervisor"), "the message typed")
    lines = [line for line in hooks_log() if "no recorded tmux socket" in line]
    assert len(lines) == 1 and f"lado stop {SESSION}, then lado start" in lines[0]
    assert _journaled() == []
    runtime.stop_session(SESSION)
