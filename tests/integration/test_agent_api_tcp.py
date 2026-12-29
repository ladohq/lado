"""The Agent API over TCP, as the tests' container backend uses it: the test's `lado server`
(fake_provider.agent_tcp) opens a TCP listener on loopback beside its socket; a hook reaches
it there with the launch's token, a call without a valid token is refused, the listener ends
with the server, and a server started as usual listens on no TCP port but the UI's."""

import http.client
import json
import os
import subprocess
import sys
from pathlib import Path

import agent_helpers
import fake_provider
import pytest

from lado import agent_client, agent_queue, agent_token, runtime, state
from lado.providers import base
from lado.server import run as server_run

pytestmark = pytest.mark.integration

SESSION = "itest"
HOOK = fake_provider.lado_command("hook")  # the fake agent's `lado hook`


def wait_for(check, what: str, timeout: float = agent_helpers.TIMEOUT):
    return agent_helpers.wait_for(check, what, SESSION, timeout)


def status(agent: str) -> str:
    return state.get_agent(SESSION, agent).status


@pytest.fixture
def tcp_env(monkeypatch, tmp_path) -> Path:
    file = tmp_path / "agent-tcp"
    monkeypatch.setenv(fake_provider.AGENT_TCP, "127.0.0.1")
    monkeypatch.setenv(fake_provider.AGENT_TCP_FILE, str(file))
    return file


@pytest.fixture
def tcp(tcp_env, lado_server) -> str:
    """The TCP address of the test's server, started with the listener (marker own_server)."""
    return tcp_env.read_text()


def ask(address: str, headers: dict[str, str]) -> tuple[int, dict]:
    host, _, port = address.removeprefix(agent_client.TCP_SCHEME).rpartition(":")
    connection = http.client.HTTPConnection(host, int(port), timeout=10)
    try:
        body = json.dumps({"native": base.TURN_END, "payload": "{}", "snapshot": None})
        connection.request("POST", "/hook/event", body=body, headers=headers)
        answer = connection.getresponse()
        return answer.status, json.loads(answer.read())
    finally:
        connection.close()


def hook_over(address: str, agent: str, native: str) -> subprocess.Popen:
    """`agent`'s hook of `native` as a notification, its address `address` and no queue:
    an event that does not reach the server there is lost, never applied later."""
    me = state.get_agent(SESSION, agent)
    env = {
        **os.environ,
        agent_client.ADDRESS_VARIABLE: address,
        agent_token.VARIABLE: agent_token.mint(SESSION, agent, me.instance),
    }
    env.pop(agent_queue.VARIABLE, None)
    ids = ("--session", SESSION, "--agent", agent, "--instance", me.instance)
    hook = [*HOOK, native, *ids, "--class", agent_client.NOTIFICATION]
    process = subprocess.Popen(
        hook, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, env=env, text=True
    )
    process.stdin.write("{}")
    process.stdin.close()
    return process


def identity(agent: str) -> dict[str, str]:
    me = state.get_agent(SESSION, agent)
    return dict(
        zip(agent_client.IDENTITY, (SESSION, agent, me.instance), strict=True),
        **{"Lado-Api-Version": "1", "Content-Type": "application/json"},
    )


def hooks_log() -> list[str]:
    path = state.home() / "hooks.log"
    return path.read_text().splitlines() if path.exists() else []


@pytest.mark.own_server
def test_hook_over_tcp(repo, tcp):
    assert tcp.startswith("tcp://127.0.0.1:")
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    hook = hook_over(tcp, "supervisor", base.PROMPT_SUBMIT)
    assert hook.wait(timeout=30) == 0
    wait_for(lambda: status("supervisor") == state.BUSY, "the supervisor busy from TCP")
    assert not [line for line in hooks_log() if "unreachable" in line]
    runtime.stop_session(SESSION)


@pytest.mark.own_server
def test_no_token_refused(repo, tcp):
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    assert ask(tcp, identity("supervisor")) == (401, {"error": "no agent token"})
    assert status("supervisor") == state.IDLE
    runtime.stop_session(SESSION)


@pytest.mark.own_server
def test_wrong_token_refused(repo, tcp):
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    me = state.get_agent(SESSION, "supervisor")
    forged = agent_token.mint(SESSION, "supervisor", me.instance)
    kid, key, text, mac = forged.split(".")
    headers = {**identity("supervisor"), "Authorization": f"Bearer {kid}.{key}.{text}.{mac[::-1]}"}
    assert ask(tcp, headers) == (401, {"error": "bad signature"})
    assert status("supervisor") == state.IDLE
    runtime.stop_session(SESSION)


@pytest.mark.own_server
def test_tcp_listener_stops_with_server(tcp):
    port = int(tcp.rsplit(":", 1)[1])
    server_run.stop()
    with pytest.raises(ConnectionRefusedError):
        http.client.HTTPConnection("127.0.0.1", port, timeout=5).connect()


def listening_tcp_ports(pid: int) -> set[int]:
    """The TCP ports the process `pid` listens on: its sockets' inodes in the kernel's tables
    on Linux, lsof elsewhere."""
    if sys.platform != "linux":
        out = subprocess.run(
            ["lsof", "-a", "-p", str(pid), "-iTCP", "-sTCP:LISTEN", "-Fn", "-P"],
            capture_output=True,
            text=True,
        ).stdout
        return {int(line.rsplit(":", 1)[1]) for line in out.splitlines() if line.startswith("n")}
    inodes = set()
    for fd in Path(f"/proc/{pid}/fd").iterdir():
        target = os.readlink(fd)
        if target.startswith("socket:["):
            inodes.add(target[len("socket:[") : -1])
    ports = set()
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        for line in Path(table).read_text().splitlines()[1:]:
            fields = line.split()
            if fields[3] == "0A" and fields[9] in inodes:  # LISTEN
                ports.add(int(fields[1].rsplit(":", 1)[1], 16))
    return ports


def test_server_opens_no_tcp_by_itself(repo):
    """The test's server as `isolated` starts it, without the test's variable: its only TCP
    port is the UI's, also with a session running."""
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    info = server_run.running()
    assert listening_tcp_ports(info["pid"]) == {info["port"]}
    runtime.stop_session(SESSION)
