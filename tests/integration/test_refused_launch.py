"""A launch whose hooks LADO refuses because LADO's agent key is gone, in both Agent API
modes: its messages fail at once, their senders are told once, the feed gets one notice
with the way out, and nothing is typed into it again (lado.agent_api.mark_refused). A
forged key id and an earlier launch's refusal mark nothing; a restart ends the mark."""

import json
import secrets
import time

import agent_helpers
import pytest

from lado import agent_client, agent_token, runtime, state
from lado.providers import base

pytestmark = pytest.mark.integration

SESSION = "itest"
NOT_BUILT = "the refused mark is not built yet"


def wait_for(check, what: str, timeout: float = agent_helpers.TIMEOUT):
    return agent_helpers.wait_for(check, what, SESSION, timeout)


def status(agent: str) -> str:
    return state.get_agent(SESSION, agent).status


def inputs(agent: str) -> list:
    log = agent_helpers.fake_logs(SESSION, agent) / "inputs.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def typed(agent: str, text: str) -> int:
    """How many inputs of the fake agent had `text`."""
    return sum(text in str(given) for given in inputs(agent))


def messages(summary: str) -> list[state.Message]:
    return [m for m in state.list_messages(SESSION) if m.summary == summary]


def refused_events(agent: str) -> list[state.Event]:
    return [e for e in state.list_events(SESSION) if e.agent == agent and e.kind == "hooks_refused"]


def journaled(agent: str) -> list[dict]:
    """The error journal's lines of token refusals of `agent`."""
    path = state.home() / "errors.jsonl"
    lines = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    return [line for line in lines if line["agent"] == agent and line["where"].endswith(":token")]


def told(about: str) -> list[state.Message]:
    """LADO's notices to the supervisor that a message to `about` was not delivered."""
    return [
        m
        for m in state.list_messages(SESSION)
        if m.sender == state.LADO
        and m.recipient == "supervisor"
        and f" to {about} not delivered" in m.summary
    ]


def remove_keys() -> None:
    for key in agent_token.keys_dir().iterdir():
        key.unlink()


def _idle_worker(repo) -> state.Agent:
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    runtime.spawn_worker(SESSION, "lines 1", name="w1")
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle after its task")
    return state.get_agent(SESSION, "w1")


def hook_call(agent: state.Agent, native: str, instance: str | None = None):
    return agent_client.HookCall(
        native,
        agent.session,
        agent.name,
        instance or agent.instance,
        "{}",
        time.monotonic(),
        time.time(),
        event_id=secrets.token_hex(16),
        kind=agent_client.NEEDS_ANSWER,
    )


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
def test_a_removed_key_fails_the_launchs_messages(repo):
    _idle_worker(repo)
    remove_keys()
    assert runtime.send_message(SESSION, "supervisor", "w1", "ping") == "sent"
    # Its prompt-submit hook is refused: the launch is marked, ping fails at once.
    wait_for(lambda: [m.state for m in messages("ping")] == [state.FAILED], "ping failed")
    [notice] = refused_events("w1")
    assert notice.detail.startswith("LADO refuses w1's hooks: ")
    assert notice.detail.endswith("restart the session: lado stop, then lado start")
    assert status("w1") == state.WAITING
    assert runtime.status_reason(SESSION, "w1") == notice.detail
    wait_for(lambda: told("w1"), "the supervisor told")
    # A message after the mark fails at once and says why.
    said = runtime.send_message(SESSION, "supervisor", "w1", "pong")
    assert said.startswith("not delivered: LADO refuses w1's hooks")
    assert said.endswith("lado stop, then lado start")
    assert [m.state for m in messages("pong")] == [state.FAILED]
    # Nothing more is typed into it, however long; one notice, one journal line.
    time.sleep(sum(runtime.RETRY_DELAYS) + 1)
    assert typed("w1", "ping") == 1
    assert typed("w1", "pong") == 0
    assert len(told("w1")) == 1
    assert len(refused_events("w1")) == 1
    assert len(journaled("w1")) == 1
    runtime.stop_session(SESSION)


@pytest.mark.xfail(strict=True, reason=NOT_BUILT)
def test_a_refused_supervisor_gets_messages_again_after_a_restart(repo):
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    remove_keys()
    runtime.send_message(SESSION, state.HUMAN, "supervisor", "ping")
    wait_for(lambda: refused_events("supervisor"), "the supervisor's launch marked")
    assert [m.state for m in messages("ping")] == [state.FAILED]
    runtime.stop_session(SESSION)
    # The way out: lado stop, then lado start; the start makes a new key.
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle again")
    assert runtime.status_reason(SESSION, "supervisor") is None
    runtime.send_message(SESSION, state.HUMAN, "supervisor", "pong")
    wait_for(lambda: [m.state for m in messages("pong")] == [state.DELIVERED], "pong delivered")
    assert len(refused_events("supervisor")) == 1
    runtime.stop_session(SESSION)


def test_a_forged_key_id_marks_nothing(repo):
    w1 = _idle_worker(repo)
    real = agent_token.mint(SESSION, "w1", w1.instance)
    version, key_id, payload, mac = real.split(".")
    invented = next(k for k in ("0" * 16, "1" * 16) if k != key_id)
    forged = ".".join((version, invented, payload, mac))
    assert agent_client.hook_event(forged, hook_call(w1, base.TURN_END)) is None
    runtime.send_message(SESSION, "supervisor", "w1", "ping")
    wait_for(lambda: [m.state for m in messages("ping")] == [state.DELIVERED], "ping delivered")
    assert refused_events("w1") == []
    runtime.stop_session(SESSION)


def test_an_earlier_launchs_refusal_marks_nothing(repo):
    w1 = _idle_worker(repo)
    earlier = agent_token.mint(SESSION, "w1", "earlier")
    # The key is gone for this hook of an earlier launch only.
    keys = agent_token.keys_dir()
    aside = keys.with_name("keys-aside")
    keys.rename(aside)
    try:
        assert agent_client.hook_event(earlier, hook_call(w1, base.TURN_END, "earlier")) is None
    finally:
        aside.rename(keys)
    runtime.send_message(SESSION, "supervisor", "w1", "ping")
    wait_for(lambda: [m.state for m in messages("ping")] == [state.DELIVERED], "ping delivered")
    assert refused_events("w1") == []
    runtime.stop_session(SESSION)
