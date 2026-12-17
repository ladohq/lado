"""`lado server` unreachable from an agent's hooks (`server` mode): what a hook learned
waits in its launch's queue on disk (lado.agent_queue) and is applied once when the server
reads it, at its start or in its 2 s pass; the feed gets one notice per agent and outage."""

import json
import os
import secrets
import sqlite3
import time

import agent_helpers
import fake_provider
import pytest

from lado import agent_client, agent_queue, agent_token, runtime, server_start, state, tmux
from lado.providers import base
from lado.server import agent_socket
from lado.server import run as server_run

pytestmark = pytest.mark.integration

SESSION = "itest"
SERVER_ONLY = "the hooks' queue is the server mode's"
HOOK = fake_provider.lado_command("hook")  # the fake agent's `lado hook`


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
def test_a_turn_end_lost_while_the_server_was_down_is_applied_once_it_is_back(
    repo, server_again, server_down
):
    _pausing_worker(repo)
    server_down()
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
    wait_for(lambda: _applied("w1"), "w1's queue applied")
    # The server ran, its lock held: the hook took it for a server starting, and its event
    # waited a few seconds as such, which the feed does not tell (agent_socket._told).
    [line] = _agent_api_lines("w1")
    assert line.endswith("; queued (starting)")
    time.sleep(agent_socket.CHECK_EVERY + 0.5)  # a notice follows its batch
    assert notices("w1") == []
    runtime.stop_session(SESSION)


def _hook_call(agent: state.Agent, native: str, payload: dict, age: float, kind: str):
    return agent_client.HookCall(
        native,
        agent.session,
        agent.name,
        agent.instance,
        json.dumps(payload),
        time.monotonic() - age,
        time.time() - age,
        event_id=secrets.token_hex(16),
        kind=kind,
    )


def _token(agent: state.Agent) -> str:
    return agent_token.mint(agent.session, agent.name, agent.instance)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_message_typed_during_an_outage_is_confirmed_from_the_queue(
    repo, server_again, server_down
):
    # The suite's first retry delay is shorter than the hook's budget: the hold keeps the
    # session loop from typing the message again before the queue's receipt is read.
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    runtime.spawn_worker(SESSION, "lines 1", name="w1")
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle after its task")
    server_down()
    runtime.send_message(SESSION, "supervisor", "w1", "ping")  # typed into its window now
    wait_for(lambda: typed("w1", "ping") == 1, "ping typed into w1's window")
    # Its prompt-submit hook finds no server for its budget and queues the receipt.
    wait_for(lambda: given_up("w1"), "w1's prompt-submit hook gave up", timeout=30)
    [ping] = [m for m in state.list_messages(SESSION) if m.summary == "ping"]
    assert ping.state == state.SENT
    server_again()
    wait_for(
        lambda: (
            [m.state for m in state.list_messages(SESSION) if m.summary == "ping"]
            == [state.DELIVERED]
        ),
        "ping confirmed from the queue",
    )
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle after its turn with ping")
    assert typed("w1", "ping") == 1
    runtime.stop_session(SESSION)


def _messages(summary: str) -> list[state.Message]:
    return [m for m in state.list_messages(SESSION) if m.summary == summary]


def _idle_worker(repo) -> None:
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    runtime.spawn_worker(SESSION, "lines 1", name="w1")
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle after its task")


HOLD_ONLY = "the hold after the server's start is the server mode's"


