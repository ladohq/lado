"""`lado server` started on demand in `server` mode: `lado start` brings it up before its
first launch, and an agent's hook that finds no server starts the one of its own LADO_HOME
(lado.server_start); a hook without LADO_HOME starts nothing, two hooks at once leave one
server, and the default mode starts none."""

import contextlib
import json
import os
import queue
import signal
import subprocess
import threading
import time

import agent_helpers
import fake_provider
import leftovers
import pytest
import real_clis

from lado import agent_client, agent_queue, agent_token, interpreter, runtime, state
from lado.providers import base
from lado.server import agent_socket
from lado.server import run as server_run

pytestmark = pytest.mark.integration

SESSION = "itest"
SERVER_ONLY = "the start on demand is the server mode's"
HOOK = fake_provider.lado_command("hook")  # the fake agent's `lado hook`


def wait_for(check, what: str, timeout: float = agent_helpers.TIMEOUT):
    return agent_helpers.wait_for(check, what, SESSION, timeout)


def status(agent: str) -> str:
    return state.get_agent(SESSION, agent).status


def hooks_log() -> list[str]:
    path = state.home() / "hooks.log"
    return path.read_text().splitlines() if path.exists() else []


def server_log() -> str:
    path = server_run.log_path()
    return path.read_text() if path.exists() else ""


def given_up(agent: str) -> bool:
    """Whether a hook of `agent` found no server to the end of its budget."""
    return any(
        f"{SESSION}/{agent}: agent-api" in line and "unreachable" in line for line in hooks_log()
    )


def notices(agent: str) -> list[state.Event]:
    return [
        e for e in state.list_events(SESSION) if e.agent == agent and e.kind == "server_unreachable"
    ]


def inputs(agent: str) -> list:
    log = agent_helpers.fake_logs(SESSION, agent) / "inputs.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def typed(agent: str, text: str) -> int:
    return sum(text in str(given) for given in inputs(agent))


def messages(summary: str) -> list[state.Message]:
    return [m for m in state.list_messages(SESSION) if m.summary == summary]


def servers(home) -> list[leftovers.Process]:
    """The `lado server` processes of the LADO_HOME `home`."""
    found = leftovers.marked("LADO_HOME", str(home))
    return [p for p in found if " server" in p.command and " stop" not in p.command]


