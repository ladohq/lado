"""The supervisor starts a session the human approved (runtime.start_approved_session)."""

import contextlib
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest
from agent_helpers import init_repo, install_kit, launched

from lado import agent_client, agent_env, artifacts, projects, providers, runtime, state, tmux

CHOICE_B = runtime.START_CHOICE.format(name="b")


@pytest.fixture
def team_kit(repo):
    kit = repo.parent / "kits" / "team"
    (kit / "skills" / "style").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: team\nversion: 1.0.0\n")
    (kit / "skills" / "style" / "SKILL.md").write_text("---\nname: style\ndescription: d\n---\n")
    install_kit(kit)
    return kit


@pytest.fixture
def a(repo, fake_tmux, team_kit):
    """Session "a" with its own settings, a worker w1 and a brief by the supervisor."""
    runtime.start_session(
        str(repo),
        "a",
        "plan",
        provider="claude",
        kit_names=["default", "team"],
        without=["skill:style"],
    )
    runtime.spawn_worker("a", "do x", name="w1")
    artifacts.write("a", "supervisor", "brief-b", content="# Fix the bug\n", title="Brief")
    return "a"


def _ask(session="a", sender="supervisor", choices=(CHOICE_B, "No"), attached=("brief-b",)):
    text = runtime.ask_human(
        session, sender, "Start a session for the bug?", choices=list(choices), attached=attached
    )
    return int(text.split("#")[1].split()[0])


def _approved(choice=CHOICE_B, comment=None, **ask):
    question = _ask(**ask)
    runtime.answer_question("a", question, choice, comment)
    return question


def test_an_approved_question_starts_the_session_with_the_callers_settings(a, repo, fake_tmux):
    question = _approved()
    started = runtime.start_approved_session("a", "supervisor", "b", question)
    assert (started.session.name, started.resumed, started.lead) == (
        "b",
        False,
        "lead: supervisor of kit default",
    )
    b = state.get_session("b")
    assert (b.repo, b.provider, b.permission_mode, b.kits, b.without) == (
        str(repo),
        "claude",
        "plan",
        ["default", "team"],
        ["skill:style"],
    )
    assert [c[1] for c in fake_tmux if c[0] == "new_session"] == ["a", "b"]
    assert state.get_agent("b", "supervisor").status == state.STARTING


def test_the_brief_is_copied_and_attached_to_the_new_supervisors_first_message(a):
    shot = Path(state.get_agent("a", "w1").cwd, "shot.png")  # a file of w1's own folder
    shot.write_bytes(b"\x89PNG\r\n\x1a\n" + b"x" * 30)
    artifacts.write("a", "w1", "shot.png", file=str(shot))
    question = _approved(comment="look at the log too", attached=("brief-b", "shot.png"))
    runtime.start_approved_session("a", "supervisor", "b", question)
    [first] = state.list_messages("b")
    assert (first.sender, first.recipient, first.state) == ("lado", "supervisor", state.PENDING)
    assert first.summary == f"session started from a/supervisor's proposal #{question}"
    assert "Start a session for the bug?" in first.body
    assert "brief-b (by a/supervisor)" in first.body
    assert "shot.png (by a/w1)" in first.body
    assert "look at the log too" in first.body
    assert "read it with read_artifact" in first.body
    copies = artifacts.attached(state.message_attachments(first.id))
    assert [(c.artifact.session, c.artifact.name, c.record.author) for c in copies] == [
        ("b", "brief-b", "lado"),
        ("b", "shot.png", "lado"),
    ]
    assert artifacts.content(copies[0].record) == b"# Fix the bug\n"


def test_the_brief_never_reaches_the_command_line_or_the_role(a, fake_tmux):
    artifacts.write("a", "supervisor", "brief-b", content="SECRET-BRIEF-TEXT\n")
    runtime.start_approved_session("a", "supervisor", "b", _approved())
    [call] = [c for c in fake_tmux if c[0] == "new_session" and c[1] == "b"]
    assert "SECRET-BRIEF-TEXT" not in repr(call)
    config = providers.base.config_path(state.get_agent("b", "supervisor"))
    assert all("SECRET-BRIEF-TEXT" not in p.read_text(errors="replace") for p in _files(config))


