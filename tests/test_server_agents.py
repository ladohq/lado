"""A session's agents in the UI server's API: what each does, the state of its work, and
finishing a worker. In process, with FastAPI's test client."""

import json
import os
import subprocess
from pathlib import Path

import agent_helpers
import pytest
from agent_helpers import OLD_MODE_VARIABLE
from fastapi.testclient import TestClient

from lado import agent_env, git_workspace, runtime, state, tmux
from lado.server import app as server_app
from lado.server import auth

PORT = 8123
OWN = "http://testserver"  # the test client's Host
AGENTS = "/api/sessions/s/agents"


@pytest.fixture
def client(lado_home):
    client = TestClient(server_app.create_app(auth.token(), PORT))
    client.cookies.set(auth.cookie_name(PORT), auth.token())
    client.headers["origin"] = OWN
    return client


@pytest.fixture
def session(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "Build the layout\nwith three columns", name="w1")
    agent_helpers.forget_tasks("s")
    return "s"


def commit(worktree, name="work.txt"):
    Path(worktree, name).write_text("done\n")
    agent_helpers.git(worktree, "add", name)
    agent_helpers.git(worktree, "commit", "-q", "-m", f"add {name}")


def utc(when) -> str:
    return when.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def test_an_agent_says_its_branch_worktree_and_since_when(client, session):
    state.set_status("s", "w1", state.BUSY)
    supervisor, worker = client.get(AGENTS).json()
    assert (supervisor["branch"], supervisor["worktree"]) == (None, None)
    w1 = state.get_agent("s", "w1")
    assert (worker["branch"], worker["worktree"]) == ("lado/s/w1", w1.cwd)
    spawned, since = state.agent_times("s", "w1")
    assert (worker["spawned_at"], worker["since"]) == (utc(spawned), utc(since))
    assert worker["since"] == utc(state.status_since("s")["w1"])  # as lado ls says
    assert supervisor["spawned_at"] == utc(state.agent_times("s", "supervisor")[0])


def test_an_agent_says_its_model_and_effort_with_the_words_of_their_sources(client, session):
    state.set_model(
        "s",
        "w1",
        state.Choice("gpt-5.6-sol", state.CLI_CONFIG, "profile work"),
        state.Choice("high", state.CLI_CONFIG, "profile work"),
    )
    with state.connect() as db:  # a Codex worker in a Claude session
        db.execute("UPDATE agents SET provider = 'codex' WHERE name = 'w1'")
    supervisor, worker = client.get(AGENTS).json()
    assert worker["model"] == {
        "name": "gpt-5.6-sol",
        "source": "cli-config",
        "detail": "profile work",
        "words": "your Codex config, profile work",
        "configured": None,
        "server": None,
        "address": None,
    }
    assert worker["effort"]["name"] == "high"
    nothing = {
        "name": None,
        "source": "cli",
        "detail": None,
        "words": "CLI default",
        "configured": None,
        "server": None,
        "address": None,
    }
    assert supervisor["model"] == supervisor["effort"] == nothing


def test_an_agent_on_a_server_says_the_model_its_entry_and_the_server(client, session):
    server = state.add_model_server(
        "lm", "LM Studio дома", "http://localhost:1234", "LM Studio", []
    )
    state.add_model("Рабочая Qwen", "opencode", "qwen3-coder-30b", server.id)
    state.set_model("s", "w1", state.Choice("lado-lm/qwen3-coder-30b", state.DEFAULT_MODEL), None)
    with state.connect() as db:
        db.execute("UPDATE agents SET provider = 'opencode' WHERE name = 'w1'")
    assert client.get(AGENTS).json()[1]["model"] == {
        "name": "qwen3-coder-30b",
        "source": "default",
        "detail": None,
        "words": "default in Settings",
        "configured": "Рабочая Qwen",
        "server": "LM Studio дома",
        "address": "http://localhost:1234",
    }


def test_an_agent_on_a_removed_server_keeps_the_cli_s_name(client, session):
    state.set_model("s", "w1", state.Choice("lado-gone/q", state.CLI_CHANGED), None)
    with state.connect() as db:
        db.execute("UPDATE agents SET provider = 'kilo' WHERE name = 'w1'")
    found = client.get(AGENTS).json()[1]["model"]
    assert (found["name"], found["configured"], found["server"]) == ("lado-gone/q", None, None)
    assert found["words"] == "changed in the agent CLI"


def test_an_agent_of_an_unknown_provider_names_it_in_the_words(client, session):
    state.set_model("s", "w1", state.Choice("m", state.CLI_CONFIG), None)
    with state.connect() as db:  # a row of a newer LADO
        db.execute("UPDATE agents SET provider = 'later' WHERE name = 'w1'")
    assert client.get(AGENTS).json()[1]["model"]["words"] == "your later config"


