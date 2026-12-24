"""Gates in the UI server's API: the session's gates with the notes behind them, and the
human's answer. In process, with FastAPI's test client."""

import json
import os
import subprocess
from pathlib import Path

import agent_helpers
import pytest
from agent_helpers import OLD_MODE_VARIABLE, install_kit, spoil_snapshot
from fastapi.testclient import TestClient

from lado import agent_env, artifacts, runs, runtime, state
from lado.server import app as server_app
from lado.server import auth

PORT = 8123
OWN = "http://testserver"  # the test client's Host
GATES = "/api/sessions/s/gates"

SHIP = """\
name: ship
description: plan, build and ship
start: plan
states:
  plan: {agent: supervisor, do: Plan it., produces: [plan], outcomes: {ready: build}}
  build:
    agent: supervisor
    do: Build it.
    max_visits: 2
    outcomes: {done: check, polish: polish, again: build}
  polish: {agent: supervisor, do: Polish it., produces: [polish], outcomes: {done: check}}
  check:
    gate: approval
    ask: Ship it?
    reads: [plan, polish]
    outcomes: {approved: end, rejected: build}
  end: {end: true}
"""


@pytest.fixture
def client():
    client = TestClient(server_app.create_app(auth.token(), PORT))
    client.cookies.set(auth.cookie_name(PORT), auth.token())
    client.headers["origin"] = OWN
    return client


@pytest.fixture
def kit(repo):
    kit = repo.parent / "kits" / "team"
    (kit / "flows").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: team\nversion: 1.0.0\n")
    (kit / "flows" / "ship.yaml").write_text(SHIP)
    install_kit(kit)
    return kit


def at_gate(session="s"):
    """A run of `session` waiting at gate "check", with the artifact plan and no polish."""
    runs.start(session, "ship", "Add x", name="x")
    artifacts.write(session, "supervisor", "ship/x/plan", content="step 1", summary="the plan")
    runs.advance(session, "supervisor", "ship/x", "ready", "the plan", "step 1\nstep 2")
    runs.advance(session, "supervisor", "ship/x", "done", "built it", "all\ntests pass")
    return state.open_gate(session, "ship/x")


@pytest.fixture
def session(repo, kit, fake_tmux):
    runtime.start_session(str(repo), "s", None, kit_names=["default", "team"], provider="claude")
    return "s"


def test_an_open_gate_comes_with_its_note_and_the_artifacts_it_reads(client, session):
    gate = at_gate()
    answer = client.get(GATES)
    assert answer.status_code == 200
    [listed] = answer.json()
    assert listed["created_at"].endswith("Z")
    del listed["created_at"]
    assert listed == {
        "id": gate.id,
        "run": "ship/x",
        "state": "check",
        "kind": "approval",
        "question": "Ship it?",
        "options": ["approve", "reject"],
        "note": "built it",
        "note_body": "all\ntests pass",
        "attachments": [],
        # By full name only: the UI shows each one's latest record from the feed.
        "reads": ["ship/x/plan", "ship/x/polish"],
        "answer": None,
        "comment": "",
        "answered_by": None,
        "answered_at": None,
        "closed_by_event": None,
        "answer_attachments": [],
        "problem": None,
        # Who reported that note: the tab's tooltip names it.
        "note_by": "supervisor",
        # The lead is asked for its view when the gate opens.
        "recommendation": {
            "state": "asked",
            "text": "",
            "choice": None,
            "disagrees": False,
            "by": "supervisor",
            "at": None,
        },
    }


def test_a_gate_carries_its_recommendation(client, session):
    gate = at_gate()
    runtime.recommend(
        "s", "supervisor", "Reject: **no** test", gate=gate.id, choice="reject", disagrees=True
    )
    [listed] = client.get(GATES).json()
    rec = listed["recommendation"]
    assert rec["at"].endswith("Z")
    del rec["at"]
    # `by`: who reported the note that led to the gate, whom the lead disagrees with.
    assert rec == {
        "state": "given",
        "text": "Reject: **no** test",
        "choice": "reject",
        "disagrees": True,
        "by": "supervisor",
    }


def test_a_gate_never_asked_has_no_recommendation(client, session):
    gate = at_gate()
    with state.connect() as db:
        db.execute("UPDATE gates SET recommendation_state = NULL WHERE id = ?", (gate.id,))
    [listed] = client.get(GATES).json()
    assert listed["recommendation"] is None


def test_a_gate_with_no_note_names_no_author(client, session):
    gate = at_gate()
    with state.connect() as db:
        db.execute("UPDATE gates SET note_id = NULL WHERE id = ?", (gate.id,))
    [listed] = client.get(GATES).json()
    assert listed["note_by"] is None


def test_a_gate_whose_runs_flow_cannot_be_read_comes_without_its_reads(client, session):
    gate = at_gate()
    spoil_snapshot("s", "ship/x")
    answer = client.get(GATES)
    assert answer.status_code == 200
    [listed] = answer.json()
    assert listed["reads"] is None
    assert listed["problem"].startswith('run "ship/x": its flow snapshot is not JSON')
    assert (listed["id"], listed["question"], listed["options"], listed["note"]) == (
        gate.id,
        "Ship it?",
        ["approve", "reject"],
        "built it",
    )