@pytest.mark.agent_api("server", reason=HOLD_ONLY)
def test_a_message_taken_while_the_server_was_down_is_not_typed_again(
    repo, server_again, server_down
):
    """The server is back while the receipt's hook still tries: past the first retry delay,
    yet the message is typed once."""
    _idle_worker(repo)
    server_down()
    runtime.send_message(SESSION, "supervisor", "w1", "ping")  # typed into its window now
    wait_for(lambda: typed("w1", "ping") == 1, "ping typed into w1's window")
    # Past the first retry delay while no server runs: nothing is typed again.
    time.sleep(2 * runtime.RETRY_DELAYS[0])
    assert typed("w1", "ping") == 1
    assert not given_up("w1", "/hook/event")  # its hook still tries
    server_again()
    wait_for(lambda: [m.state for m in _messages("ping")] == [state.DELIVERED], "ping confirmed")
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle after its turn with ping")
    time.sleep(runtime.START_HOLD + 2 * max(runtime.RETRY_DELAYS))
    assert typed("w1", "ping") == 1
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("server", reason=HOLD_ONLY)
def test_a_message_sent_while_the_server_is_down_is_typed_once_and_its_answer_is_not_made(
    repo, server_again, server_down
):
    """Sent in this process while the server is down, the message is typed once, its
    receipt waiting in the queue until the server is back. w1's answer is a call of
    send_message through the server: it ends "not made" after 10 s, and nothing is sent."""
    _idle_worker(repo)
    server_down()
    runtime.send_message(SESSION, "supervisor", "w1", "send supervisor pong")
    wait_for(lambda: given_up("w1", "/mcp/call"), "w1's call gave up", timeout=30)
    wait_for(lambda: given_up("w1"), "w1's hook gave up", timeout=30)
    wait_for(
        lambda: agent_client.NOT_MADE in " ".join(tmux.capture(SESSION, "w1").split()),
        "the call's error in w1's window",
    )
    assert typed("w1", "send supervisor pong") == 1
    server_again()
    wait_for(lambda: settled("w1"), "w1 idle, its message taken")
    time.sleep(runtime.START_HOLD + 2 * max(runtime.RETRY_DELAYS))
    assert typed("w1", "send supervisor pong") == 1
    assert [m.state for m in _messages("send supervisor pong")] == [state.DELIVERED]
    assert _messages("pong") == []
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("server", reason=HOLD_ONLY)
def test_no_receipt_after_the_start_hold_types_again(repo, server_again, server_down):
    """w1 reads no input (paused in its turn) while LADO takes it for idle: what is typed is
    never confirmed. Held while the server is down and after its start, then typed again."""
    _pausing_worker(repo)
    state.set_status(SESSION, "w1", state.IDLE)
    server_down()
    runtime.send_message(SESSION, "supervisor", "w1", "ping")
    [ping] = _messages("ping")
    assert (ping.state, ping.attempts) == (state.SENT, 1)
    time.sleep(2 * runtime.RETRY_DELAYS[0])
    [ping] = _messages("ping")
    assert (ping.state, ping.attempts) == (state.SENT, 1)  # held while no server runs
    server_again()
    started = server_run.running()["started"]
    wait_for(lambda: _messages("ping")[0].attempts >= 2, "ping typed again after the hold")
    [ping] = _messages("ping")
    assert ping.sent_at >= started + runtime.START_HOLD + runtime.RETRY_DELAYS[0] - 0.05
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("inprocess", reason="the default mode is not held")
def test_the_default_mode_types_again_with_no_server(repo):
    _pausing_worker(repo)
    state.set_status(SESSION, "w1", state.IDLE)
    assert server_run.running() is None
    runtime.send_message(SESSION, "supervisor", "w1", "ping")
    wait_for(lambda: _messages("ping")[0].attempts >= 2, "ping typed again", timeout=10)
    runtime.stop_session(SESSION)


def settled(agent: str) -> bool:
    return agent_helpers.settled(SESSION, agent)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
@pytest.mark.usefixtures("fakes_known_to_lado")
def test_a_print_confirmed_from_the_queue_is_not_typed_again(
    repo, server_again, monkeypatch, server_down
):
    """A CLI that takes what its turn-end hook printed (fake-printed, as Claude Code): the
    server went down between the hook's answer and its confirmation."""
    monkeypatch.setenv("LADO_HOOK_OUTPUT_WAIT", "2")
    runtime.start_session(str(repo), SESSION, None, "fake-printed")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    runtime.spawn_worker(SESSION, "pause", name="w1")
    wait_for(lambda: agent_helpers.paused(SESSION, "w1", 1), "w1 paused in its turn")
    w1 = state.get_agent(SESSION, "w1")
    runtime.send_message(SESSION, "supervisor", "w1", "ping")
    # w1's turn-end hook, in this process: its answer carries ping, printed by the CLI.
    call = _hook_call(w1, base.TURN_END, {}, 0.0, agent_client.NEEDS_ANSWER)
    answer = agent_client.hook_event(_token(w1), call)
    assert answer is not None and "ping" in answer.output
    server_down()
    monkeypatch.setenv(agent_queue.VARIABLE, str(base.queue_path(w1)))
    agent_client.hook_done(_token(w1), call, answer, None)  # queued
    assert list(base.queue_path(w1).glob("*-printed.json"))
    server_again()

    def ping():
        [found] = [m for m in state.list_messages(SESSION) if m.summary == "ping"]
        return found

    wait_for(lambda: ping().printed_at is not None, "ping marked printed from the queue")
    # Past the wait for an unprinted batch: the session loop leaves it to the CLI.
    time.sleep(2 + 4 * float(os.environ["LADO_LOOP_INTERVAL"]) + 1)
    assert (ping().state, ping().channel, ping().attempts) == (state.SENT, state.HOOK_OUTPUT, 1)
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_late_turn_end_from_the_queue_changes_nothing(repo):
    """A turn end its client queued after the next turn's start reached the server live
    (OpenCode's session.idle, which its CLI does not wait for): dated by its batch, late."""
    _pausing_worker(repo)
    w1 = state.get_agent(SESSION, "w1")
    start = _hook_call(w1, base.PROMPT_SUBMIT, {"prompt": "next"}, 0.0, agent_client.NEEDS_ANSWER)
    assert agent_client.hook_event(_token(w1), start) is None
    runtime.send_message(SESSION, "supervisor", "w1", "queued meanwhile")
    # The previous turn's end, whose hook began 3 s before it was written.
    fields = {"native": base.TURN_END, "payload": "{}", "snapshot": None, "class": None}
    who = (SESSION, "w1", w1.instance)
    os.environ[agent_queue.VARIABLE] = str(base.queue_path(w1))
    try:
        said = agent_client._queue(
            agent_queue.EVENT, _token(w1), who, secrets.token_hex(16), 3.0, fields
        )
    finally:
        del os.environ[agent_queue.VARIABLE]
    assert said == "; queued"
    wait_for(
        lambda: any("from before its latest turn's start" in line for line in hooks_log()),
        "the queued turn end found late",
    )
    assert status("w1") == state.BUSY
    [queued] = [m for m in state.list_messages(SESSION) if m.summary == "queued meanwhile"]
    assert queued.state == state.PENDING
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_full_queue_is_told_in_the_notice(repo, server_again, lado_home, server_down):
    _pausing_worker(repo)
    w1 = state.get_agent(SESSION, "w1")
    server_down()
    # The launch's queue is full: one file of all its bytes.
    with open(base.queue_path(w1) / "0-full.json", "wb") as full:
        full.truncate(agent_queue.QUEUE_MAX)
    agent_helpers.release(SESSION, "w1", 1)
    wait_for(lambda: given_up("w1"), "w1's turn-end hook gave up", timeout=30)
    assert any("not queued: over the queue's caps" in line for line in hooks_log())
    server_again()
    wait_for(lambda: notices("w1"), "the notice of w1's outage")
    [notice] = notices("w1")
    assert notice.detail.startswith(
        "LADO server could not be reached from w1: its hooks tried for "
    )
    assert notice.detail.endswith(
        " 0 of its events waited in its queue; 1 was lost (its queue was full)"
    )
    assert agent_queue.dropped(base.queue_path(w1)) == (0, False)
    runtime.stop_session(SESSION)


