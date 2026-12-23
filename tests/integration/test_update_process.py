"""`lado update` as a process: it stops the running sessions and the UI server, waits for the
sessions' loops, runs the installer, checks the installed version and resumes everything with
the installed `lado`'s public commands. No network and no real uv or pipx: the index is a
local file (LADO_UPDATE_INDEX), the installer a script (LADO_UPDATE_INSTALLER), and the
install's prefix (LADO_UPDATE_PREFIX) has a `bin/lado` that says the version a file holds and
runs this working copy for everything else."""

import contextlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import urllib.request
import uuid

import agent_helpers
import fake_provider
import leftovers
import pytest

from lado import (
    __version__,
    agent_client,
    agent_token,
    git_kinds,
    git_servers,
    loop,
    runtime,
    state,
    tmux,
)
from lado.server import auth
from lado.server import run as server_run

# Their sessions and UI server are started by the test, in either mode (lado start brings
# up the server in `server` mode).
pytestmark = [pytest.mark.integration, pytest.mark.own_server]

NEW = "99.0.0"
OLD = "0.1.0"


@pytest.fixture
def session():
    return f"upd-{uuid.uuid4().hex[:8]}"


@pytest.fixture(autouse=True)
def no_server_left():
    yield
    if server_run.running():
        server_run.stop()


class Install:
    """A fake install of LADO: its `bin/lado`, the version it reports, and its installer."""

    def __init__(self, folder):
        self.prefix = folder / "prefix"
        (self.prefix / "bin").mkdir(parents=True)
        self.version_file = folder / "installed-version"
        self.version_file.write_text(__version__)
        self.calls = folder / "calls"
        # The processes of the installed lado say the version it was installed as (the UI
        # server's /api/health too): a sitecustomize on their PYTHONPATH sets it. Under
        # LADO_TEST_SCHEMA (newer_schema) a process is a later LADO, whose migrations to that
        # schema change nothing but the version; installed as OLD it is this one again.
        self.site = site = folder / "site"
        site.mkdir()
        (site / "sitecustomize.py").write_text(
            "import os\n"
            "if os.environ.get('LADO_TEST_VERSION'):\n"
            "    import lado\n"
            "    lado.__version__ = os.environ['LADO_TEST_VERSION']\n"
            "if os.environ.get('LADO_TEST_SCHEMA'):\n"
            "    from lado import state\n"
            "    for version in range(state.SCHEMA_VERSION, int(os.environ['LADO_TEST_SCHEMA'])):\n"
            "        state.MIGRATIONS[version] = []\n"
            "    state.SCHEMA_VERSION = int(os.environ['LADO_TEST_SCHEMA'])\n"
        )
        lado = self.prefix / "bin" / "lado"
        # Every call of the installed lado is written down; `start` and `ui` run this working
        # copy with the fake providers, as `lado` of any version would take them.
        lado.write_text(
            "#!/bin/sh\n"
            f'echo "$*" >> "{self.calls}"\n'
            'if [ "$1" = "--version" ]; then\n'
            f'  echo "lado $(cat "{self.version_file}")"; exit 0\n'
            "fi\n"
            f'export LADO_TEST_VERSION="$(cat "{self.version_file}")" PYTHONPATH="{site}"\n'
            f'[ "$LADO_TEST_VERSION" = "{OLD}" ] && unset LADO_TEST_SCHEMA\n'
            f'exec "{sys.executable}" "{fake_provider.LADO}" "$@"\n'
        )
        lado.chmod(0o755)
        self.installer = folder / "installer"

    def run(self, *args: str) -> subprocess.CompletedProcess:
        """The installed lado itself."""
        return subprocess.run(
            [str(self.prefix / "bin" / "lado"), *args],
            capture_output=True,
            text=True,
            stdin=subprocess.DEVNULL,
            check=False,
            timeout=120,
        )

    def installs(self, script: str) -> None:
        """The installer: a shell script given the version as $1."""
        self.installer.write_text(f"#!/bin/sh\n{script}\n")
        self.installer.chmod(0o755)

    def called(self) -> list[str]:
        return self.calls.read_text().splitlines() if self.calls.exists() else []


