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

from lado import agent_client, agent_env, agent_token, mcp_stdio, state, tmux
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


def _process(
    agent: str,
    token: str | None,
    command: list[str] | None = None,
    env: dict | None = None,
    imports: bool = False,
) -> subprocess.Popen:
    """The agent's LADO MCP server as its CLI starts it: the command (else `command`) and the
    environment of its config (with `env` over it), the agent's token (None: without) in the
    CLI's environment. `imports`: each module it imports is named on its stderr (`_sdk`)."""
    server = base.mcp_server(state.get_agent("s", agent))
    cli_env = {agent_token.VARIABLE: token} if token else {}
    command = command or server.command
    if imports:
        command = [command[0], "-X", "importtime", *command[1:]]
    return subprocess.Popen(
        command,
        env={**os.environ, **cli_env, **server.env, **(env or {})},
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


@pytest.mark.agent_api("inprocess", reason="the answer cache is the default mode's")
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


@pytest.mark.agent_api("inprocess", reason="the answer cache is the default mode's")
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


def test_a_client_that_stopped_reading_does_not_hold_lado_mcp(agents, lado_home):
    """The client asks and reads nothing until the answers fill the pipe to it, then closes
    the input of lado mcp, whose write to it never ends."""
    process = _process("supervisor", _token("supervisor"))
    _send(process, {"id": 1, "method": "initialize", "params": INITIALIZE})
    _send(process, {"method": "notifications/initialized"})
    _send(process, *({"id": n, "method": "tools/list"} for n in range(2, 60)))
    time.sleep(1)  # the answers fill the pipe meanwhile
    closed = time.monotonic()
    process.stdin.close()
    try:
        code = process.wait(timeout=10)
    finally:
        process.kill()
        process.wait()
        process.stdout.close()  # unread: communicate() fails on the closed input before 3.13
        process.stderr.close()
    assert code == 0
    assert time.monotonic() - closed < 2


# In `server` mode lado mcp sends each request of the protocol's housekeeping to the
# server, whose SDK answers it; it loads the SDK only for a tool call, and keeps no cache.

SERVER_MODE = "the server's answers are server mode's"
META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
    "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"},
}
HANDSHAKE = [
    {"id": 1, "method": "initialize", "params": INITIALIZE},
    {"method": "notifications/initialized"},
    {"id": 2, "method": "tools/list"},
    {"id": 3, "method": "ping"},
    {"id": 4, "method": "prompts/list"},
    {"id": 5, "method": "resources/list"},
    {"id": 6, "method": "resources/templates/list"},
    {"id": 7, "method": "tools/list"},
]
MODERN = [
    {"id": 1, "method": "server/discover", "params": {"_meta": META}},
    {"id": 2, "method": "subscriptions/listen", "params": {"_meta": META, "notifications": {}}},
    {"id": 3, "method": "tools/list", "params": {"_meta": META}},
    {"id": 4, "method": "prompts/list", "params": {"_meta": META}},
    {"id": 5, "method": "resources/list", "params": {"_meta": META}},
    {"id": 6, "method": "resources/templates/list", "params": {"_meta": META}},
    {"id": 7, "method": "tools/list", "params": {"_meta": META}},
]
CALL = {"name": "list_agents", "arguments": {}}
SDK = ("mcp", "mcp_types", "pydantic", "pydantic_core", "anyio", "lado.mcp_server")


def _sdk(stderr: str) -> set[str]:
    """The SDK's modules among those `-X importtime` named."""
    names = set()
    for line in stderr.splitlines():
        if line.startswith("import time:") and line.count("|") == 2:
            names.add(line.rsplit("|", 1)[1].strip())
    return {n for n in names if n in SDK or n.startswith(tuple(f"{p}." for p in SDK))}


def _answers(agent: str, messages: list[dict], count: int, **process) -> tuple[list, str]:
    """`count` lines of the agent's lado mcp to `messages`, and its stderr after the end of
    its input; nothing more comes."""
    started = _process(agent, _token(agent), **process)
    _send(started, *messages)
    lines = [json.loads(started.stdout.readline()) for _ in range(count)]
    out, err = started.communicate(timeout=60)
    assert (started.returncode, out) == (0, ""), err
    return lines, err


def _default_mode() -> dict:
    return {agent_client.MODE_VARIABLE: agent_client.INPROCESS}


