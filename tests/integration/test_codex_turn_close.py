"""A Codex agent whose Stop hook ran before Codex closed its turn, end to end with the fake agent:
"fake-codex" reads its journal by Codex's own code (CodexProvider.turn_open), and the test writes
the journal as Codex 0.162.0 does, `task_complete` after the hook (LAD-431)."""

import json
import os
import time

import agent_helpers
import pytest

from lado import runtime, state
from lado.providers import base

pytestmark = pytest.mark.integration

SESSION = "itest"
CLI = "fake-codex"
JOURNAL = "sessions/2026/12/21/rollout-2026-12-21T17-40-00-a.jsonl"


def inputs() -> list[str]:
    log = agent_helpers.fake_logs(SESSION, "supervisor") / "inputs.jsonl"
    return log.read_text().splitlines() if log.exists() else []


def journal(*kinds: str) -> None:
    """Codex's turn events `kinds`, appended to the supervisor's journal."""
    path = base.config_path(state.get_agent(SESSION, "supervisor")) / JOURNAL
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as file:
        for kind in kinds:
            file.write(json.dumps({"type": "event_msg", "payload": {"type": kind}}) + "\n")


def message(summary: str) -> state.Message:
    [found] = [m for m in state.list_messages(SESSION) if m.summary == summary]
    return found


@pytest.fixture
def codex(repo, tmp_path, monkeypatch, fakes_known_to_lado):
    """A session of "fake-codex", logged in, its supervisor idle after its first turn."""
    login = tmp_path / "login"
    login.write_text("logged in")
    monkeypatch.setenv("FAKE_AGENT_LOGIN", str(login))
    runtime.start_session(str(repo), SESSION, None, CLI)
    agent_helpers.wait_for(
        lambda: state.get_agent(SESSION, "supervisor").status == state.IDLE, "idle", SESSION
    )


def test_nothing_is_typed_until_codex_closes_the_turn(codex):
    journal("task_started")  # the Stop hook ran, the turn not closed yet
    before = inputs()
    runtime.send_message(SESSION, "human", "supervisor", "sh true")
    time.sleep(6 * float(os.environ["LADO_LOOP_INTERVAL"]))  # passes of the session loop
    assert inputs() == before
    assert message("sh true").state == state.PENDING
    journal("task_complete")
    agent_helpers.wait_for(
        lambda: message("sh true").state == state.DELIVERED, "the message delivered", SESSION
    )
    assert len([line for line in inputs()[len(before) :] if "sh true" in line]) == 1