def publish(folder, old_schema: int = state.SCHEMA_VERSION) -> None:
    """The index: NEW, this version, and OLD with a wheel that says `old_schema`."""
    old = agent_helpers.wheel(folder / "wheels", old_schema, OLD)
    agent_helpers.write_index(
        folder / "index.json", **{NEW: "2026-10-04", __version__: "2026-10-01", OLD: [old]}
    )


@pytest.fixture
def install(tmp_path, monkeypatch):
    found = Install(tmp_path)
    publish(tmp_path)
    monkeypatch.setenv("LADO_UPDATE_INDEX", str(tmp_path / "index.json"))
    monkeypatch.setenv("LADO_UPDATE_PREFIX", str(found.prefix))
    monkeypatch.setenv("LADO_UPDATE_INSTALLER", str(found.installer))
    found.installs(f'echo "installing lado==$1"; echo "$1" > "{found.version_file}"')
    return found


def lado_cli(*args: str, timeout: float = 120) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "lado.cli", *args],
        capture_output=True,
        text=True,
        env=os.environ,
        stdin=subprocess.DEVNULL,
        check=False,
        timeout=timeout,
    )


loops = agent_helpers.loops


def start(repo, session: str) -> str:
    """A running session with its loop; the supervisor's instance."""
    runtime.start_session(str(repo), session, None, "fake")
    supervisor_idle(session)
    agent_helpers.wait_for(lambda: len(loops(session)) == 1, "one loop", session)
    return state.get_agent(session, "supervisor").instance


def supervisor_idle(session: str) -> None:
    agent_helpers.wait_for(
        lambda: (a := state.get_agent(session, "supervisor")) and a.status == state.IDLE,
        "the supervisor idle",
        session,
    )


def server() -> dict:
    started = lado_cli("ui", "--no-open", "--port", "0")
    assert started.returncode == 0, started.stderr
    return server_run.running()


def resumes(start: str, ui: str) -> list[str]:
    """The installed lado's resume, `start` of its sessions then `ui`; in `server` mode the
    UI server first, where it ran, before a session's start brings up one of its own."""
    if os.environ.get(agent_client.MODE_VARIABLE) == agent_client.SERVER:
        return [ui, start]
    return [start, ui]


def resumed(session: str) -> int:
    return sum(e.kind == state.SESSION_RESUME for e in state.list_events(session))


def test_update_restarts_the_session_and_the_server_on_the_new_version(repo, session, install):
    instance = start(repo, session)
    before = server()
    old_loop = loops(session)
    done = lado_cli("update", "--yes")
    assert done.returncode == 0, done.stdout + done.stderr
    assert f"LADO {__version__} -> {NEW} (PyPI, released 2026-10-04)\n" in done.stdout
    # The server's stop waits for its lock to be free: it is gone before the installer runs.
    assert done.stdout.index(f"Stopping session {session}... stopped") < done.stdout.index(
        "Stopping the UI server... stopped"
    )
    assert done.stdout.index("Stopping the UI server... stopped") < done.stdout.index(
        f"installing lado=={NEW}"
    )
    assert f"Resuming on LADO {NEW}:" in done.stdout
    assert f'Resumed session "{session}" in {repo}' in done.stdout
    assert done.stdout.endswith(f"LADO {NEW} is ready. Reload open UI tabs.\n")
    # Resumed by the installed lado's commands (LADO's own resume waits for a missing
    # login), the server where it was.
    assert install.called() == [
        "--version",
        *resumes(
            f"start {repo} --name {session} --no-attach --wait-for-login",
            f"ui --no-open --port {before['port']}",
        ),
    ]
    assert resumed(session) == 1
    supervisor_idle(session)
    assert state.get_agent(session, "supervisor").instance != instance
    agent_helpers.wait_for(lambda: len(loops(session)) == 1, "the new loop", session)
    assert loops(session) != old_loop
    after = server_run.running()
    assert (after["host"], after["port"]) == (before["host"], before["port"])
    assert after["pid"] != before["pid"]
    assert not (state.home() / "update.json").exists()


