"""The LADO MCP server's start (lado.mcp_stdio): real servers as an agent's CLI starts them,
a first start, which the SDK answers, then one the cache answers until the SDK is up."""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
import slow_mcp

from lado import agent_token, mcp_stdio, state
from lado.providers import base

pytestmark = pytest.mark.integration

INITIALIZE = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "test", "version": "1"},
}


@pytest.fixture
def agents(repo):
    state.add_session(state.Session("s", str(repo), None, provider="claude"))
    for name, role in (("supervisor", "supervisor"), ("w1", "worker")):
        state.add_agent(
            state.Agent("s", name, role, str(repo), None, None, state.IDLE, provider="claude")
        )


def _process(agent: str, token: str | None, command: list[str] | None = None) -> subprocess.Popen:
    """The agent's LADO MCP server as its CLI starts it: the command (else `command`) and the
    environment of its config, the agent's token (None: without) in the CLI's environment."""
    server = base.mcp_server(state.get_agent("s", agent))
    cli_env = {agent_token.VARIABLE: token} if token else {}
    return subprocess.Popen(
        command or server.command,
        env={**os.environ, **cli_env, **server.env},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _start(agent: str, token: str | None = None) -> tuple[list[dict], list[str]]:
    """The answers of the agent's LADO MCP server to a client's start and a tool call, and
    the server's stderr; the server ends with the client's input."""
    process = _process(agent, token)
    messages = [
        {"id": 1, "method": "initialize", "params": INITIALIZE},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/list"},
        {"id": 3, "method": "tools/call", "params": {"name": "list_agents", "arguments": {}}},
    ]
    answers = []
    for message in messages:
        process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        process.stdin.flush()
        if "id" in message:
            answers.append(json.loads(process.stdout.readline()))
    out, err = process.communicate(timeout=60)
    assert (process.returncode, out) == (0, ""), err  # one answer per request
    return answers, err


def _token(agent: str) -> str:
    """The agent's token, as its launch gives it."""
    return agent_token.mint("s", agent, state.get_agent("s", agent).instance)


def _tools(answers: list[dict]) -> set[str]:
    return {tool["name"] for tool in answers[1]["result"]["tools"]}


def _agents_listed(answers: list[dict]) -> list[str]:
    return [a["name"] for a in answers[2]["result"]["structuredContent"]["result"]]


def test_a_warm_start_answers_as_the_cold_one_did(agents, lado_home):
    cold, _ = _start("supervisor", _token("supervisor"))
    assert len(list((lado_home / "mcp-cache").glob("*.json"))) == 1
    warm, _ = _start("supervisor", _token("supervisor"))
    assert warm[:2] == cold[:2]
    assert warm[0]["result"]["instructions"] == mcp_stdio.instructions("s", "supervisor")
    assert "spawn_worker" in _tools(warm)
    assert _agents_listed(warm) == _agents_listed(cold) == ["supervisor", "w1"]
    instance = state.get_agent("s", "supervisor").instance
    ready = [e for e in state.list_events("s") if e.kind == state.MCP_READY]
    assert [e.detail for e in ready] == [instance, instance]  # once a start


def test_a_worker_after_the_supervisor_gets_a_worker_s_tools(agents, lado_home):
    supervisor, _ = _start("supervisor", _token("supervisor"))
    worker, _ = _start("w1", _token("w1"))
    assert worker[0]["result"]["instructions"] == mcp_stdio.instructions("s", "w1")
    assert "spawn_worker" not in _tools(worker)
    assert _tools(supervisor) - _tools(worker) >= {"spawn_worker", "recommend"}
    assert len(list((lado_home / "mcp-cache").glob("*.json"))) == 2
    again, _ = _start("w1", _token("w1"))  # from the worker's own entry
    assert again[:2] == worker[:2]


def _log(home) -> str:
    path = home / "hooks.log"
    return path.read_text() if path.exists() else ""


# An agent's config as the previous release writes it (base.mcp_server: the same command
# and environment), served by this version's lado mcp through the server half.


def test_an_agent_with_its_token_lists_and_calls_the_tools(agents, lado_home):
    for _ in range(2):  # a cold start, then a warm one
        answers, _ = _start("supervisor", _token("supervisor"))
        assert "spawn_worker" in _tools(answers)
        assert _agents_listed(answers) == ["supervisor", "w1"]
    assert "token" not in _log(lado_home)


@pytest.mark.agent_api(
    "inprocess", reason="an agent of an earlier LADO, without a token, which the server refuses"
)
def test_an_agent_launched_before_tokens_lists_and_calls_the_tools(agents, lado_home):
    (lado_home / "agents" / "s" / "w1").mkdir(parents=True)  # its config folder, as launched
    for _ in range(2):
        answers, _ = _start("w1")
        assert "spawn_worker" not in _tools(answers)
        assert _agents_listed(answers) == ["supervisor", "w1"]
    lines = [line for line in _log(lado_home).splitlines() if "token" in line]
    assert lines == [
        "mcp s/w1: no agent token: launched by an earlier LADO, accepted until its next launch"
    ]


@pytest.mark.xfail(
    "config.getoption('agent_api') == 'server'",
    reason="server mode: lado mcp does not check its token against LADO_AGENT",
    strict=True,
)
def test_a_token_of_another_launch_ends_lado_mcp_before_it_answers(agents, lado_home):
    token = _token("w1")
    process = _process("supervisor", token)
    out, err = process.communicate(
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": INITIALIZE})
        + "\n",
        timeout=60,
    )
    assert process.returncode != 0
    assert out == ""
    assert err.strip().endswith("lado mcp: the agent's token is refused: another launch")
    assert token not in out + err + _log(lado_home)
    assert "mcp s/supervisor: agent token refused: another launch" in _log(lado_home)
    assert not [e for e in state.list_events("s") if e.kind == state.MCP_READY]


# A CLI ends its MCP server by closing its input and reads nothing after it; on macOS no
# signal follows (LAD-338), so lado mcp ends by itself, whatever it is doing.


def _send(process: subprocess.Popen, *messages: dict) -> None:
    for message in messages:
        process.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
    process.stdin.flush()


def _close(process: subprocess.Popen) -> tuple[float, str, str]:
    """Close the server's input: how long it took to end, and what it wrote after."""
    closed = time.monotonic()
    out, err = process.communicate(timeout=60)
    return time.monotonic() - closed, out, err


def test_lado_mcp_ends_when_its_input_is_closed_during_its_start(agents, lado_home):
    _start("supervisor", _token("supervisor"))  # the cache: the SDK loads after the handshake
    process = _process("supervisor", _token("supervisor"))
    _send(process, {"id": 1, "method": "initialize", "params": INITIALIZE})
    assert json.loads(process.stdout.readline())["id"] == 1
    took, out, err = _close(process)
    assert (process.returncode, out) == (0, ""), err
    assert took < 2


def test_lado_mcp_ends_when_its_input_is_closed_during_a_tool_call(agents, lado_home):
    command = [sys.executable, str(Path(slow_mcp.__file__))]
    process = _process("supervisor", _token("supervisor"), command)
    _send(
        process,
        {"id": 1, "method": "initialize", "params": INITIALIZE},
        {"method": "notifications/initialized"},
        {"id": 2, "method": "tools/call", "params": {"name": "list_agents", "arguments": {}}},
    )
    assert json.loads(process.stdout.readline())["id"] == 1
    while (line := process.stderr.readline()) and slow_mcp.HELD not in line:
        pass
    assert line, "the call never began"
    took, out, err = _close(process)
    assert (process.returncode, out) == (0, ""), err  # the call got no answer
    assert took < 2