def test_a_closed_gate_has_no_reads_and_an_open_one_not_those_of_its_note(client, session):
    at_gate()
    runs.answer("s", "1", "reject", "polish it")
    runs.advance("s", "supervisor", "ship/x", "polish", "polishing")
    artifacts.write("s", "supervisor", "ship/x/polish", content="shiny")
    runs.advance("s", "supervisor", "ship/x", "done", "polished")
    first, second = client.get(GATES).json()
    assert (first["id"], first["answer"], first["comment"], first["answered_by"]) == (
        1,
        "reject",
        "polish it",
        "human",
    )
    assert first["answered_at"].endswith("Z")
    assert first["reads"] is None
    # The run's move the answer made, by its id: the chat links the comment to it.
    [move] = [e for e in state.list_events("s") if e.detail == "check -rejected-> build"]
    assert first["closed_by_event"] == move.id
    assert second["answer"] is None
    assert second["closed_by_event"] is None
    # polish is attached to the note before the gate: shown there, once.
    assert [a["full_name"] for a in second["attachments"]] == ["ship/x/polish"]
    assert second["reads"] == ["ship/x/plan"]


def test_a_loop_limit_reads_nothing(client, session):
    runs.start("s", "ship", "Add x", name="x")
    artifacts.write("s", "supervisor", "ship/x/plan", content="step 1")
    runs.advance("s", "supervisor", "ship/x", "ready", "the plan")
    runs.advance("s", "supervisor", "ship/x", "again", "once more")
    runs.advance("s", "supervisor", "ship/x", "again", "and again")
    [gate] = client.get(GATES).json()
    assert (gate["kind"], gate["options"], gate["reads"]) == ("loop", ["continue", "cancel"], [])


def test_the_gates_need_the_token_and_a_known_session(client, session):
    at_gate()
    assert client.get("/api/sessions/x/gates").status_code == 404
    client.cookies.clear()
    assert client.get(GATES).status_code == 401


def test_the_human_answers_a_gate_with_a_comment(client, session):
    at_gate()
    answer = client.post(f"{GATES}/1/answer", json={"option": "reject", "comment": "too big"})
    assert answer.status_code == 200
    assert answer.json() == {"result": "gate #1: reject. ship/x: check -> build (→ supervisor)"}
    run = state.get_run("s", "ship/x")
    assert (run.state, run.note) == ("build", "rejected: too big")
    assert state.get_gate(1).answered_by == "human"


def test_a_gates_answer_carries_files_the_feed_shows_under_it(client, session):
    at_gate()
    log = artifacts.upload("s", "server.log", b"boom").full_name
    answer = client.post(
        f"{GATES}/1/answer", json={"option": "reject", "comment": "see log", "artifacts": [log]}
    )
    assert answer.status_code == 200
    [closed] = client.get(GATES).json()
    assert [a["full_name"] for a in closed["answer_attachments"]] == [log]
    assert closed["attachments"] == []  # the note before the gate carried none


def test_a_gates_answer_naming_a_missing_file_is_400_and_leaves_it_open(client, session):
    at_gate()
    answer = client.post(f"{GATES}/1/answer", json={"option": "reject", "artifacts": ["nope.txt"]})
    assert (answer.status_code, answer.json()["detail"]) == (
        400,
        'no artifact "nope.txt" in session s',
    )
    assert state.get_gate(1).answer is None


def test_the_comment_is_optional(client, session):
    at_gate()
    assert client.post(f"{GATES}/1/answer", json={"option": "approve"}).status_code == 200
    assert state.get_gate(1).answer == "approve"


def test_an_answer_the_core_refuses_is_400_with_its_reason(client, session, repo):
    at_gate()
    answer = client.post(f"{GATES}/1/answer", json={"option": "maybe"})
    assert answer.status_code == 400
    assert answer.json()["detail"] == 'no option "maybe" for gate #1; options: approve, reject'
    runtime.start_session(str(repo), "t", None, kit_names=["default", "team"], provider="claude")
    at_gate("t")
    other = client.post(f"{GATES}/2/answer", json={"option": "approve"})
    assert (other.status_code, other.json()["detail"]) == (
        400,
        'gate #2 belongs to session "t", not "s"',
    )
    client.post(f"{GATES}/1/answer", json={"option": "reject"})
    again = client.post(f"{GATES}/1/answer", json={"option": "approve"})
    assert (again.status_code, again.json()["detail"]) == (
        400,
        "gate #1 is closed already: reject by human",
    )
    assert state.get_gate(2).answer is None


# A gate's answer acts for the session (runtime.acting_for_session): when it ends the run,
# the run's git runs on the agents' environment resolved from the session's record.


def _set_record(session: str, record: dict) -> None:
    with state.connect() as db:
        db.execute(
            "UPDATE sessions SET environment = ? WHERE name = ?", (json.dumps(record), session)
        )