def test_update_resumes_each_session_in_the_mode_it_recorded_the_server_first(
    repo, tmp_path, install, monkeypatch
):
    """An update from a shell without LADO_AGENT_API, over a `server`-mode session and an
    `inprocess` one: the server comes back first, labelled as the update's, the
    `server`-mode session after it with no `lado loop`, the `inprocess` one with its own."""
    served, plain = f"ups-{uuid.uuid4().hex[:8]}", f"upd-{uuid.uuid4().hex[:8]}"
    other = agent_helpers.init_repo(tmp_path / "Other Repo")
    monkeypatch.setenv(agent_client.MODE_VARIABLE, agent_client.SERVER)
    runtime.start_session(str(repo), served, None, "fake")
    supervisor_idle(served)
    monkeypatch.setenv(agent_client.MODE_VARIABLE, agent_client.INPROCESS)
    runtime.start_session(str(other), plain, None, "fake")
    supervisor_idle(plain)
    monkeypatch.delenv(agent_client.MODE_VARIABLE)
    before = server_run.running()  # the one the `server`-mode session's start brought up
    done = lado_cli("update", "--yes")
    assert done.returncode == 0, done.stdout + done.stderr
    first, *starts = install.called()[1:]
    assert first == f"ui --no-open --port {before['port']}"
    assert sorted(starts) == sorted(
        f"start {where} --name {name} --no-attach --wait-for-login"
        for where, name in ((repo, served), (other, plain))
    )
    modes = {
        name: state.get_session(name).environment[agent_client.MODE_VARIABLE]
        for name in (served, plain)
    }
    assert modes == {served: agent_client.SERVER, plain: agent_client.INPROCESS}
    supervisor_idle(served)
    supervisor_idle(plain)
    agent_helpers.wait_for(lambda: len(agent_helpers.loop_processes(plain)) == 1, "a loop", plain)
    assert agent_helpers.loop_processes(served) == []
    after = server_run.running()
    assert after["pid"] != before["pid"]
    [line] = [
        line
        for line in (state.home() / "server.log").read_text().splitlines()
        if f"pid {after['pid']}" in line
    ]
    assert line.endswith(", started by update")
    # No process the update's commands started keeps their label: the server, the tmux
    # server, the agents and the loop (where this system shows processes' environment), of
    # this test's home: the updates of tests running beside it label their own commands.
    labelled = leftovers.marked("LADO_STARTED_BY", "update")
    assert [p.command for p in labelled if p.has("LADO_HOME", str(state.home_path()))] == []


def record_mode(session: str, mode: str | None) -> None:
    """The session's record as an older LADO's start wrote it: its agents' mode under the
    old variable, or none."""
    key = f"$.{agent_helpers.OLD_MODE_VARIABLE}"
    with state.connect() as db:
        if mode is None:
            db.execute(
                "UPDATE sessions SET environment = json_remove(environment, ?) WHERE name = ?",
                (key, session),
            )
        else:
            db.execute(
                "UPDATE sessions SET environment = json_set(environment, ?, ?) WHERE name = ?",
                (key, mode, session),
            )


@pytest.mark.xfail(strict=True, reason="red until lado update resumes every session the one way")
def test_update_resumes_sessions_of_an_older_record_the_one_way_the_server_first(
    repo, tmp_path, install
):
    """Two running sessions, one recorded as run in the agents' own process, one with no
    mode: the server comes back first, both sessions after it, their passes in the server
    (no process of their own), and the update says nothing about modes."""
    old, plain = f"upo-{uuid.uuid4().hex[:8]}", f"upd-{uuid.uuid4().hex[:8]}"
    other = agent_helpers.init_repo(tmp_path / "Other Repo")
    runtime.start_session(str(repo), old, None, "fake")
    runtime.start_session(str(other), plain, None, "fake")
    supervisor_idle(old)
    supervisor_idle(plain)
    record_mode(old, agent_helpers.OLD_MODE)
    record_mode(plain, None)
    before = server_run.running()
    done = lado_cli("update", "--yes")
    assert done.returncode == 0, done.stdout + done.stderr
    first, *starts = install.called()[1:]
    assert first == f"ui --no-open --port {before['port']}"
    assert sorted(starts) == sorted(
        f"start {where} --name {name} --no-attach --wait-for-login"
        for where, name in ((repo, old), (other, plain))
    )
    assert not re.search(r"\bmodes?\b", done.stdout + done.stderr)
    for name in (old, plain):
        supervisor_idle(name)
        assert agent_helpers.OLD_MODE_VARIABLE not in state.get_session(name).environment
        agent_helpers.wait_for(lambda n=name: loop.running(n), "its passes in the server", name)
        assert agent_helpers.loop_processes(name) == []