def _workers(repo, *names: str) -> None:
    """A session of the fake agent with workers busy in their first turn, paused."""
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    for name in names:
        runtime.spawn_worker(SESSION, "pause", name=name)
    for name in names:
        wait_for(lambda n=name: agent_helpers.paused(SESSION, n, 1), f"{name} paused")


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
@pytest.mark.own_server
def test_lado_start_brings_up_the_server(repo):
    assert server_run.running() is None
    done = subprocess.run(
        fake_provider.lado_command(
            "start", str(repo), "--name", SESSION, "--no-attach", "--provider", "fake"
        ),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    # Its socket answers a moment before it writes server.json.
    info = wait_for(server_run.running, "the started server's server.json")
    assert (
        f"lado: started the LADO server for the agents: {info['url']} (pid {info['pid']})"
        in done.stdout
    )
    assert "started by cli:start" in server_log()
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    assert not given_up("supervisor")  # its session-start hook was answered live
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
@pytest.mark.own_server
def test_a_session_started_with_its_new_server_gets_no_unreachable_notice(repo):
    """The supervisor's first tool list and its start hook reach a server `lado start` has
    just started: each is answered live, nothing waits in its queue, the feed says nothing."""
    done = subprocess.run(
        fake_provider.lado_command(
            "start", str(repo), "--name", SESSION, "--no-attach", "--provider", "fake"
        ),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    supervisor = state.get_agent(SESSION, "supervisor")
    wait_for(
        lambda: any(e.kind == state.MCP_READY for e in state.list_events(SESSION)),
        "its CLI listed LADO's tools",
    )
    assert [line for line in hooks_log() if f"{SESSION}/supervisor" in line] == []
    assert not agent_queue.waiting(base.queue_path(supervisor))
    assert notices("supervisor") == []
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_lado_start_with_a_server_starts_no_second(repo):
    pid = server_run.running()["pid"]
    done = subprocess.run(
        fake_provider.lado_command(
            "start", str(repo), "--name", SESSION, "--no-attach", "--provider", "fake"
        ),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert "started the LADO server" not in done.stdout
    assert server_run.running()["pid"] == pid
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_hook_starts_a_stopped_server(repo):
    _workers(repo, "w1")
    server_run.stop()  # nothing keeps it down
    agent_helpers.release(SESSION, "w1", 1)
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle from its turn's end")
    wait_for(server_run.running, "the started server's server.json")
    assert f"started by hook:{SESSION}/w1" in server_log()
    assert not given_up("w1")
    assert notices("w1") == []  # nothing waited in its queue
    assert any(f"{SESSION}/w1: started lado server" in line for line in hooks_log())
    runtime.stop_session(SESSION)


def _agent_api_lines(agent: str) -> list[str]:
    return [line for line in hooks_log() if f"{SESSION}/{agent}: agent-api" in line]


def _applied(agent: str) -> bool:
    return not agent_queue.waiting(base.queue_path(state.get_agent(SESSION, agent)))


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_notification_that_starts_the_server_gives_no_notice(repo):
    """A notification finds no server and starts it: it waits for it within its 2 s and is
    answered live; a start slower than that queues the event as a server starting, never
    as an outage."""
    _workers(repo, "w1")
    server_run.stop()  # nothing keeps it down
    hook = agent_helpers.notification(SESSION, "w1", base.TURN_END, HOOK)
    assert hook.wait(timeout=30) == 0
    assert any(f"{SESSION}/w1: started lado server" in line for line in hooks_log())
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle from its turn's end")
    wait_for(lambda: _applied("w1"), "w1's queue applied")
    time.sleep(agent_socket.CHECK_EVERY + 0.5)  # a notice follows its batch
    assert notices("w1") == []
    # Answered live as a rule; queued only by a start slower than the hook's 2 s.
    assert all(line.endswith("; queued (starting)") for line in _agent_api_lines("w1"))
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_notification_waits_within_its_budget_for_a_server_starting(repo):
    """Nothing listens for a second while the server's lock is held, as while a server
    another process started comes up (its socket moved aside here): the notification tries
    again within its 2 s and is answered live."""
    _workers(repo, "w1")
    address = os.environ[agent_client.ADDRESS_VARIABLE]
    aside = f"{address}.aside"
    os.rename(address, aside)
    try:
        hook = agent_helpers.notification(SESSION, "w1", base.TURN_END, HOOK)
        time.sleep(1)
    finally:
        if os.path.exists(address):  # the server's check made it again meanwhile
            os.unlink(aside)
        else:
            os.rename(aside, address)
    assert hook.wait(timeout=30) == 0
    assert _agent_api_lines("w1") == []  # answered live: nothing queued
    assert status("w1") == state.IDLE
    time.sleep(agent_socket.CHECK_EVERY + 0.5)
    assert notices("w1") == []
    runtime.stop_session(SESSION)


class _Front:
    """An agent's `lado mcp` as the fake agent starts it (it knows the fake CLIs and their
    server), in a session of its own as a CLI's child: its answers read in a thread."""

    def __init__(self, agent: str):
        me = state.get_agent(SESSION, agent)
        server = base.mcp_server(me)
        token = agent_token.mint(SESSION, agent, me.instance)
        self.process = subprocess.Popen(
            fake_provider.lado_command("mcp"),
            env={**os.environ, agent_token.VARIABLE: token, **server.env},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            start_new_session=True,
        )
        self.answers: queue.Queue = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        for message in (
            {"id": 1, "method": "initialize", "params": INITIALIZE},
            {"method": "notifications/initialized"},
            {"id": 2, "method": "tools/list", "params": {}},
        ):
            self.process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        self.process.stdin.flush()

    def _read(self):
        for line in self.process.stdout:
            self.answers.put(json.loads(line))

    def tools(self, timeout: float) -> list[str]:
        """The names of the tools it listed within `timeout` seconds of now."""
        deadline = time.monotonic() + timeout
        while True:
            answer = self.answers.get(timeout=max(0.0, deadline - time.monotonic()))
            if answer.get("id") == 2:
                return [tool["name"] for tool in answer["result"]["tools"]]

    def kill_tree(self) -> None:
        """Kill it and every process below it by their parent links, as a CLI ending its MCP
        server's process tree would, and reap it."""
        for pid in [self.process.pid, *_descendants(self.process.pid)]:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
        self.process.wait(timeout=10)


INITIALIZE = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "test", "version": "1"},
}


def _descendants(pid: int) -> list[int]:
    """The pids below `pid` by their parent links (`ps`)."""
    listed = subprocess.run(
        ["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True, check=True
    ).stdout.split()
    parents = dict(zip(map(int, listed[0::2]), map(int, listed[1::2]), strict=True))
    found, todo = [], [pid]
    while todo:
        above = todo.pop()
        below = [child for child, parent in parents.items() if parent == above]
        found += below
        todo += below
    return found


@pytest.fixture
def fronts():
    """The `lado mcp` processes a test starts, killed after it."""
    started: list[_Front] = []
    yield started
    for front in started:
        if front.process.poll() is None:
            front.process.kill()
            front.process.wait(timeout=10)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_server_an_agent_s_lado_mcp_started_outlives_that_process_tree(repo, fronts):
    _workers(repo, "w1")
    server_run.stop()  # nothing keeps it down
    front = _Front("supervisor")
    fronts.append(front)
    assert "send_message" in front.tools(timeout=30)
    info = wait_for(server_run.running, "the started server's server.json")
    assert f"started by mcp:{SESSION}/supervisor" in server_log()
    assert info["pid"] not in [front.process.pid, *_descendants(front.process.pid)]
    front.kill_tree()
    agent_helpers.release(SESSION, "w1", 1)  # its turn's end needs the server's answer
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle from its turn's end")
    assert server_run.running()["pid"] == info["pid"]
    assert not given_up("w1")
    assert not any(f"{SESSION}/w1: started lado server" in line for line in hooks_log())
    runtime.stop_session(SESSION)


def _came_up() -> int:
    """The pid of the started server once it has come up: its server.json written and
    the throttle of its start ended, as it does once it serves (lado.server_start.up)."""
    info = wait_for(server_run.running, "the started server's server.json")
    wait_for(lambda: not (state.home() / "server-start").exists(), "the started server serves")
    return info["pid"]


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_server_killed_seconds_after_its_start_is_started_again_by_the_next_hook(repo):
    """A server that came up and died within the 10 s after its start: the next hook that
    finds nothing listening starts another at once, not when those 10 s are over."""
    _workers(repo, "w1", "w2")
    server_run.stop()  # nothing keeps it down
    began = time.monotonic()
    agent_helpers.release(SESSION, "w1", 1)
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle from its turn's end")
    first = _came_up()
    os.kill(first, signal.SIGKILL)
    killed = time.monotonic()
    assert killed - began < 8, "the kill came too late to show the throttle"
    agent_helpers.release(SESSION, "w2", 1)
    wait_for(
        lambda: (server_run.running() or {}).get("pid") not in (None, first),
        "a server started again soon after the kill",
        timeout=5,
    )
    wait_for(lambda: status("w2") == state.IDLE, "w2 idle from its turn's end")
    assert f"started by hook:{SESSION}/w2" in server_log()
    assert not given_up("w2")
    assert notices("w2") == []
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_lado_mcp_after_a_server_killed_seconds_after_its_start_gets_its_tools(repo, fronts):
    _workers(repo, "w1")
    server_run.stop()  # nothing keeps it down
    began = time.monotonic()
    agent_helpers.release(SESSION, "w1", 1)
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle from its turn's end")
    first = _came_up()
    os.kill(first, signal.SIGKILL)
    assert time.monotonic() - began < 8, "the kill came too late to show the throttle"
    front = _Front("supervisor")
    fronts.append(front)
    assert "send_message" in front.tools(timeout=agent_client.MCP_RETRY_FOR)
    assert f"started by mcp:{SESSION}/supervisor" in server_log()
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_two_hooks_start_one_server(repo, lado_home):
    _workers(repo, "w1", "w2")
    server_run.stop()
    agent_helpers.release(SESSION, "w1", 1)
    agent_helpers.release(SESSION, "w2", 1)
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle from its turn's end")
    wait_for(lambda: status("w2") == state.IDLE, "w2 idle from its turn's end")
    # Its socket answers a moment before it writes server.json.
    info = wait_for(server_run.running, "the started server's server.json")
    if leftovers.readable():
        wait_for(lambda: len(servers(lado_home)) == 1, "one lado server of the home")
        assert [p.pid for p in servers(lado_home)] == [info["pid"]]
    assert not given_up("w1") and not given_up("w2")
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_an_agents_stop_starts_no_server(repo, lado_home, monkeypatch):
    """`lado stop` with the server down (killed, or stopped): the agents' stop hooks queue
    their events and start nothing, so the stop leaves no server behind."""
    monkeypatch.setenv("FAKE_AGENT_HANGUP_HOOK", "1")  # killed, it ends with its hook
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    server_run.stop()  # nothing keeps it down
    runtime.stop_session(SESSION)
    ended = f"{base.SESSION_END} {SESSION}/supervisor: agent-api"
    wait_for(
        lambda: any(ended in line and "unreachable" in line for line in hooks_log()),
        "the supervisor's stop hook done",
    )
    time.sleep(1)  # a server it started would be up by now
    assert not any("started lado server" in line for line in hooks_log())
    assert server_run.running() is None
    assert not (state.home() / "server-start").exists()
    if leftovers.readable():
        assert servers(lado_home) == []


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
@pytest.mark.own_server
def test_a_hook_after_a_real_cli_test_s_server_went_down_starts_none(repo, lado_home):
    """The smoke and live tests' `server_mode` (tests/real_clis.py) takes its server down at
    its teardown and holds the lock to the end of the leftover sweep: a dying agent's hook
    that comes meanwhile queues its event and starts no server (LAD-385)."""
    process = subprocess.Popen(
        fake_provider.lado_command("server", "--port", "0"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    server_run.wait_ready()
    _workers(repo, "w1")
    lock = real_clis.down_to_the_sweep(process)
    try:
        assert process.returncode is not None  # the fixture's own server, reaped
        agent_helpers.release(SESSION, "w1", 1)  # its turn's end needs the server's answer
        wait_for(lambda: given_up("w1"), "w1's turn-end hook gave up", timeout=30)
        [line] = [line for line in hooks_log() if f"{SESSION}/w1: agent-api" in line]
        # The server's lock alone held, as by a server starting (lado.server_start.starting).
        assert line.endswith("; queued (starting)")
        assert server_run.running() is None
        if leftovers.readable():
            assert servers(lado_home) == []
    finally:
        lock.close()
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_message_typed_while_the_server_was_down_is_confirmed_once(repo):
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    runtime.spawn_worker(SESSION, "lines 1", name="w1")
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle after its task")
    server_run.stop()
    runtime.send_message(SESSION, "supervisor", "w1", "send supervisor pong")
    # w1's prompt-submit hook finds no server and starts it; the receipt is live.
    wait_for(
        lambda: [m.state for m in messages("send supervisor pong")] == [state.DELIVERED],
        "the message confirmed",
    )
    wait_for(server_run.running, "the started server's server.json")
    wait_for(
        lambda: (
            agent_helpers.settled(SESSION, "w1") and agent_helpers.settled(SESSION, "supervisor")
        ),
        "both idle, their messages taken",
    )
    # Past the hold after the server's start and the retry delays: nothing typed again.
    time.sleep(runtime.START_HOLD + 2 * max(runtime.RETRY_DELAYS))
    assert typed("w1", "send supervisor pong") == 1
    assert typed("supervisor", "pong") == 1
    assert [m.state for m in messages("pong")] == [state.DELIVERED]
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_hook_without_lado_home_starts_nothing(repo, tmp_path):
    _workers(repo, "w1")
    w1 = state.get_agent(SESSION, "w1")
    server_run.stop()
    home = tmp_path / "user-home"  # where a LADO_HOME unset would point: ~/.lado
    home.mkdir()
    env = {k: v for k, v in os.environ.items() if k != "LADO_HOME"}
    env.update(
        HOME=str(home),
        LADO_AGENT_TOKEN=agent_token.mint(SESSION, "w1", w1.instance),
        **{agent_queue.VARIABLE: str(base.queue_path(w1))},
    )
    ids = ("--session", SESSION, "--agent", "w1", "--instance", w1.instance)
    hook = interpreter.run_module(
        "lado.hook_entry", base.TURN_END, *ids, "--class", agent_client.NOTIFICATION
    )
    subprocess.run(hook, input="{}", env=env, text=True, timeout=30, check=True)
    assert server_run.running() is None
    assert not (home / ".lado" / "server.json").exists()
    assert not (home / ".lado" / "server-start").exists()
    assert list(base.queue_path(w1).iterdir())  # the event waits in the queue
    agent_helpers.release(SESSION, "w1", 1)
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("inprocess", reason="the default mode starts no server")
def test_the_default_mode_starts_no_server(repo):
    _workers(repo, "w1")
    agent_helpers.release(SESSION, "w1", 1)
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle from its turn's end")
    assert server_run.running() is None
    assert not (state.home() / "server-start").exists()
    runtime.stop_session(SESSION)