def _git_envs(monkeypatch) -> list:
    seen = []
    real = subprocess.run

    def run(command, *args, **kwargs):
        if command[0] == "git":
            seen.append(agent_helpers.lado_git(command, kwargs.get("env")))
        return real(command, *args, **kwargs)

    monkeypatch.setattr(runtime.subprocess, "run", run)
    return seen


def test_an_answer_that_ends_the_run_runs_its_git_on_the_session_s_environment(
    client, session, monkeypatch
):
    at_gate()
    run = state.get_run("s", "ship/x")

    def from_shell():
        return {"PATH": os.environ["PATH"], "HOME": os.environ["HOME"], "FROM_SHELL": "1"}

    monkeypatch.setattr(agent_env, "from_shell", from_shell)
    monkeypatch.setenv("ONLY_IN_SERVER", "1")
    record = {**state.get_session("s").environment, agent_env.SOURCE_VAR: "shell"}
    _set_record("s", record)
    gits = _git_envs(monkeypatch)
    assert client.post(f"{GATES}/1/answer", json={"option": "approve"}).status_code == 200
    assert state.get_run("s", "ship/x").status == state.ENDED
    assert ["branch", "-D", run.branch] in [c for c, _ in gits]
    assert all(env and env["FROM_SHELL"] == "1" for _, env in gits), gits
    assert not [env for _, env in gits if "ONLY_IN_SERVER" in env]


def test_an_answer_that_does_not_end_the_run_resolves_no_environment(client, session, monkeypatch):
    at_gate()

    def from_shell():
        raise AssertionError("no login shell for this answer")

    monkeypatch.setattr(agent_env, "from_shell", from_shell)
    _set_record("s", {**state.get_session("s").environment, agent_env.SOURCE_VAR: "shell"})
    assert client.post(f"{GATES}/1/answer", json={"option": "reject"}).status_code == 200
    assert state.get_run("s", "ship/x").state == "build"


def test_an_answer_that_ends_a_run_of_a_session_from_before_the_record_is_refused(
    client, session, monkeypatch
):
    at_gate()
    run = state.get_run("s", "ship/x")
    _set_record("s", {"LADO_TMUX_SOCKET": "lado", OLD_MODE_VARIABLE: "server"})
    gits = _git_envs(monkeypatch)
    answer = client.post(f"{GATES}/1/answer", json={"option": "approve"})
    assert answer.status_code == 400
    assert answer.json()["detail"] == (
        'session "s" was started by an earlier LADO and has no recorded environment for '
        "a gate's answer; restart it: lado stop s, then lado start"
    )
    assert gits == []
    assert state.get_gate(1).answer is None
    assert state.get_run("s", "ship/x").status == state.WAITING
    assert Path(run.worktree).is_dir()


def test_a_gate_of_a_stopped_session_is_not_answered(client, session):
    at_gate()
    runtime.stop_session("s")
    answer = client.post(f"{GATES}/1/answer", json={"option": "approve"})
    assert answer.status_code == 400
    assert 'session "s" is stopped' in answer.json()["detail"]
    assert state.get_gate(1).answer is None


def test_an_answer_needs_the_servers_own_origin(client, session):
    at_gate()
    client.headers["origin"] = "http://evil.example"
    assert client.post(f"{GATES}/1/answer", json={"option": "approve"}).status_code == 403
    del client.headers["origin"]
    assert client.post(f"{GATES}/1/answer", json={"option": "approve"}).status_code == 403
    client.headers["origin"] = OWN
    client.cookies.clear()
    assert client.post(f"{GATES}/1/answer", json={"option": "approve"}).status_code == 401
    assert state.get_gate(1).answer is None


def test_what_waits_for_the_human_is_one_list_counted_by_each_session(client, session):
    gate = at_gate()
    runtime.ask_human("s", "supervisor", "Ship?", "Tests pass.", ["yes"])
    state.add_agent(state.Agent("s", "w1", "worker", "/w", "b", "task", "idle", provider="claude"))
    state.set_status("s", "w1", state.WAITING)
    answer = client.get("/api/waiting")
    assert answer.status_code == 200
    waits, question, agent = answer.json()
    [asked] = [m for m in state.list_messages("s") if m.kind == state.QUESTION]
    assert (waits["key"], waits["session"], waits["kind"]) == (f"gate:{gate.id}", "s", "gate")
    assert waits["gate"] == client.get(GATES).json()[0]  # the gate as the session has it
    assert waits["since"] == waits["gate"]["created_at"]
    assert (waits["question"], waits["agent"]) == (None, None)
    assert (question["key"], question["kind"]) == (f"question:{asked.id}", "question")
    assert question["question"]["summary"] == "Ship?"
    assert question["since"] == question["question"]["created_at"]
    assert (agent["kind"], agent["agent"]["name"]) == ("agent", "w1")
    assert agent["key"] == f"agent:s/w1@{agent['since']}"
    assert agent["since"].endswith("Z")
    assert agent["agent"]["status_reason"] is None  # it waits in its terminal
    [sess] = client.get("/api/sessions").json()
    assert sum(sess["waiting"].values()) == len(answer.json()) == 3