# What the installer sees of the server and of a hook that needs an answer: whether LADO
# keeps the server down, and in `server` mode the seconds of a turn's end the agent's hook
# reports meanwhile (its client in this process, as lado.hook_entry runs it).
PROBE = """
import secrets, sys, time
from lado import agent_client, server_start
session, instance, token = sys.argv[1:4]
print(server_start.kept_down(server_start.home()))
if agent_client.mode() == agent_client.SERVER:
    began = time.monotonic()
    call = agent_client.HookCall(
        "turn_end", session, "supervisor", instance, "{}", began, time.time(),
        event_id=secrets.token_hex(16), kind=agent_client.NEEDS_ANSWER,
    )
    agent_client.hook_event(token, call)
    print(time.monotonic() - began)
"""


@pytest.mark.parametrize("with_server", [True, False])
def test_update_keeps_the_server_down_and_a_hook_meanwhile_does_not_wait(
    repo, session, install, tmp_path, with_server
):
    """With a server, the update stops it after the sessions; without one it holds the
    server's lock from its start. Either way the installer runs with the server kept down,
    and an agent's hook gives up on it at once instead of trying for 10 s."""
    instance = start(repo, session)
    if with_server:
        server()
    token = agent_token.mint(session, "supervisor", instance)
    probe, seen = tmp_path / "probe.py", tmp_path / "seen"
    probe.write_text(PROBE)
    install.installs(
        f'"{sys.executable}" "{probe}" {session} {instance} {token} > "{seen}"; '
        f'echo "$1" > "{install.version_file}"'
    )
    done = lado_cli("update", "--yes")
    assert done.returncode == 0, done.stdout + done.stderr
    said = seen.read_text().split()
    assert said[0] == "True"
    if os.environ.get(agent_client.MODE_VARIABLE) == agent_client.SERVER:
        assert float(said[1]) < 1.0
        log = (state.home() / "hooks.log").read_text()
        assert "turn_end " + session + "/supervisor: agent-api /hook/event: unreachable: " in log
        assert "LADO keeps the server down (lado update or lado uninstall runs)" in log
        print(f"\na turn's end during the update: {float(said[1]):.3f} s")


def test_the_installer_runs_after_the_sessions_loop_is_gone(repo, session, install):
    start(repo, session)
    # What the installer sees when it starts: the session stopped, its loop's lock free.
    # (No server: stopping one would give the loop time to end anyway.)
    seen = install.prefix.parent / "seen"
    install.installs(
        f'"{sys.executable}" -c "'
        "from lado import loop, state; "
        f"print(bool(state.get_session('{session}').stopped_at), loop.running('{session}'))"
        f'" > "{seen}"; echo "$1" > "{install.version_file}"'
    )
    done = lado_cli("update", "--yes")
    assert done.returncode == 0, done.stdout + done.stderr
    assert seen.read_text().split() == ["True", "False"]


def test_a_failed_installer_resumes_the_session_on_the_old_version(repo, session, install):
    start(repo, session)
    install.installs("echo 'no space left'; exit 1")
    done = lado_cli("update", "--yes")
    assert done.returncode == 1
    assert (
        f"The upgrade failed; LADO {__version__} is unchanged. Resuming the sessions on it:"
        in done.stdout
    )
    assert resumed(session) == 1
    assert not state.get_session(session).stopped_at
    assert (state.home() / "update.json").exists()  # the sessions are back: says nothing
    assert "did not finish" not in lado_cli("ls").stderr


def test_an_installer_that_installs_another_version_is_named_and_rolled_back(
    repo, session, install
):
    start(repo, session)
    install.installs(
        f'[ "$1" = "{NEW}" ] && echo "{NEW}-broken" > "{install.version_file}" '
        f'|| echo "$1" > "{install.version_file}"'
    )
    done = lado_cli("update", "--yes")
    assert done.returncode == 1
    assert f"The installer finished, but LADO is {NEW}-broken, not {NEW}.\n" in done.stdout
    assert f"Rolling back to LADO {__version__}: " in done.stdout
    assert f"Reinstalling: {install.installer} {__version__}\n" in done.stdout
    assert done.stdout.endswith("Attach with: lado attach " + session + "\n")
    assert resumed(session) == 1
    assert json.loads((state.home() / "update-result.json").read_text())["outcome"] == (
        "rolled_back"
    )


