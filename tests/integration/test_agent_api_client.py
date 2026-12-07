"""The Agent API's client as processes: with LADO_AGENT_API=server the fake agent's hooks and
its `lado mcp` reach a real `lado server` (that knows the fake providers) over the socket,
a client's error reaches the server's journal, a stopped server costs a hook no more than its
budget; and a hook of the previous argv still works in the suite's mode."""

import json
import os
import subprocess
import sys
import time

import agent_helpers
import fake_provider
import pytest
from test_server_launch_process import server  # noqa: F401 (a fixture)

from lado import agent_client, agent_token, runtime, state
from lado.providers import base
from lado.server import agent_socket
from lado.server import run as server_run

pytestmark = pytest.mark.integration

SESSION = "itest"


def wait_for(check, what: str, timeout: float = agent_helpers.TIMEOUT):
    return agent_helpers.wait_for(check, what, SESSION, timeout)


def status(agent: str) -> str:
    return state.get_agent(SESSION, agent).status


def inputs(agent: str) -> list:
    log = agent_helpers.fake_logs(SESSION, agent) / "inputs.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def hooks_log() -> list[str]:
    path = state.home() / "hooks.log"
    return path.read_text().splitlines() if path.exists() else []


def fake_config(agent: str) -> dict:
    """The fake agent's config of its launch: its hooks, and its MCP servers with their
    environment, which has LADO's variables of the launch (lado.providers.base.mcp_server)."""
    return json.loads((state.home() / "agents" / SESSION / agent / "fake.json").read_text())


@pytest.fixture
def server_mode(monkeypatch):
    monkeypatch.setenv(agent_client.MODE_VARIABLE, agent_client.SERVER)


@pytest.mark.usefixtures("server_mode", "server")
def test_in_server_mode_the_hooks_and_lado_mcp_go_through_the_server_s_socket(repo, server_down):
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    address = str(agent_socket.socket_path(state.home(), os.getuid()))
    env = fake_config("supervisor")["mcp"]["lado"]["env"]
    assert env[agent_client.MODE_VARIABLE] == "server"
    assert env[agent_client.ADDRESS_VARIABLE] == address == server_run.running()["agent_api"]
    # The worker's lado mcp asked the server for its tools and recorded its listing there.
    worker = runtime.spawn_worker(SESSION, "send supervisor done", name="w1")
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle after its task")
    ready = [e for e in state.list_events(SESSION) if e.kind == state.MCP_READY]
    assert (("w1", worker.instance)) in [(e.agent, e.detail) for e in ready]
    # A message to the idle worker: typed in, its turn's hooks reach the server.
    assert runtime.send_message(SESSION, "supervisor", "w1", "hello") == "sent"
    wait_for(lambda: any("hello" in str(text) for text in inputs("w1")), "w1 got the message")
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle again")
    assert [line for line in hooks_log() if "agent-api" in line] == []
    # Without the server the next hook finds no one: through the socket, not this process.
    server_down()
    assert runtime.send_message(SESSION, "supervisor", "w1", "again") == "sent"
    wait_for(
        lambda: any("w1: agent-api /hook/event: unreachable" in line for line in hooks_log()),
        "w1's hook to find no server",
        timeout=agent_helpers.TIMEOUT + agent_client.RETRY_FOR,
    )
    runtime.stop_session(SESSION)


def _hook(agent: state.Agent, native: str, kind: str, limit: str | None, stdin: bytes = b"{}"):
    """A hook process of `agent` as hook_argv writes it, with the fake providers known: the
    seconds it took and its result."""
    argv = [sys.executable, str(fake_provider.LADO), "hook", native, "--session", SESSION]
    argv += ["--agent", agent.name, "--instance", agent.instance, "--class", kind]
    argv += ["--limit", limit] if limit else []
    env = {
        **os.environ,
        agent_client.TOKEN_VARIABLE: agent_token.mint(SESSION, agent.name, agent.instance),
        agent_client.ADDRESS_VARIABLE: str(agent_socket.socket_path(state.home(), os.getuid())),
        "PYTHONIOENCODING": "utf-8:strict",  # stdin not UTF-8 fails its read
    }
    began = time.monotonic()
    done = subprocess.run(argv, input=stdin, capture_output=True, env=env)
    return time.monotonic() - began, done


def _session(repo) -> state.Agent:
    """A session of the fake agent in the suite's mode, its supervisor idle, then stopped
    from typing (its window stays): the hooks the test runs are its own."""
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    return state.get_agent(SESSION, "supervisor")


@pytest.mark.usefixtures("server")
def test_a_client_s_unexpected_error_reaches_the_server_s_journal(repo, monkeypatch):
    supervisor = _session(repo)
    monkeypatch.setenv(agent_client.MODE_VARIABLE, agent_client.SERVER)
    took, done = _hook(supervisor, base.TURN_END, "needs_answer", None, stdin=b"\xff\xfe")
    assert (done.returncode, done.stdout) == (0, b""), done.stderr
    path = state.home() / "errors.jsonl"
    lines = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    [line] = [line for line in lines if line.get("client_lado")]
    assert (line["where"], line["type"]) == (f"hook:{base.TURN_END}", "UnicodeDecodeError")
    assert (line["session"], line["agent"]) == (SESSION, "supervisor")
    assert "lado/hook_entry.py:main" in " ".join(line["stack"])
    runtime.stop_session(SESSION)


def test_with_the_server_stopped_a_hook_ends_within_its_budget(repo, monkeypatch, server_down):
    supervisor = _session(repo)
    monkeypatch.setenv(agent_client.MODE_VARIABLE, agent_client.SERVER)
    server_down()  # the test's server in `server` mode, kept down
    assert server_run.running() is None
    took, done = _hook(supervisor, base.WAITING, "notification", None)
    assert (done.returncode, done.stdout) == (0, b"")
    assert took < 2 + 1  # one attempt, and Python's start
    # A short limit: 3 s less the reserves (1.5 s) is all its attempts may take.
    took, done = _hook(supervisor, base.TURN_END, "needs_answer", "3")
    assert (done.returncode, done.stdout) == (0, b"")
    assert took < 1.5 + 1
    lines = [line for line in hooks_log() if "agent-api /hook/event" in line]
    assert len(lines) == 2
    assert all(line.endswith("not queued: no queue folder") for line in lines)
    assert state.get_agent(SESSION, "supervisor").status == state.IDLE  # nothing changed
    runtime.stop_session(SESSION)


def test_a_hook_of_the_previous_argv_hands_over_the_queue(repo, monkeypatch):
    """An agent launched by an earlier LADO: `lado hook <event>` through lado.cli, without
    --class; the suite's mode."""
    monkeypatch.setattr(fake_provider.FakeProvider, "previous_argv", True)
    _session(repo)
    config = json.loads(
        (state.home() / "agents" / SESSION / "supervisor" / "fake.json").read_text()
    )
    stop = config["hooks"][base.TURN_END]
    assert stop[2:4] == ["hook", base.TURN_END] and "--class" not in stop
    assert runtime.send_message(SESSION, "human", "supervisor", "hello") == "sent"
    wait_for(
        lambda: (
            [m.state for m in state.list_messages(SESSION) if m.sender == "human"]
            == [state.DELIVERED]
        ),
        "the message delivered",
    )
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    assert any(str(text).startswith("[from human] hello") for text in inputs("supervisor"))
    runtime.stop_session(SESSION)
