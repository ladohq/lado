"""An agent an older LADO launched in its own process, left running by an upgrade made
outside `lado update`: its launch gave it neither the server's address nor a queue folder,
and the hooks and `lado mcp` it runs are this LADO's. Its hooks end cleanly with one line in
hooks.log, a `lado mcp` its CLI starts anew answers every tool call with the same notice,
and once its session restarts its agents work."""

import json
import os
import subprocess
import sys

import agent_helpers
import fake_provider
import pytest

from lado import agent_client, agent_queue, agent_token, runtime, state
from lado.providers import base

pytestmark = pytest.mark.integration

SESSION = "itest"


def wait_for(check, what: str):
    return agent_helpers.wait_for(check, what, SESSION)


def status(agent: str) -> str:
    return state.get_agent(SESSION, agent).status


def hooks_log() -> list[str]:
    path = state.home() / "hooks.log"
    return path.read_text().splitlines() if path.exists() else []


def older_env(agent: state.Agent) -> dict[str, str]:
    """The environment of `agent` as an older LADO launched it in its own process: its
    token, its names, the old variable, no server's address and no queue folder."""
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in (agent_client.ADDRESS_VARIABLE, agent_queue.VARIABLE)
    }
    env.update(
        {
            agent_client.TOKEN_VARIABLE: agent_token.mint(SESSION, agent.name, agent.instance),
            agent_helpers.OLD_MODE_VARIABLE: agent_helpers.OLD_MODE,
            "LADO_SESSION": SESSION,
            "LADO_AGENT": agent.name,
            "LADO_INSTANCE": agent.instance,
        }
    )
    return env


def session(repo) -> state.Agent:
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    return state.get_agent(SESSION, "supervisor")


@pytest.mark.xfail(strict=True, reason="red until the client has one way")
def test_an_older_launch_s_hooks_end_cleanly_and_its_restarted_session_works(repo):
    supervisor = session(repo)
    before = len(hooks_log())
    queue = base.queue_path(supervisor)
    queued = sorted(queue.rglob("*")) if queue.exists() else []
    for native, kind in (
        (base.TURN_END, agent_client.NEEDS_ANSWER),
        (base.WAITING, agent_client.NOTIFICATION),
    ):
        argv = fake_provider.lado_command("hook", native, "--session", SESSION)
        argv += ["--agent", "supervisor", "--instance", supervisor.instance, "--class", kind]
        done = subprocess.run(
            argv, input=b"{}", capture_output=True, env=older_env(supervisor), timeout=60
        )
        assert (done.returncode, done.stdout) == (0, b""), done.stderr
        assert b"Traceback" not in done.stderr
    notice = agent_client.OLDER_LAUNCH
    assert hooks_log()[before:] == [
        f"{base.TURN_END} {SESSION}/supervisor: {notice}",
        f"{base.WAITING} {SESSION}/supervisor: {notice}",
    ]
    assert (sorted(queue.rglob("*")) if queue.exists() else []) == queued
    # Its session restarted, its agents reach LADO again: a message typed in, a tool called.
    runtime.stop_session(SESSION)
    session(repo)
    runtime.spawn_worker(SESSION, "send supervisor done", name="w1")
    wait_for(
        lambda: any(m.sender == "w1" for m in state.list_messages(SESSION)),
        "w1's message to the supervisor",
    )
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle after its task")
    assert runtime.send_message(SESSION, "supervisor", "w1", "hello") == "sent"
    inputs = agent_helpers.fake_logs(SESSION, "w1") / "inputs.jsonl"
    wait_for(lambda: inputs.exists() and "hello" in inputs.read_text(), "w1 got the message")
    assert not any(notice in line for line in hooks_log()[before + 2 :])
    runtime.stop_session(SESSION)


@pytest.mark.xfail(strict=True, reason="red until the front has one way")
def test_a_new_lado_mcp_of_an_older_launch_answers_its_tools_with_the_notice(repo):
    supervisor = session(repo)
    before = len(hooks_log())
    initialize = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {}},
    }
    call = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": "list_agents", "arguments": {}},
    }
    listed = {"jsonrpc": "2.0", "id": 3, "method": "tools/list"}
    sent = "".join(json.dumps(m) + "\n" for m in (initialize, call, listed)).encode()
    done = subprocess.run(
        [sys.executable, str(fake_provider.LADO), "mcp"],
        input=sent,
        capture_output=True,
        env=older_env(supervisor),
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert b"Traceback" not in done.stderr
    notice = agent_client.OLDER_LAUNCH
    greeted, called, tools = (json.loads(line) for line in done.stdout.splitlines())
    assert greeted["result"]["instructions"] == notice
    assert called["result"] == {"content": [{"type": "text", "text": notice}], "isError": True}
    assert tools["result"] == {"tools": []}
    assert hooks_log()[before:] == [f"mcp {SESSION}/supervisor: {notice}"]
    runtime.stop_session(SESSION)