def alive_on(socket: str, session: str) -> bool:
    argv = ["tmux", "-L", socket, "has-session", "-t", f"={session}"]
    return subprocess.run(argv, capture_output=True, check=False).returncode == 0


@pytest.fixture
def elsewhere(repo, session, monkeypatch):
    """The session started, with its loop, on a tmux socket of its own; the test's shell
    back on its socket afterwards. The other socket's name."""
    shell = os.environ[tmux.VARIABLE]
    other = f"lado-test-{uuid.uuid4().hex[:8]}"
    monkeypatch.setenv(tmux.VARIABLE, other)
    start(repo, session)
    monkeypatch.setenv(tmux.VARIABLE, shell)
    yield other
    subprocess.run(["tmux", "-L", other, "kill-server"], capture_output=True, check=False)


def resumed_on(socket: str, session: str) -> None:
    """The session resumed on `socket` with its record naming it, none of it on the shell's,
    and its passes running: in `server` mode in the one LADO server."""
    assert resumed(session) == 1
    assert alive_on(socket, session) and not alive_on(os.environ[tmux.VARIABLE], session)
    assert state.get_session(session).environment[tmux.VARIABLE] == socket
    supervisor_idle(session)
    agent_helpers.wait_for(lambda: len(loops(session)) == 1, "its passes", session)
    status = runtime.session_status(state.get_session(session))
    assert status == runtime.SessionStatus.RUNNING
    if agent_helpers.server_mode():
        found = leftovers.marked("LADO_HOME", str(state.home()))
        assert len([p for p in found if " server" in p.command and " stop" not in p.command]) == 1


def test_update_from_another_socket_resumes_the_session_on_its_own(session, install, elsewhere):
    done = lado_cli("update", "--yes")
    assert done.returncode == 0, done.stdout + done.stderr
    resumed_on(elsewhere, session)


def test_a_rollback_from_another_socket_resumes_the_session_on_its_own(session, install, elsewhere):
    install.installs(
        f'[ "$1" = "{NEW}" ] && echo "{NEW}-broken" > "{install.version_file}" '
        f'|| echo "$1" > "{install.version_file}"'
    )
    done = lado_cli("update", "--yes")
    assert done.returncode == 1, done.stdout + done.stderr
    assert f"Rolling back to LADO {__version__}: " in done.stdout
    resumed_on(elsewhere, session)


def test_update_back_to_an_older_lado_resumes_with_its_public_commands(repo, session, install):
    """The older lado knows no `lado update`: only `start` and `ui` are asked of it."""
    start(repo, session)
    server()
    backups = state.home() / "backups"
    done = lado_cli("update", OLD, "--yes")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "lado.db" not in done.stderr + done.stdout  # the same schema: nothing to restore
    assert f"Resuming on LADO {OLD}:" in done.stdout
    assert [call.split()[0] for call in install.called()] == ["--version", *resumes("start", "ui")]
    assert resumed(session) == 1
    assert server_run.running()
    assert not backups.exists()


def test_update_back_to_a_release_before_the_default_resumes_a_server_session_inprocess(
    repo, session, install, monkeypatch
):
    """The way back gives back the old behaviour: from a shell without LADO_AGENT_API the
    session comes back in `inprocess` mode, with its `lado loop`."""
    monkeypatch.setenv(agent_client.MODE_VARIABLE, agent_client.SERVER)
    runtime.start_session(str(repo), session, None, "fake")
    supervisor_idle(session)
    monkeypatch.delenv(agent_client.MODE_VARIABLE)
    monkeypatch.delenv(agent_client.ADDRESS_VARIABLE, raising=False)
    done = lado_cli("update", OLD, "--yes")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "The sessions resume in inprocess mode" in done.stdout
    sess = state.get_session(session)
    assert sess.environment[agent_client.MODE_VARIABLE] == agent_client.INPROCESS
    supervisor_idle(session)
    agent_helpers.wait_for(lambda: len(loops(session)) == 1, "its loop", session)


def stopped(session: str) -> None:
    runtime.stop_session(session)
    agent_helpers.wait_for(lambda: not loops(session), "the loop gone", session)