def test_an_agent_in_background_is_served_with_its_status_and_no_reason(client, session):
    state.set_status("s", "w1", state.BACKGROUND)
    worker = client.get(AGENTS).json()[1]
    assert (worker["status"], worker["status_reason"]) == ("background", None)
    assert worker["since"] == utc(state.status_since("s")["w1"])


def test_details_give_the_whole_task_and_the_state_of_the_work(client, session):
    w1 = state.get_agent("s", "w1")
    commit(w1.cwd)
    Path(w1.cwd, "draft.txt").write_text("x")
    details = client.get(f"{AGENTS}/w1/details").json()
    assert details["task"].startswith("Build the layout\nwith three columns")
    work = details["work"]
    assert {k: work[k] for k in ("branch", "base", "ahead", "behind", "uncommitted")} == {
        "branch": "lado/s/w1",
        "base": "main",
        "ahead": 1,
        "behind": 0,
        "uncommitted": 1,
    }
    assert work["last_commit"]["sha"] == git_workspace._git(w1.cwd, "rev-parse", "HEAD")
    assert work["last_commit"]["subject"] == "add work.txt"
    assert work["last_commit"]["at"].endswith("Z")
    assert details["work_problem"] is None


def test_details_of_the_supervisor_have_no_work_and_no_problem(client, session):
    assert client.get(f"{AGENTS}/supervisor/details").json() == {
        "task": None,
        "work": None,
        "work_problem": None,
    }


def test_details_say_what_of_the_work_is_gone(client, session, repo):
    w1 = state.get_agent("s", "w1")
    git_workspace._git(str(repo), "worktree", "remove", "--force", w1.cwd)
    work = client.get(f"{AGENTS}/w1/details").json()["work"]
    assert (work["gone"], work["uncommitted"], work["last_commit"]["subject"]) == (
        ["worktree"],
        0,
        "init",
    )
    git_workspace._git(str(repo), "branch", "-D", w1.branch)
    details = client.get(f"{AGENTS}/w1/details").json()
    assert (details["work"]["gone"], details["work"]["last_commit"]) == (
        ["worktree", "branch"],
        None,
    )
    assert details["work_problem"] is None


def test_details_say_why_the_work_cannot_be_read(client, session, monkeypatch):
    def fails(session, name):
        raise runtime.LadoError("git cannot read it")

    monkeypatch.setattr(runtime, "work_state", fails)
    details = client.get(f"{AGENTS}/w1/details").json()
    assert (details["work"], details["work_problem"]) == (None, "git cannot read it")


@pytest.mark.parametrize(
    "path",
    [
        "/api/sessions/x/agents/w1/details",
        f"{AGENTS}/w9/details",
        f"{AGENTS}/w9/finish-preview",
    ],
)
def test_an_unknown_session_or_agent_is_404(client, session, path):
    assert client.get(path).status_code == 404


def test_there_is_no_list_of_finished_agents(client, session):
    runtime.finish_worker("s", "w1")
    assert client.get(f"{AGENTS}/finished").status_code == 404


def test_finish_preview_is_the_cores(client, session):
    commit(state.get_agent("s", "w1").cwd)
    preview = client.get(f"{AGENTS}/w1/finish-preview").json()
    assert preview["removes_worktree"] is True
    assert preview["refused"].startswith("branch lado/s/w1 is not merged into main")
    assert (preview["work"]["ahead"], preview["work"]["uncommitted"]) == (1, 0)
    refused = client.get(f"{AGENTS}/supervisor/finish-preview")
    assert refused.status_code == 400
    assert "lado stop s" in refused.json()["detail"]


def test_finish_ends_a_merged_worker_and_says_what_it_did(client, session):
    w1 = state.get_agent("s", "w1")
    answer = client.post(f"{AGENTS}/w1/finish", json={"discard": False})
    assert answer.status_code == 200, answer.text
    assert answer.json()["result"] == (
        f'Finished worker "w1" (merged): removed window, worktree {w1.cwd} and branch lado/s/w1'
    )
    assert state.get_agent("s", "w1") is None


def test_finish_of_unmerged_work_is_refused_and_discard_ends_it(client, session):
    commit(state.get_agent("s", "w1").cwd)
    refused = client.post(f"{AGENTS}/w1/finish", json={"discard": False})
    assert refused.status_code == 400
    assert "is not merged into main" in refused.json()["detail"]
    assert state.get_agent("s", "w1") is not None
    answer = client.post(f"{AGENTS}/w1/finish", json={"discard": True})
    assert answer.json()["result"].startswith('Finished worker "w1" (discarded)')


def test_finish_of_a_run_worker_closes_only_its_window(client, session):
    run = state.Run("s", "feature/x", "feature", "{}", {}, "do x", "design", "/w", "b")
    state.add_run(run, [("lado", state.FLOW_START, "at design")], None)
    state.add_agent(
        state.Agent(
            "s", "dev", "developer", "/w", "b", "step", "idle", run=run.name, provider="claude"
        )
    )
    preview = client.get(f"{AGENTS}/dev/finish-preview").json()
    assert (preview["removes_worktree"], preview["refused"]) == (False, None)
    answer = client.post(f"{AGENTS}/dev/finish", json={"discard": False})
    assert answer.json()["result"] == 'Finished worker "dev" (closed): closed its window; ' + (
        "run feature/x keeps /w"
    )


