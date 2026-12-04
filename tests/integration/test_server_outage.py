"""`lado server` unreachable from an agent's hooks (`server` mode): what a hook learned
waits in its launch's queue on disk (lado.agent_queue) and is applied once when the server
reads it, at its start or in its 2 s pass; the feed gets one notice per agent and outage."""

import json
import os
import time

import agent_helpers
import pytest

from lado import agent_client, runtime, state
from lado.server import run as server_run

pytestmark = pytest.mark.integration

SESSION = "itest"
SERVER_ONLY = "the hooks' queue is the server mode's"


def wait_for(check, what: str, timeout: float = agent_helpers.TIMEOUT):
    return agent_helpers.wait_for(check, what, SESSION, timeout)


def status(agent: str) -> str:
    return state.get_agent(SESSION, agent).status


def hooks_log() -> list[str]:
    path = state.home() / "hooks.log"
    return path.read_text().splitlines() if path.exists() else []


def inputs(agent: str) -> list[str]:
    log = agent_helpers.fake_logs(SESSION, agent) / "inputs.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def typed(agent: str, text: str) -> int:
    """How many inputs of the fake agent had `text`."""
    return sum(text in str(given) for given in inputs(agent))


def notices(agent: str) -> list[state.Event]:
    return [
        e for e in state.list_events(SESSION) if e.agent == agent and e.kind == "server_unreachable"
    ]


def given_up(agent: str, route: str = "/hook/event") -> bool:
    """Whether a hook of `agent` gave up on an unreachable server (its hooks.log line)."""
    return any(f"{SESSION}/{agent}: agent-api {route}: unreachable" in line for line in hooks_log())


def _pausing_worker(repo) -> None:
    """A session of the fake agent with a worker w1 busy in its first turn, paused."""
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    runtime.spawn_worker(SESSION, "pause", name="w1")
    wait_for(lambda: agent_helpers.paused(SESSION, "w1", 1), "w1 paused in its turn")
    assert status("w1") == state.BUSY


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
@pytest.mark.xfail(strict=True, reason="the hooks' queue is not built yet")
def test_a_turn_end_lost_while_the_server_was_down_is_applied_once_it_is_back(repo, server_again):
    _pausing_worker(repo)
    server_run.stop()
    # LADO's tools still run in `lado mcp`'s own process: a message sent while the server is
    # down waits for w1's turn's end.
    runtime.send_message(SESSION, "supervisor", "w1", "ping")
    agent_helpers.release(SESSION, "w1", 1)
    # The turn's end finds no server for its budget (10 s) and goes to the queue.
    wait_for(lambda: given_up("w1"), "w1's turn-end hook gave up", timeout=30)
    assert status("w1") == state.BUSY
    assert typed("w1", "ping") == 0
    server_again()
    wait_for(lambda: typed("w1", "ping") == 1, "ping typed into w1's window")
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle after its turn with ping")
    [ping] = [m for m in state.list_messages(SESSION) if m.summary == "ping"]
    assert ping.state == state.DELIVERED
    # Nothing more comes of the queue: no second typing, one notice at most.
    time.sleep(2 * max(runtime.RETRY_DELAYS))
    assert typed("w1", "ping") == 1
    assert len(notices("w1")) <= 1
    assert not any("Traceback" in line for line in hooks_log())
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
@pytest.mark.xfail(strict=True, reason="the hooks' queue is not built yet")
def test_a_queue_is_read_when_the_socket_is_made_again(repo):
    _pausing_worker(repo)
    # A cleaner of temporary files removed the server's socket, and something else is at
    # its path for now: the server's check every 2 s cannot make it again yet.
    address = os.environ[agent_client.ADDRESS_VARIABLE]
    os.unlink(address)
    os.mkdir(address)
    try:
        agent_helpers.release(SESSION, "w1", 1)
        wait_for(lambda: given_up("w1"), "w1's turn-end hook gave up", timeout=30)
        assert status("w1") == state.BUSY
    finally:
        os.rmdir(address)
    # The server's check makes the socket again and reads the queue: no live event of w1.
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle from its queued turn's end")
    assert len(notices("w1")) == 1
    runtime.stop_session(SESSION)