def newer_schema(install, monkeypatch) -> int:
    """From now on this LADO, the processes it starts and the installed lado but OLD are a
    later LADO whose schema is one past this one's, reached by a step that changes nothing
    but the version: OLD then knows lado.db up to this one's schema only, and refuses the
    newer one as a real older release does. Its schema."""
    newer = state.SCHEMA_VERSION + 1
    monkeypatch.setenv("PYTHONPATH", str(install.site))
    monkeypatch.setenv("LADO_TEST_SCHEMA", str(newer))
    monkeypatch.setitem(state.MIGRATIONS, state.SCHEMA_VERSION, [])
    monkeypatch.setattr(state, "SCHEMA_VERSION", newer)
    return newer


def test_update_to_an_older_schema_restores_the_migrations_copy_and_the_old_lado_sees_its_session(
    tmp_path, repo, session, install, monkeypatch
):
    old, new = session, f"{session}-new"
    before = state.SCHEMA_VERSION
    start(repo, old)
    stopped(old)
    server_run.stop()  # in `server` mode: the next start brings up one of the later LADO
    after = newer_schema(install, monkeypatch)
    migrated = install.run("ls")  # OLD is not installed yet: the later LADO
    assert migrated.returncode == 0, migrated.stderr  # no session runs: it migrates, copy first
    assert state.schema_version() == after
    install.version_file.write_text(OLD)  # OLD really refuses this lado.db
    assert "made by a newer LADO" in install.run("ls").stderr
    install.version_file.write_text(__version__)
    copy = state.home() / "backups" / f"lado.db.schema-{before}"
    kept = copy.read_bytes()
    start(repo, old)
    start(agent_helpers.init_repo(tmp_path / "other"), new)  # not in the copy
    publish(tmp_path, before)
    done = lado_cli("update", OLD, "--yes")
    assert done.returncode == 0, done.stdout + done.stderr
    assert (
        f"lado: WARNING: LADO {OLD} knows lado.db up to schema {before}; lado.db has schema "
        f"{after}.\n  lado.db goes back to {copy}, made "
    ) in done.stderr
    assert f"  Sessions not in that copy are not started again: {new}\n" in done.stderr
    assert f"Restored lado.db from {copy} (schema {before})" in done.stdout
    starts = [call for call in install.called() if call.startswith("start")]
    # OLD, before 0.44, has no --wait-for-login.
    assert starts == [f"start {repo} --name {old} --no-attach"]
    assert state.schema_version() == before
    listed = install.run("ls")  # OLD now, which refuses schema `after`
    assert listed.returncode == 0, listed.stderr
    assert old in listed.stdout and new not in listed.stdout
    assert [p.name for p in copy.parent.iterdir()] == [copy.name]
    assert copy.read_bytes() == kept
    result = json.loads((state.home() / "update-result.json").read_text())
    assert (result["outcome"], result["database"]) == ("ok", "restored")


def test_update_to_an_older_schema_names_the_git_server_tokens_that_stay(
    tmp_path, repo, session, install, monkeypatch
):
    before = state.SCHEMA_VERSION
    start(repo, session)
    stopped(session)
    newer_schema(install, monkeypatch)
    assert install.run("ls").returncode == 0  # migrated, the copy made first
    # Saved after the copy was made: the copy has no such server.
    checked = git_servers.Checked(git_kinds.by_name("gitlab"), "ivan")
    saved, _ = git_servers.save(git_servers.address("gitlab.corp.ru"), checked, "glpat-x")
    folder = state.home() / "git-servers" / saved.id
    publish(tmp_path, before)
    done = lado_cli("update", OLD, "--yes")
    assert done.returncode == 0, done.stdout + done.stderr
    assert "default models, git servers,\n  commit authors.\n" in done.stderr
    assert (
        "  Git server tokens stay on disk; remove them when you no longer need them:\n"
        f"    {folder}\n"
    ) in done.stderr
    with contextlib.closing(sqlite3.connect(state.home() / "lado.db")) as db:
        assert db.execute("SELECT id FROM git_servers").fetchall() == []
    assert (folder / "token").exists()  # the older LADO does not know it: left to the human