# The UI's Finish acts for the session (runtime.acting_for_session): its git on the agents'
# environment resolved from the session's record, its tmux on the session's socket.


def _set_record(session: str, record: dict) -> None:
    with state.connect() as db:
        db.execute(
            "UPDATE sessions SET environment = ? WHERE name = ?", (json.dumps(record), session)
        )


@pytest.fixture
def git_envs(monkeypatch):
    """The `env` of each git call LADO makes from now on, git run for real."""
    seen = []
    real = subprocess.run

    def run(command, *args, **kwargs):
        if command[0] == "git":
            seen.append(kwargs.get("env"))
        return real(command, *args, **kwargs)

    monkeypatch.setattr(runtime.subprocess, "run", run)
    return seen


def test_finish_runs_its_git_on_the_session_s_environment_and_its_tmux_on_its_socket(
    client, session, git_envs, monkeypatch
):
    started = []

    def from_shell():
        started.append(agent_env._environ()["SHELL"])
        return {"PATH": os.environ["PATH"], "HOME": os.environ["HOME"], "FROM_SHELL": "1"}

    monkeypatch.setattr(agent_env, "from_shell", from_shell)
    monkeypatch.setenv("ONLY_IN_SERVER", "1")
    sockets = []
    monkeypatch.setattr(tmux, "kill_window", lambda *a: sockets.append(tmux.socket()))
    record = {
        **state.get_session("s").environment,
        agent_env.SOURCE_VAR: "shell",
        "SHELL": "/session/shell",
        tmux.VARIABLE: "the-session-s-socket",
    }
    _set_record("s", record)
    answer = client.post(f"{AGENTS}/w1/finish", json={"discard": True})
    assert answer.status_code == 200, answer.text
    assert state.get_agent("s", "w1") is None
    assert started == ["/session/shell"]
    assert git_envs and all(env and env["FROM_SHELL"] == "1" for env in git_envs), git_envs
    assert not [env for env in git_envs if "ONLY_IN_SERVER" in env]
    assert sockets == ["the-session-s-socket"]


def test_finish_of_an_inheriting_session_runs_git_on_the_server_s_environment(
    client, session, git_envs, monkeypatch
):
    monkeypatch.setenv("ONLY_IN_SERVER", "1")
    assert state.get_session("s").environment[agent_env.SOURCE_VAR] == agent_env.INHERIT
    assert client.post(f"{AGENTS}/w1/finish", json={"discard": True}).status_code == 200
    assert git_envs and all(env and env["ONLY_IN_SERVER"] == "1" for env in git_envs)


def test_finish_of_a_session_from_before_the_record_is_refused_and_changes_nothing(
    client, session, git_envs, fake_tmux
):
    w1 = state.get_agent("s", "w1")
    _set_record("s", {tmux.VARIABLE: "lado", OLD_MODE_VARIABLE: "server"})
    refused = client.post(f"{AGENTS}/w1/finish", json={"discard": True})
    assert refused.status_code == 400
    assert refused.json()["detail"] == (
        'session "s" was started by an earlier LADO and has no recorded environment for '
        "Finish; restart it: lado stop s, then lado start"
    )
    assert git_envs == []
    assert state.get_agent("s", "w1") is not None and Path(w1.cwd).is_dir()
    assert not any(c[0] == "kill_window" for c in fake_tmux)


def test_the_finish_preview_and_details_resolve_no_environment(client, session, monkeypatch):
    def from_shell():
        raise AssertionError("no login shell for a read")

    monkeypatch.setattr(agent_env, "from_shell", from_shell)
    record = {**state.get_session("s").environment, agent_env.SOURCE_VAR: "shell"}
    _set_record("s", record)
    assert client.get(f"{AGENTS}/w1/finish-preview").status_code == 200
    assert client.get(f"{AGENTS}/w1/details").status_code == 200


def test_finish_in_a_stopped_session_is_refused(client, session):
    runtime.stop_session("s")
    assert client.post(f"{AGENTS}/w1/finish", json={"discard": True}).status_code == 400


def test_finish_needs_the_token_and_the_servers_own_origin(client, session):
    path = f"{AGENTS}/w1/finish"
    del client.headers["origin"]
    assert client.post(path, json={"discard": True}).status_code == 403
    client.headers["origin"] = "http://evil.example"
    assert client.post(path, json={"discard": True}).status_code == 403
    client.headers["origin"] = OWN
    client.cookies.clear()
    assert client.post(path, json={"discard": True}).status_code == 401
    assert state.get_agent("s", "w1") is not None
