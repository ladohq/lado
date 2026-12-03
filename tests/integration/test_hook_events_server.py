"""Hook events through a real `lado server` (that knows the fake providers) and in one
process: a turn's end that reaches LADO after the next turn's start changes nothing."""

import json
import os
import secrets
import time

import agent_helpers
import pytest
from test_server_launch_process import server  # noqa: F401 (a fixture)

from lado import agent_client, agent_token, runtime, state
from lado.providers import base
from lado.server import agent_socket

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
        SESSION,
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
    token = agent_token.mint(SESSION, agent.name, agent.instance)
    return agent_client.hook_event(token, hook_call(agent, native, payload, age))


@pytest.fixture(params=[agent_client.INPROCESS, agent_client.SERVER])
def mode(request, monkeypatch):
    """The mode of the hooks the test runs itself; the server runs in both."""
    request.getfixturevalue("server")
    monkeypatch.setenv(agent_client.MODE_VARIABLE, request.param)
    address = agent_socket.socket_path(state.home(), os.getuid())
    monkeypatch.setenv(agent_client.ADDRESS_VARIABLE, str(address))
    return request.param


def _worker(repo) -> state.Agent:
    """A session of the fake agent in the test's mode with an idle worker w1."""
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    runtime.spawn_worker(SESSION, "lines 1", name="w1")
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle after its task")
    return state.get_agent(SESSION, "w1")


@pytest.mark.xfail(strict=True, reason="a late turn's end makes the agent idle")
def test_a_turn_end_from_before_the_next_turn_start_leaves_the_agent_busy(repo, mode):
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