def test_a_github_com_taken_over_before_stays_and_going_back_keeps_its_record(
    tmp_path, repo, session, install
):
    """An earlier LADO (schema 44) took the GitHub login over as github.com: this one keeps
    the server with its token and login and drops only the takeover's record; going back
    restores the copy made before, record and all, so the older LADO does not take the
    login over again."""
    state.add_session(state.Session(session, str(repo), None, provider="fake"))
    state.stop_session(session)
    checked = git_servers.Checked(git_kinds.by_name("github"), "octo")
    saved, _ = git_servers.save(git_servers.address("github.com"), checked, "ghp_taken_over")
    agent_helpers.schema_before(45)
    before = 44
    with contextlib.closing(sqlite3.connect(state.home() / "lado.db")) as db, db:
        db.execute(
            "INSERT INTO github_takeover (id, outcome, source) VALUES (1, 'saved', 'GH_TOKEN')"
        )
    assert lado_cli("ls").returncode == 0  # migrated, the copy first
    kept = state.git_server_by_host("github.com")
    assert (kept.id, kept.login) == (saved.id, "octo")
    token = state.home() / "git-servers" / saved.id / "token"
    assert token.read_text().strip() == "ghp_taken_over"
    with contextlib.closing(sqlite3.connect(state.home() / "lado.db")) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master")}
    assert "github_takeover" not in tables
    publish(tmp_path, before)
    done = lado_cli("update", OLD, "--yes")
    assert done.returncode == 0, done.stdout + done.stderr
    copy = state.home() / "backups" / f"lado.db.schema-{before}"
    assert f"Restored lado.db from {copy} (schema {before})" in done.stdout
    with contextlib.closing(sqlite3.connect(state.home() / "lado.db")) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == before
        assert db.execute("SELECT host FROM git_servers").fetchall() == [("github.com",)]
        assert db.execute("SELECT outcome FROM github_takeover").fetchall() == [("saved",)]
    assert token.read_text().strip() == "ghp_taken_over"


def test_update_to_an_older_schema_without_its_copy_stops_nothing(tmp_path, repo, session, install):
    start(repo, session)
    publish(tmp_path, state.SCHEMA_VERSION - 1)
    done = lado_cli("update", OLD, "--yes")
    assert done.returncode == 1
    assert done.stderr == (
        f"lado: LADO {OLD} needs lado.db at schema {state.SCHEMA_VERSION - 1}, and lado.db has "
        f"schema {state.SCHEMA_VERSION}; {state.home() / 'backups'} holds no "
        f"lado.db.schema-{state.SCHEMA_VERSION - 1} to go back to (docs/install.md, Going back "
        "to an older version); nothing was stopped\n"
    )
    assert install.called() == []
    assert not state.get_session(session).stopped_at
    assert loops(session)


def test_a_session_that_does_not_resume_is_named_and_the_others_resume(
    tmp_path, repo, session, install
):
    other = f"{session}-b"
    start(repo, session)
    start(agent_helpers.init_repo(tmp_path / "other"), other)
    # The second resume fails: its repo is gone by then.
    install.installs(f'echo "$1" > "{install.version_file}"; rm -rf "{tmp_path / "other"}"')
    done = lado_cli("update", "--yes")
    assert done.returncode == 1
    assert (
        f"lado: session {other} did not resume (exit code 1); resume it with "
        f"lado start {tmp_path / 'other'} --name {other}"
    ) in done.stderr
    assert resumed(session) == 1 and resumed(other) == 0
    listed = lado_cli("ls")
    assert (
        f"lado: an update did not finish: sessions {other} may be stopped; resume them with "
        f"lado start {tmp_path / 'other'} --name {other}"
    ) in listed.stderr