@pytest.mark.agent_api("server", reason=SERVER_MODE)
@pytest.mark.parametrize("messages", [HANDSHAKE, MODERN], ids=["handshake", "2026-07-28"])
def test_the_housekeeping_is_the_server_s_with_no_sdk_and_no_cache(agents, lado_home, messages):
    answers, err = _answers("supervisor", messages, 7, imports=True)
    assert _sdk(err) == set()
    assert not (lado_home / "mcp-cache").exists()
    instance = state.get_agent("s", "supervisor").instance
    ready = [e.detail for e in state.list_events("s") if e.kind == state.MCP_READY]
    assert ready == [instance]  # once, of two listings
    default, _ = _answers("supervisor", messages, 7, env=_default_mode())
    assert answers == default
    tools = next(a for a in answers if a.get("id") == messages[-1]["id"])
    assert "spawn_worker" in {t["name"] for t in tools["result"]["tools"]}


@pytest.mark.agent_api("server", reason=SERVER_MODE)
def test_a_2026_client_s_listen_is_acknowledged_and_held(agents):
    answers, _ = _answers("supervisor", MODERN[:3], 3)
    assert answers[0]["id"] == 1 and "supportedVersions" in answers[0]["result"]
    assert answers[1]["method"] == "notifications/subscriptions/acknowledged"
    assert "id" not in answers[1]
    assert answers[2]["id"] == 3  # nothing else answers the listen


def _with_call(era: str, call: dict) -> list[dict]:
    if era == "handshake":
        return [*HANDSHAKE[:3], {"id": 8, "method": "tools/call", "params": call}]
    return [
        MODERN[0],
        MODERN[2],
        {"id": 8, "method": "tools/call", "params": {**call, "_meta": META}},
    ]


@pytest.mark.agent_api("server", reason=SERVER_MODE)
@pytest.mark.parametrize("era", ["handshake", "2026-07-28"])
def test_a_call_of_a_simple_tool_is_the_server_s_with_no_sdk(agents, lado_home, era):
    messages = _with_call(era, CALL)
    answers, err = _answers("w1", messages, 3, imports=True)
    assert _sdk(err) == set()
    assert [a["id"] for a in answers] == [m["id"] for m in messages if "id" in m]  # one each
    assert answers[0]["result"]["instructions"] == mcp_stdio.instructions("s", "w1")
    assert "spawn_worker" not in {t["name"] for t in answers[1]["result"]["tools"]}
    assert _agents_listed(answers) == ["supervisor", "w1"]
    assert not (lado_home / "mcp-cache").exists()
    default, _ = _answers("w1", messages, 3, env=_default_mode())
    assert answers == default


@pytest.mark.agent_api("server", reason=SERVER_MODE)
@pytest.mark.parametrize("era", ["handshake", "2026-07-28"])
def test_start_session_is_the_server_s_with_no_sdk_and_the_default_mode_s_answer(
    agents, lado_home, era
):
    # The last tool once made in the front. No such question: the call changes nothing. It
    # acts for the session, so the session has the record a start of this LADO gives it.
    record = {agent_env.SOURCE_VAR: agent_env.INHERIT, tmux.VARIABLE: tmux.socket()}
    with state.connect() as db:
        db.execute("UPDATE sessions SET environment = ? WHERE name = 's'", (json.dumps(record),))
    start = {"name": "start_session", "arguments": {"name": "x", "question": 999999}}
    messages = _with_call(era, start)
    answers, err = _answers("supervisor", messages, 3, imports=True)
    assert _sdk(err) == set()
    assert [a["id"] for a in answers] == [m["id"] for m in messages if "id" in m]  # one each
    assert answers[2]["result"]["isError"] is True, answers[2]
    assert "no question #999999" in answers[2]["result"]["content"][0]["text"]
    assert not (lado_home / "mcp-cache").exists()
    default, _ = _answers("supervisor", messages, 3, env=_default_mode())
    assert answers[2] == default[2]


@pytest.mark.agent_api("server", reason="no server is server mode's")
def test_no_server_at_the_start_ends_lado_mcp_within_11_s(agents, server_down):
    server_down()
    process = _process("supervisor", _token("supervisor"))
    began = time.monotonic()
    out, err = process.communicate(
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": INITIALIZE})
        + "\n",
        timeout=30,
    )
    assert time.monotonic() - began < 11
    assert process.returncode != 0
    assert out == ""
    assert err.strip().endswith("lado mcp: LADO server is unreachable")