def _files(folder):
    return [p for p in folder.rglob("*") if p.is_file()]


def test_the_supervisor_is_told_how_to_propose_a_session(a, fake_tmux):
    config = providers.base.config_path(state.get_agent("a", "supervisor"))
    prompt = (config / "prompt.md").read_text()
    assert runtime.START_CHOICE.format(name="<name>") in prompt
    assert "start_session(name, question)" in prompt


@pytest.mark.parametrize(
    "agent, name, refusal",
    [
        ("w1", "b", "only the supervisor"),
        ("supervisor", "B b", 'no valid session name: "B b"'),
    ],
)
def test_a_caller_or_name_that_is_not_allowed_is_refused(a, agent, name, refusal):
    question = _approved()
    with pytest.raises(runtime.LadoError, match=refusal):
        runtime.start_approved_session("a", agent, name, question)
    assert state.get_session("b") is None


def test_an_unknown_message_or_one_that_is_no_question_is_refused(a):
    with pytest.raises(runtime.LadoError, match="no question #999 of supervisor in session a"):
        runtime.start_approved_session("a", "supervisor", "b", 999)
    state.queue_message("a", "w1", "supervisor", "hi")
    [message] = [m for m in state.list_messages("a") if m.summary == "hi"]
    with pytest.raises(runtime.LadoError, match=f"no question #{message.id} of supervisor"):
        runtime.start_approved_session("a", "supervisor", "b", message.id)


def test_another_agents_question_is_refused(a):
    artifacts.write("a", "w1", "brief-w", content="x")
    question = _approved(sender="w1", attached=("brief-w",))
    with pytest.raises(runtime.LadoError, match=f"no question #{question} of supervisor"):
        runtime.start_approved_session("a", "supervisor", "b", question)


def test_another_sessions_question_is_refused(a, repo):
    runtime.start_session(str(repo), "c", None, provider="claude")
    artifacts.write("c", "supervisor", "brief-b", content="x")
    question = _ask(session="c")
    runtime.answer_question("c", question, CHOICE_B)
    with pytest.raises(runtime.LadoError, match=f"no question #{question} of supervisor"):
        runtime.start_approved_session("a", "supervisor", "b", question)


def test_a_question_not_approved_for_that_name_is_refused(a):
    open_question = _ask()
    dismissed = _ask()
    runtime.dismiss_question("a", dismissed)
    declined = _approved(choice="No")
    other_name = _approved(
        choice=runtime.START_CHOICE.format(name="c"),
        choices=(runtime.START_CHOICE.format(name="c"),),
    )
    for question in (open_question, dismissed, declined, other_name):
        with pytest.raises(
            runtime.LadoError,
            match=f"the human has not approved starting session b with question #{question}",
        ):
            runtime.start_approved_session("a", "supervisor", "b", question)
    assert state.get_session("b") is None


def test_a_free_answer_is_no_approval(a):
    question = _ask()
    runtime.answer_question("a", question, None, CHOICE_B)  # typed, not the choice
    with pytest.raises(runtime.LadoError, match="has not approved"):
        runtime.start_approved_session("a", "supervisor", "b", question)


def test_a_question_without_an_attachment_is_refused(a):
    question = _approved(attached=())
    with pytest.raises(runtime.LadoError, match="no brief attached"):
        runtime.start_approved_session("a", "supervisor", "b", question)
    assert state.get_session("b") is None


def test_two_attachments_of_one_name_are_refused(a):
    state.add_run(
        state.Run(
            session="a",
            name="feature/x",
            flow="feature",
            snapshot='{"name": "feature"}',
            kit={"name": "k", "version": "1.0.0", "source": "project: /k"},
            task="t",
            state="design",
            worktree="/w",
            branch="lado/a/x",
            visits={"design": 1},
        ),
        [],
    )
    artifacts.write("a", "supervisor", "feature/x/brief-b", content="run's")
    question = _approved(attached=("brief-b", "feature/x/brief-b"))
    with pytest.raises(runtime.LadoError, match='two attached artifacts are named "brief-b"'):
        runtime.start_approved_session("a", "supervisor", "b", question)
    assert state.get_session("b") is None