def _agent_api_lines(agent: str) -> list[str]:
    return [line for line in hooks_log() if f"{SESSION}/{agent}: agent-api" in line]


def _applied(agent: str) -> bool:
    return not agent_queue.waiting(base.queue_path(state.get_agent(SESSION, agent)))


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_server_that_answered_late_gives_no_notice(repo):
    """The server's database is locked past a notification's 2 s (a busy disk, another
    writer): its event waits in the queue as late, is applied once, and the feed says
    nothing of an outage."""
    _pausing_worker(repo)
    db = sqlite3.connect(state.home() / "lado.db", isolation_level=None)
    try:
        db.execute("BEGIN IMMEDIATE")
        hook = agent_helpers.notification(SESSION, "w1", base.TURN_END, HOOK)
        assert hook.wait(timeout=30) == 0  # its attempt ended while the lock was held
        time.sleep(1)  # 3 s or so from its start
    finally:
        db.execute("ROLLBACK")
        db.close()
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle from its turn's end")
    wait_for(lambda: _applied("w1"), "w1's queue applied")
    time.sleep(agent_socket.CHECK_EVERY + 0.5)  # a notice follows its batch
    assert notices("w1") == []  # the feed's, and `lado log`'s
    [line] = _agent_api_lines("w1")
    assert line.endswith("agent-api /hook/event: no answer within the hook's budget; queued (late)")
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("server", reason=SERVER_ONLY)
def test_a_server_that_could_not_start_gives_the_notice(repo, server_again):
    """Nothing listens and no server can start (a start tried in the last 10 s, the lock
    free): the event waits as unreachable, and the feed tells the outage as before."""
    _pausing_worker(repo)
    server_run.stop()
    server_start.stamp(state.home())
    hook = agent_helpers.notification(SESSION, "w1", base.TURN_END, HOOK)
    assert hook.wait(timeout=30) == 0
    [line] = _agent_api_lines("w1")
    assert line.endswith("agent-api /hook/event: unreachable: no socket at the address; queued")
    assert not any("started lado server" in line for line in hooks_log())
    server_again()
    wait_for(lambda: notices("w1"), "the notice of w1's outage")
    [notice] = notices("w1")
    assert notice.detail.startswith(
        "LADO server could not be reached from w1: its hooks tried for "
    )
    assert notice.detail.endswith(" s, 1 of its events waited in its queue")
    runtime.stop_session(SESSION)


@pytest.mark.agent_api("inprocess", reason="the default mode has no queue")
def test_the_default_mode_has_no_queue(repo):
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    runtime.spawn_worker(SESSION, "lines 1", name="w1")
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle after its task")
    w1 = state.get_agent(SESSION, "w1")
    assert not (base.state_path(w1) / base.QUEUES).exists()
    assert agent_queue.VARIABLE not in base.agent_env(w1)
    runtime.stop_session(SESSION)