def test_the_servers_update_check_holds_up_no_other_request(tmp_path, monkeypatch):
    # Reading a FIFO blocks until the test writes into it: a look at PyPI that hangs.
    fifo = tmp_path / "index.fifo"
    os.mkfifo(fifo)
    monkeypatch.delenv("LADO_NO_UPDATE_CHECK", raising=False)
    monkeypatch.setenv("LADO_UPDATE_INDEX", str(fifo))
    url = server()["url"]
    headers = {"Authorization": f"Bearer {auth.token()}"}
    checked = {}

    def ask_update():
        request = urllib.request.Request(f"{url}/api/update", headers=headers)
        with urllib.request.urlopen(request, timeout=30) as answer:
            checked.update(json.load(answer))

    def reader() -> int | None:
        """A writing end of the FIFO once the server opened it to read, else None."""
        try:
            return os.open(fifo, os.O_WRONLY | os.O_NONBLOCK)
        except OSError:  # ENXIO: no reader yet
            return None

    asking = threading.Thread(target=ask_update)
    asking.start()
    end = agent_helpers.wait_for(reader, "the update request to read the FIFO", "none")
    with urllib.request.urlopen(f"{url}/api/health", timeout=5) as answer:
        assert json.load(answer)["ok"]
    assert asking.is_alive()
    with os.fdopen(end, "w") as index:
        index.write(json.dumps(agent_helpers.pypi_index(**{NEW: "2026-10-04"})))
    asking.join(30)
    assert checked["available"] == NEW


def test_update_at_the_latest_version_stops_nothing(repo, session, install, tmp_path, monkeypatch):
    agent_helpers.write_index(tmp_path / "latest.json", **{__version__: "2026-10-01"})
    monkeypatch.setenv("LADO_UPDATE_INDEX", str(tmp_path / "latest.json"))
    start(repo, session)
    done = lado_cli("update", "--yes")
    assert (done.returncode, done.stdout) == (0, f"LADO {__version__} is the latest version.\n")
    assert not state.get_session(session).stopped_at
    assert loop.running(session)
    assert install.called() == []


def api(url: str, path: str, body: dict | None = None):
    """The server's answer to a GET, or with `body` a POST, as the UI sends them; None while
    it does not answer."""
    request = urllib.request.Request(
        f"{url}{path}",
        data=None if body is None else json.dumps(body).encode(),
        headers={
            "Authorization": f"Bearer {auth.token()}",
            "Content-Type": "application/json",
            "Origin": url,
        },
        method="GET" if body is None else "POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as answer:
            return answer.status, json.load(answer)
    except OSError:
        return None


def update_from_the_ui(url: str) -> tuple[dict, dict, dict]:
    """POST /api/update as the page does, then wait as U2 waits: for a server started after
    the one before, a result of this update that no longer runs and its lock released
    (`running` false: the result is written under the lock). The health before, the health
    after and the UpdateInfo after."""
    before = api(url, "/api/health")[1]
    status, started = api(url, "/api/update", {"to": NEW})
    assert status == 202

    def back():
        health = api(url, "/api/health")
        info = api(url, "/api/update")
        if not health or not info or info[1]["running"]:
            return None
        if health[1]["started_at"] <= before["started_at"]:
            return None
        last = info[1]["last"]
        if not last or last["id"] != started["id"] or last["outcome"] == "running":
            return None
        return health[1], info[1]

    after, info = agent_helpers.wait_for(back, "the server back after the update", "none", 120)
    return before, after, info


def test_the_ui_updates_lado_and_the_server_comes_back_on_the_new_version(repo, session, install):
    start(repo, session)
    url = server()["url"]
    before, after, info = update_from_the_ui(url)
    assert (before["version"], after["version"]) == (__version__, NEW)
    last = info["last"]
    assert (last["outcome"], last["from"], last["to"], last["database"]) == (
        "ok",
        __version__,
        NEW,
        "kept",
    )
    assert last["tail"][-1] == f"LADO {NEW} is ready. Reload open UI tabs."
    assert install.called() == [
        "--version",
        *resumes(
            f"start {repo} --name {session} --no-attach --wait-for-login",
            f"ui --no-open --port {server_run.running()['port']}",
        ),
    ]
    assert resumed(session) == 1


def test_the_ui_update_rolls_back_when_the_new_version_is_wrong(repo, session, install):
    start(repo, session)
    url = server()["url"]
    install.installs(
        f'[ "$1" = "{NEW}" ] && echo "{NEW}-broken" > "{install.version_file}" '
        f'|| echo "$1" > "{install.version_file}"'
    )
    before, after, info = update_from_the_ui(url)
    assert after["version"] == before["version"] == __version__  # the old one, restarted
    last = info["last"]
    assert last["outcome"] == "rolled_back"
    assert last["reason"] == f"LADO {NEW} did not install right: --version says {NEW}-broken"
    assert resumed(session) == 1
    assert info["running"] is False