def test_one_approval_starts_one_session(a):
    question = _approved()
    runtime.start_approved_session("a", "supervisor", "b", question)
    with pytest.raises(runtime.SessionExists):
        runtime.start_approved_session("a", "supervisor", "b", question)
    assert len(state.list_messages("b")) == 1  # nothing copied or queued again


def test_a_stopped_session_of_that_name_is_not_resumed(a, repo):
    runtime.start_session(str(repo), "b", None, provider="claude")
    runtime.stop_session("b")
    with pytest.raises(runtime.SessionExists):
        runtime.start_approved_session("a", "supervisor", "b", _approved())
    assert state.get_session("b").stopped_at


def test_a_failed_start_leaves_no_session_and_no_copy(a, monkeypatch):
    question = _approved()

    def fail(*args, **kwargs):
        raise tmux.TmuxError("no tmux today")

    monkeypatch.setattr(tmux, "new_session", fail)
    with pytest.raises(tmux.TmuxError):
        runtime.start_approved_session("a", "supervisor", "b", question)
    assert state.get_session("b") is None
    assert artifacts.store().list("b") == []
    assert state.list_messages("b") == []


def test_an_approved_start_without_the_login_is_refused_and_leaves_nothing(a, cli_logins):
    question = _approved()
    cli_logins.logged_out()
    with pytest.raises(runtime.NotLoggedIn, match="so the session was not started"):
        runtime.start_approved_session("a", "supervisor", "b", question)
    assert state.get_session("b") is None
    assert artifacts.store().list("b") == []
    assert state.list_messages("b") == []


def test_first_is_only_for_a_new_session(repo, fake_tmux):
    first = runtime.FirstInput("hello", "body", [])
    for resume in (None, True):
        with pytest.raises(runtime.LadoError, match="only for a new session"):
            runtime.start_session(
                str(repo), "b", None, provider="claude", resume=resume, first=first
            )


# In a project (openspec change sessions-in-projects)


@pytest.fixture
def in_shop(tmp_path, monkeypatch, fake_tmux):
    """Session "a" of the project shop (titled Shop) in its repository frontend, with a
    brief by its supervisor; the repository's folder."""
    monkeypatch.setenv("LADO_REPOS", str(tmp_path / "ws"))
    projects.create("shop", "Shop")
    frontend = init_repo(projects.folder("shop") / "frontend")
    runtime.start_session(
        None, "a", "plan", provider="claude", project="shop", repo_name="frontend"
    )
    artifacts.write("a", "supervisor", "brief-b", content="# Fix the bug\n", title="Brief")
    return frontend


def test_a_session_started_from_a_project_is_in_the_project(in_shop):
    runtime.start_approved_session("a", "supervisor", "b", _approved())
    b = state.get_session("b")
    assert (b.project, b.repo, b.permission_mode) == ("shop", str(in_shop), "plan")


def test_a_session_started_from_a_project_gets_its_variables(in_shop, fake_tmux):
    projects.set_variable("shop", "BOARD_URL", "https://a")
    runtime.start_approved_session("a", "supervisor", "b", _approved())
    [call] = [c for c in fake_tmux if c[:2] == ("new_session", "b")]
    assert launched(call)[0]["BOARD_URL"] == "https://a"


def test_a_session_started_from_one_without_a_project_has_none(a, repo):
    runtime.start_approved_session("a", "supervisor", "b", _approved())
    assert state.get_session("b").project is None


def test_from_a_session_without_a_project_inside_projects_the_start_is_refused(in_shop):
    with state.connect() as db:  # as a session started there before schema 33
        db.execute("UPDATE sessions SET project = NULL WHERE name = 'a'")
    with pytest.raises(runtime.FolderProblem) as refused:
        runtime.start_approved_session("a", "supervisor", "b", _approved())
    assert (
        str(refused.value)
        == f"{in_shop} belongs to the project Shop: start a session in the project"
    )
    assert state.get_session("b") is None


def test_a_repository_removed_by_hand_is_refused_naming_the_others(in_shop):
    shutil.rmtree(in_shop)
    init_repo(projects.folder("shop") / "backend")
    with pytest.raises(runtime.LadoError) as refused:
        runtime.start_approved_session("a", "supervisor", "b", _approved())
    assert str(refused.value) == (
        "project shop has no repository frontend; its repositories: backend"
    )
    assert state.get_session("b") is None


# In `lado server` the start acts for the calling session (lado.agent_env.acting_for): its
# layers resolved once for the call (runtime.acting_layers), and the new session records
# the caller's record, never the process's own.
CALLER_SOCKET = "caller-socket"


@pytest.fixture
def shells(monkeypatch):
    """The SHELL of each login shell started, the session's agents' environment from it."""
    started = []

    def from_shell():
        started.append(agent_env._environ()["SHELL"])
        return {"PATH": os.environ["PATH"], "HOME": os.environ["HOME"], "FROM_SHELL": "1"}

    monkeypatch.setattr(agent_env, "from_shell", from_shell)
    return started


@pytest.fixture
def server_ensured(monkeypatch):
    """Each `server_run.ensure` of a start: in `lado server` its own process is the server."""
    from lado.server import run as server_run

    asked = []
    monkeypatch.setattr(server_run, "ensure", lambda who: asked.append(who))
    return asked


@contextlib.contextmanager
def _acting_for_a(record: dict):
    """As lado.agent_api runs a call of a's supervisor in `lado server`, and its tool."""
    with (
        tmux.using(CALLER_SOCKET, "a"),
        agent_env.acting_for("a", record, None, "start_session"),
        runtime.acting_layers("a"),
    ):
        yield


def _caller_record(tmp_path) -> dict:
    variables = tmp_path / "caller-vars"
    variables.mkdir(mode=0o700)
    return {
        agent_env.SOURCE_VAR: "shell",
        "SHELL": "/caller/shell",
        "HOME": "/caller/home",
        agent_env.ENV_DIR_VAR: str(variables),
        agent_env.WORKSPACE_VAR: "/caller/repos",
        agent_client.MODE_VARIABLE: agent_client.SERVER,
        "LADO_START_HOLD": "7",
        providers.base.TEMP_PARENT_VAR: str(tmp_path / "caller-temp"),
    }


def test_a_start_acting_for_a_caller_records_the_caller_s_record_not_the_process_s(
    a, tmp_path, monkeypatch, fake_tmux, shells, server_ensured
):
    record = _caller_record(tmp_path)
    for name in (*record, tmux.VARIABLE, "USER", "LOGNAME", "LANG", "SSH_AUTH_SOCK"):
        if name not in ("HOME", "SHELL"):
            monkeypatch.setenv(name, f"/process/{name}")
    for name in ("TMPDIR", providers.base.TEMP_PARENT_VAR):
        (tmp_path / name).mkdir()
        monkeypatch.setenv(name, str(tmp_path / name))
    question = _approved()
    with _acting_for_a(record):
        runtime.start_approved_session("a", "supervisor", "b", question)
    assert state.get_session("b").environment == {tmux.VARIABLE: CALLER_SOCKET, **record}
    assert shells == ["/caller/shell"]  # one login shell for the call
    assert server_ensured == ["cli:start"]  # the caller's mode, not the process's


def test_every_git_of_a_start_acting_for_a_caller_runs_on_the_agents_environment(
    a, tmp_path, monkeypatch, fake_tmux, shells, server_ensured
):
    """The folder's check (`git --version`, `rev-parse`) too, never the process's own."""
    ran = []
    real = subprocess.run

    def run(command, *args, **kwargs):
        if command[0] == "git":
            ran.append((command[1:], kwargs.get("env")))
        return real(command, *args, **kwargs)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setenv("ONLY_IN_THE_PROCESS", "1")
    question = _approved()
    with _acting_for_a(_caller_record(tmp_path)):
        runtime.start_approved_session("a", "supervisor", "b", question)
    assert [args for args, _ in ran if args == ["--version"]], ran
    assert [args for args, _ in ran if "rev-parse" in args], ran
    on_the_process = [args for args, env in ran if env is None or "ONLY_IN_THE_PROCESS" in env]
    assert on_the_process == []
    assert [args for args, env in ran if env.get("FROM_SHELL") != "1"] == []
    # The folder's check reads git's own words: untranslated.
    checks = [
        env
        for args, env in ran
        if ("--show-toplevel" in args or "--verify" in args)
        and "--path-format=absolute" not in args
    ]
    assert checks and [env.get("LC_ALL") for env in checks] == ["C"] * len(checks)


def test_a_start_acting_for_a_caller_without_the_record_is_refused_before_anything_is_made(
    a, fake_tmux, shells
):
    question = _approved()
    before = list(fake_tmux)
    old = {tmux.VARIABLE: CALLER_SOCKET, agent_client.MODE_VARIABLE: agent_client.SERVER}
    with pytest.raises(runtime.LadoError) as refused:
        with _acting_for_a(old):
            runtime.start_approved_session("a", "supervisor", "b", question)
    assert str(refused.value) == (
        'session "a" was started by an earlier LADO and has no recorded environment for '
        "start_session; restart it: lado stop a, then lado start"
    )
    assert state.get_session("b") is None
    assert artifacts.store().list("b") == []
    assert (fake_tmux, shells) == (before, [])


def test_a_name_being_started_is_refused_and_freed_when_its_start_ends(a, monkeypatch, fake_tmux):
    question = _approved()
    came, go, failing = threading.Event(), threading.Event(), [RuntimeError("its check failed")]
    real = runtime.check_new_session

    def check(*args, **kwargs):
        if failing:
            raise failing.pop()
        came.set()
        assert go.wait(10)
        return real(*args, **kwargs)

    monkeypatch.setattr(runtime, "check_new_session", check)
    with pytest.raises(RuntimeError, match="its check failed"):
        runtime.start_approved_session("a", "supervisor", "b", question)
    started = []
    first = threading.Thread(
        target=lambda: started.append(
            runtime.start_approved_session("a", "supervisor", "b", question)
        )
    )
    first.start()
    try:
        assert came.wait(10)  # freed after the failure: this start runs
        with pytest.raises(runtime.LadoError) as refused:
            runtime.start_approved_session("a", "supervisor", "b", question)
    finally:
        go.set()
        first.join(10)
    assert str(refused.value) == (
        "start_session of b is still running; check with the human whether the new session "
        "runs (lado ls)"
    )
    assert [s.session.name for s in started] == ["b"]
    assert [c[1] for c in fake_tmux if c[0] == "new_session"] == ["a", "b"]
    with pytest.raises(runtime.SessionExists):  # freed after it: the name is taken now
        runtime.start_approved_session("a", "supervisor", "b", question)


def test_a_name_another_process_takes_meanwhile_is_refused_as_exists_already(
    a, repo, monkeypatch, fake_tmux
):
    """`lado start` by hand and an agent's start of one name at once: the one step that
    takes the name decides, and the loser is refused as "exists already", making nothing."""
    question = _approved()
    real = runtime.check_new_session

    def check(*args, **kwargs):
        checked = real(*args, **kwargs)
        # Another process (`lado start b` by hand) takes the name after these checks.
        assert state.add_session(state.Session("b", str(repo), None, provider="claude"))
        return checked

    monkeypatch.setattr(runtime, "check_new_session", check)
    before = list(fake_tmux)
    with pytest.raises(runtime.SessionExists) as refused:
        runtime.start_approved_session("a", "supervisor", "b", question)
    assert str(refused.value).startswith('session "b" exists already')
    assert state.list_agents("b") == []
    assert artifacts.store().list("b") == []
    assert fake_tmux == before
