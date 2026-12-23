"""lado.self_update: the update's lock, log, result file, lado.db's backup and the rollback,
with a fake install (its `bin/lado` a shell script) and tmux replaced by a recorder."""

import contextlib
import dataclasses
import datetime
import fcntl
import json
import os
import re
import shlex
import sqlite3
import stat
import sys
from pathlib import Path

import pytest
from agent_helpers import OLD_MODE, OLD_MODE_VARIABLE, wheel

from lado import __version__, agent_client, runtime, self_update, server_start, state, update
from lado.cli import main

NEW = "99.0.0"
TOKEN = "s3cret-t0ken"
LOGIN_LINK = f"http://127.0.0.1:8123/?token={TOKEN}"
BROKEN_NEW = f'$([ "$1" = "{NEW}" ] && echo "$1-broken" || echo "$1")'  # only NEW is wrong


class Install:
    """A fake install of LADO in a prefix of the test's: its `bin/lado` writes each call
    down, says the version a file holds for `--version` and fails the calls `fails` names;
    its installer writes the version it is given into that file, and the test says what
    else it does."""

    def __init__(self, folder, monkeypatch):
        self.prefix = folder / "prefix"
        (self.prefix / "bin").mkdir(parents=True)
        self.version_file = folder / "installed-version"
        self.version_file.write_text(__version__)
        self.calls = folder / "calls"
        self.sockets_file = folder / "sockets"
        self.envs_file = folder / "envs"
        self.failing = folder / "failing"
        self.failing.write_text("")
        lado = self.prefix / "bin" / "lado"
        lado.write_text(
            "#!/bin/sh\n"
            f'echo "$*" >> "{self.calls}"\n'
            f'echo "$1 $LADO_TMUX_SOCKET" >> "{self.sockets_file}"\n'
            f'echo "$1 ${{{OLD_MODE_VARIABLE}-unset}} ${{LADO_STARTED_BY-unset}}"'
            f' >> "{self.envs_file}"\n'
            'if [ "$1" = "--version" ]; then\n'
            f'  echo "lado $(cat "{self.version_file}")"; exit 0\n'
            "fi\n"
            f'if grep -qx "$1" "{self.failing}"; then echo "$1 failed here"; exit 1; fi\n'
            'echo "ran $1"\n'
            # `lado ui` prints its login link, token included.
            f'[ "$1" = "ui" ] && echo "{LOGIN_LINK}"\n'
            "exit 0\n"
        )
        lado.chmod(0o755)
        self.installer = folder / "installer"
        self.installs("")
        monkeypatch.setenv("LADO_UPDATE_PREFIX", str(self.prefix))
        monkeypatch.setenv("LADO_UPDATE_INSTALLER", str(self.installer))

    def installs(self, script: str, version: str = '"$1"') -> None:
        """The installer: `script`, then the installed version is `version` ($1 is the
        version it was given)."""
        self.installer.write_text(
            f'#!/bin/sh\necho "installing lado==$1"\n{script}\n'
            f'echo {version} > "{self.version_file}"\n'
        )
        self.installer.chmod(0o755)

    def fails(self, command: str) -> None:
        with open(self.failing, "a") as file:
            file.write(command + "\n")

    def called(self) -> list[str]:
        return self.calls.read_text().splitlines() if self.calls.exists() else []

    def sockets(self, command: str = "start") -> list[str]:
        """The LADO_TMUX_SOCKET of each call of `command`."""
        lines = self.sockets_file.read_text().splitlines() if self.sockets_file.exists() else []
        return [line.split(" ", 1)[1] for line in lines if line.split(" ", 1)[0] == command]

    def envs(self) -> list[tuple[str, str, str]]:
        """Each call but `--version`: its command, the old mode's variable and
        LADO_STARTED_BY ("unset" for a variable not set)."""
        lines = self.envs_file.read_text().splitlines() if self.envs_file.exists() else []
        return [tuple(line.split(" ")) for line in lines if not line.startswith("--version")]


@pytest.fixture
def install(tmp_path, monkeypatch, published):
    published(**{NEW: "2026-10-04", __version__: "2026-10-01"})
    return Install(tmp_path, monkeypatch)


@pytest.fixture
def session(repo, fake_tmux):
    assert main(["start", str(repo), "--provider", "claude", "--name", "s", "--no-attach"]) == 0
    return "s"


def migrate_like_the_new_version(copy: bool = True) -> str:
    """Installer lines that move lado.db's schema on as a new LADO's migration would: first
    its copy backups/lado.db.schema-<the schema before> (none without `copy`), then the
    schema."""
    db = state.home() / "lado.db"
    folder = state.home() / "backups"
    code = (
        "import os, sqlite3; "
        f"c = sqlite3.connect('{db}'); "
        f"v = c.execute('PRAGMA user_version').fetchone()[0]; "
        + (
            f"os.makedirs('{folder}', exist_ok=True); "
            f"b = sqlite3.connect(os.path.join('{folder}', 'lado.db.schema-%d' % v)); "
            "c.backup(b); b.close(); "
            if copy
            else ""
        )
        + "c.execute('PRAGMA user_version = 999'); c.close()"
    )
    return f'if [ "$1" = "{NEW}" ]; then "{sys.executable}" -c "{code}"; fi'


def copy_path() -> Path:
    """The copy the migration of the new version writes (migrate_like_the_new_version)."""
    return state.home() / "backups" / f"lado.db.schema-{state.SCHEMA_VERSION}"


def listing() -> dict[str, bytes]:
    """backups/ by name and content: equal listings mean nothing was written there."""
    folder = state.home() / "backups"
    return {p.name: p.read_bytes() for p in folder.iterdir()} if folder.exists() else {}


def migrated(before: dict[str, bytes]) -> dict[str, bytes]:
    """backups/ as `before`, with only the copy the new version's migration wrote added."""
    return {**before, copy_path().name: copy_path().read_bytes()}


def plan_to(version: str = NEW) -> self_update.Plan:
    index = update.fetch_index()
    return self_update.plan(update.release(index, version), index)


def run(version: str = NEW, **kwargs) -> tuple[int, list[str]]:
    said = []
    code = self_update.run(plan_to(version), lambda text="", **_: said.append(text), **kwargs)
    return code, said


def result() -> update.Result:
    return update.read_result()


def test_a_cli_update_writes_its_log_and_a_result_with_its_own_tail(install, session, capsys):
    assert main(["update", "--yes"]) == 0
    out = capsys.readouterr().out
    log = (state.home() / "update.log").read_text()
    assert f"Upgrading: {install.installer} {NEW}\n" in out
    assert f"Upgrading: {install.installer} {NEW}\n" in log
    assert f"installing lado=={NEW}\n" in log  # the installer's output, also in the log
    assert "ran start\n" in log  # and the resumes'
    done = result()
    assert (done.outcome, done.from_, done.to, done.database) == ("ok", __version__, NEW, "kept")
    assert done.ended_at and done.started_at <= done.ended_at
    assert done.log == str(state.home() / "update.log")
    assert done.tail == log.splitlines()[-20:]
    assert done.tail[-1] == f"LADO {NEW} is ready."


def test_the_result_says_running_while_the_update_runs(install, session):
    seen = install.prefix.parent / "seen"
    install.installs(f'cp "{update.result_path()}" "{seen}"')
    assert run()[0] == 0
    during = json.loads(seen.read_text())
    assert (during["outcome"], during["ended_at"]) == ("running", None)
    assert during["started_at"] == result().started_at


def test_the_update_started_by_the_ui_keeps_its_id(install, session):
    assert run(id="u-1")[0] == 0
    assert result().id == "u-1"


def test_a_second_update_is_refused_and_keeps_the_first_ones_log_and_result(install, session):
    (state.home() / "update.log").write_text("the first update's log\n")
    update.write_result(update.Result("running", __version__, NEW, "2026-10-09T10:00:00+00:00"))
    with open(state.home() / "update.lock", "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        held.write("4242")
        held.flush()
        assert self_update.refusal(update.installer()).why == "an update is running, pid 4242"
        with pytest.raises(self_update.UpdateRefused, match="an update is running, pid 4242"):
            run()
    assert (state.home() / "update.log").read_text() == "the first update's log\n"
    assert result().outcome == "running"
    assert install.called() == []
    assert not state.get_session(session).stopped_at


def test_the_cli_refuses_an_update_while_one_runs(install, session, capsys):
    with open(state.home() / "update.lock", "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        held.write("4242")
        held.flush()
        assert main(["update", "--yes"]) == 1
    assert capsys.readouterr().err == "lado: an update is running, pid 4242\n"
    assert not state.get_session(session).stopped_at


def test_the_refusals_name_an_agent_and_another_install(install, tmp_path, monkeypatch):
    assert self_update.refusal(update.installer()) is None
    assert self_update.refusal(None).kind == self_update.NO_INSTALLER
    monkeypatch.setenv("LADO_AGENT", "w1")
    refused = self_update.refusal(update.installer())
    assert refused.why == 'lado update is for the human; agent "w1" cannot use it'


CONTAINER_LINE = "lado: LADO runs in a container: a new image updates it, not lado update\n"


def test_the_refusal_in_a_container_comes_after_an_agent_and_before_the_rest(install, monkeypatch):
    monkeypatch.setenv("LADO_CONTAINER", "1")
    for installer in (update.installer(), None):  # before NO_INSTALLER too
        refused = self_update.refusal(installer)
        assert refused.kind == self_update.CONTAINER
        assert refused.why == "LADO runs in a container: a new image updates it, not lado update"
    with open(state.home() / "update.lock", "a") as held:  # before RUNNING
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert self_update.refusal(update.installer()).kind == self_update.CONTAINER
    monkeypatch.setenv("LADO_AGENT", "w1")
    assert self_update.refusal(update.installer()).kind == self_update.AGENT


@pytest.mark.parametrize("args", [["--yes"], ["0.36.0"], ["--yes", NEW, "--id", "u-9"]])
def test_lado_update_in_a_container_refuses_at_once_and_stops_nothing(
    install, session, monkeypatch, tmp_path, capsys, args
):
    """The container's main process is the UI server: stopping it would kill the update.
    So the refusal comes before PyPI (a missing index would be another error), the lock,
    update.json, update.log and every stop."""
    monkeypatch.setenv("LADO_CONTAINER", "1")
    monkeypatch.setenv("LADO_UPDATE_INDEX", str(tmp_path / "missing.json"))
    stopped = []
    monkeypatch.setattr(self_update.runtime, "stop_session", lambda *a, **k: stopped.append(a))
    monkeypatch.setattr(self_update.server_run, "stop", lambda *a, **k: stopped.append(a))
    update.write_result(update.Result("ok", "0.1.0", __version__, "2026-10-09T10:00:00+00:00"))
    before = (state.home() / "update-result.json").read_text()
    capsys.readouterr()
    assert main(["update", *args]) == 1
    assert capsys.readouterr().err == CONTAINER_LINE
    assert stopped == [] and install.called() == []
    assert not state.get_session(session).stopped_at
    for name in ("update.json", "update.log"):
        assert not (state.home() / name).exists(), name
    lock = state.home() / "update.lock"  # `--id`'s result is written under the lock: no pid
    assert not lock.exists() or lock.read_text() == ""
    if "--id" in args:  # the UI's update learns why by its id
        done = result()
        assert (done.id, done.outcome, done.log) == ("u-9", "failed", None)
        assert done.reason.startswith("the update did not start: LADO runs in a container")
    else:
        assert (state.home() / "update-result.json").read_text() == before


def test_lado_update_inside_an_agent_in_a_container_is_the_agents_refusal(
    install, monkeypatch, capsys
):
    monkeypatch.setenv("LADO_CONTAINER", "1")
    monkeypatch.setenv("LADO_AGENT", "w1")
    assert main(["update", "--yes"]) == 1
    assert 'agent "w1" cannot use it' in capsys.readouterr().err


def test_the_update_writes_and_removes_nothing_in_backups(install, session):
    backups = state.home() / "backups"
    backups.mkdir()
    (backups / "lado.db.0.0.1").write_text("an older update's backup")
    (backups / f"lado.db.schema-{state.SCHEMA_VERSION - 1}").write_text("a migration's")
    before = listing()
    seen = install.prefix.parent / "seen"
    install.installs(f'ls "{backups}" > "{seen}"')
    code, said = run()
    assert code == 0
    assert seen.read_text().split() == sorted(before)  # nothing written before the installer
    assert listing() == before
    assert not any(line.startswith("Backed up") for line in said)


def test_a_wrong_version_rolls_back_and_restores_lado_db_when_its_schema_moved(install, session):
    install.installs(migrate_like_the_new_version(), version=BROKEN_NEW)
    before = listing()
    code, said = run()
    assert code == 1
    assert listing() == migrated(before)  # the copy stays
    # The old version again, with the same installer, then resumed on it.
    assert [c.split()[0] for c in install.called()] == ["--version", "--version", "start"]
    assert install.version_file.read_text().strip() == __version__
    done = result()
    assert done.outcome == "rolled_back"
    assert done.database == "restored"
    assert done.reason == f"LADO {NEW} did not install right: --version says {NEW}-broken"
    assert state.schema_version() == state.SCHEMA_VERSION
    assert f"Rolling back to LADO {__version__}: {done.reason}" in said
    assert f"Restored lado.db from {copy_path()}" in said
    with sqlite3.connect(state.home() / "lado.db") as db:
        assert db.execute("SELECT name FROM sessions").fetchall() == [("s",)]


def test_a_rollback_without_the_migrations_copy_keeps_the_new_version(
    install, session, monkeypatch, capsys
):
    monkeypatch.setattr(
        self_update.server_run, "running", lambda: {"host": "127.0.0.1", "port": 8123, "url": "u"}
    )
    monkeypatch.setattr(self_update.server_run, "stop", lambda: None)
    install.installs(migrate_like_the_new_version(copy=False))
    install.fails("ui")
    before = listing()
    code = self_update.run(plan_to(), print)
    assert code == 1
    done = result()
    assert done.outcome == "rollback_failed"
    assert done.reason == (
        f"the UI server did not start on LADO {NEW} (exit code 1); not rolled back: lado.db "
        f"has schema 999 and backups/ holds no lado.db.schema-{state.SCHEMA_VERSION} for "
        f"LADO {__version__}, so LADO {NEW} stays installed"
    )
    assert done.reason in capsys.readouterr().err
    # Installed once; the resumed session is not stopped and nothing is reinstalled.
    assert [c.split()[0] for c in install.called()] == ["--version", "start", "ui"]
    assert install.version_file.read_text().strip() == NEW
    assert state.schema_version() == 999
    assert listing() == before


def test_a_rollback_keeps_lado_db_when_its_schema_did_not_move(install, session):
    install.installs("", version=BROKEN_NEW)
    before = listing()
    assert run()[0] == 1
    done = result()
    assert (done.outcome, done.database) == ("rolled_back", "kept")
    assert listing() == before


def test_a_failed_reinstall_of_the_old_version_is_a_failed_rollback(install, session):
    install.installs(f'if [ "$1" = "{__version__}" ]; then exit 1; fi', version=BROKEN_NEW)
    before = listing()
    assert run()[0] == 1
    assert listing() == before
    done = result()
    assert done.outcome == "rollback_failed"
    assert done.reason.startswith(
        f"LADO {NEW} did not install right: --version says {NEW}-broken; "
        f"reinstalling LADO {__version__} failed (exit code 1)"
    )
    assert state.get_session(session).stopped_at  # nothing resumed on a broken install


def test_a_failed_installer_rolls_nothing_back_and_keeps_lado_db(install, session):
    install.installs("exit 3")
    before = listing()
    assert run()[0] == 1
    assert listing() == before
    done = result()
    assert (done.outcome, done.database) == ("failed", "kept")
    assert done.reason == "the installer failed (exit code 3)"
    assert [c.split()[0] for c in install.called()] == ["start"]  # resumed, no --version


def test_the_update_resumes_a_session_waiting_for_its_login(install, session, repo):
    """LADO's own resume: a supervisor whose CLI has no login waits for it, as at the
    container's start; a resume by hand is refused instead (runtime.start_session)."""
    install.installs("exit 3")
    run()
    [start] = install.called()
    assert start == f"start {repo} --name {session} --no-attach --wait-for-login"


def on_socket(session: str, socket: str | None) -> None:
    """The session's record as a start on tmux socket `socket` wrote it; None: as an earlier
    LADO, with no socket."""
    with state.connect() as db:
        if socket is None:
            db.execute(
                "UPDATE sessions SET environment = json_remove(environment, '$.LADO_TMUX_SOCKET')"
                " WHERE name = ?",
                (session,),
            )
        else:
            db.execute(
                "UPDATE sessions SET environment = json_set(environment, '$.LADO_TMUX_SOCKET', ?)"
                " WHERE name = ?",
                (socket, session),
            )


@pytest.mark.parametrize(
    "installs",
    [
        {"script": ""},  # updated
        {"script": "", "version": BROKEN_NEW},  # rolled back
        {"script": "exit 3"},  # the installer failed
    ],
)
def test_the_update_resumes_a_session_on_its_recorded_socket(install, session, installs):
    on_socket(session, "lado-a")
    install.installs(**installs)
    run()
    assert install.sockets() == ["lado-a"]
    assert state.get_session(session).environment["LADO_TMUX_SOCKET"] == "lado-a"


def test_a_session_without_a_recorded_socket_resumes_on_the_updater_s(install, session, capsys):
    on_socket(session, None)
    assert main(["update", "--yes"]) == 0
    assert install.sockets() == [os.environ["LADO_TMUX_SOCKET"]]
    assert (
        "Sessions started before LADO recorded their tmux socket are looked for on tmux "
        f'socket "{os.environ["LADO_TMUX_SOCKET"]}" only.\n'
    ) in capsys.readouterr().out


def test_a_failed_resume_names_the_session_s_socket_in_its_commands(install, session):
    on_socket(session, "lado-a")
    install.fails("start")
    code, said = run()
    assert code == 1
    command = f"LADO_TMUX_SOCKET=lado-a lado start {state.get_session(session).repo} --name s"
    assert f"lado: session s did not resume (exit code 1); resume it with {command}" in said
    assert result().sessions_failed == [{"name": "s", "command": command}]


def test_the_commands_by_hand_name_the_session_s_socket(install, session, repo):
    on_socket(session, "lado-a")
    assert f"LADO_TMUX_SOCKET=lado-a lado start {shlex.quote(str(repo))} --name s" in (
        plan_to().by_hand()
    )


def test_a_session_whose_tmux_is_gone_is_told_its_resume_command_with_its_socket(
    install, session, repo
):
    on_socket(session, "lado-a")
    runtime.tmux.kill_session(session)
    said = []
    self_update.print_plan(plan_to(), lambda text="", **_: said.append(text))
    assert (
        "Not running, its tmux session is gone: s; resume it with "
        f"LADO_TMUX_SOCKET=lado-a lado start {repo} --name s"
    ) in said


def test_an_unfinished_update_names_the_session_s_socket(install, session, repo):
    on_socket(session, "lado-a")
    update.write_pending(update.Pending({session: str(repo)}, None))
    runtime.stop_session(session)
    assert self_update.unfinished() == (
        "lado: an update did not finish: sessions s may be stopped; resume them with "
        f"LADO_TMUX_SOCKET=lado-a lado start {repo} --name s"
    )


def test_a_session_that_does_not_resume_is_partial_and_rolls_nothing_back(install, session):
    install.fails("start")
    before = listing()
    code, said = run()
    assert code == 1
    assert listing() == before
    done = result()
    assert done.outcome == "partial"
    sess = state.get_session(session)
    assert done.sessions_failed == [{"name": "s", "command": f"lado start {sess.repo} --name s"}]
    assert done.reason == "1 session did not resume"
    assert install.version_file.read_text().strip() == NEW


def test_a_server_that_does_not_come_up_on_the_new_version_rolls_back(
    install, session, monkeypatch
):
    monkeypatch.setattr(
        self_update.server_run, "running", lambda: {"host": "127.0.0.1", "port": 8123, "url": "u"}
    )
    monkeypatch.setattr(self_update.server_run, "stop", lambda: None)
    install.installs(migrate_like_the_new_version())
    install.fails("ui")
    before = listing()
    code, said = run()
    assert code == 1
    assert listing() == migrated(before)
    done = result()
    assert done.outcome == "rolled_back"
    assert done.reason == f"the UI server did not start on LADO {NEW} (exit code 1)"
    assert done.database == "restored"
    assert state.schema_version() == state.SCHEMA_VERSION
    calls = [c.split()[0] for c in install.called()]
    # New: --version, start, ui; the rollback stops what it started, then the old one.
    assert calls == ["--version", "start", "ui", "stop", "server", "--version", "start", "ui"]


def test_a_new_server_that_answers_with_another_version_rolls_back(install, session, monkeypatch):
    monkeypatch.setattr(
        self_update.server_run, "running", lambda: {"host": "127.0.0.1", "port": 8123, "url": "u"}
    )
    monkeypatch.setattr(self_update.server_run, "stop", lambda: None)
    monkeypatch.setattr(self_update.server_run, "health", lambda url: {"version": __version__})
    before = listing()
    assert run()[0] == 1
    assert listing() == before
    assert result().reason == (
        f"the UI server did not come up on LADO {NEW}: /api/health says {__version__}"
    )


def test_a_loop_that_does_not_end_in_the_rollback_leaves_lado_db_as_it_is(
    install, session, monkeypatch
):
    monkeypatch.setattr(
        self_update.server_run, "running", lambda: {"host": "127.0.0.1", "port": 8123, "url": "u"}
    )
    monkeypatch.setattr(self_update.server_run, "stop", lambda: None)
    waits = iter([True, False])  # the update's own wait, then the rollback's
    monkeypatch.setattr(self_update.loop, "wait_stopped", lambda s, timeout=None: next(waits))
    install.installs(migrate_like_the_new_version())
    install.fails("ui")
    before = listing()
    assert run()[0] == 1
    assert listing() == migrated(before)
    done = result()
    assert done.outcome == "rollback_failed"
    assert done.database is None
    assert done.reason.endswith(
        f"lado.db not restored: the session loop of s did not end; its backup is {copy_path()}"
    )
    assert state.schema_version() == 999


def test_the_restore_goes_through_sqlite_while_another_connection_holds_a_wal_frame(tmp_path):
    live, backup = tmp_path / "live.db", tmp_path / "backup.db"
    with sqlite3.connect(backup) as db:
        db.execute("CREATE TABLE t (x)")
        db.execute("INSERT INTO t VALUES ('old')")
    other = sqlite3.connect(live)
    other.execute("PRAGMA journal_mode = WAL")
    other.execute("PRAGMA wal_autocheckpoint = 0")
    other.execute("CREATE TABLE t (x)")
    other.execute("INSERT INTO t VALUES ('new')")
    other.commit()  # in lado.db-wal only, and `other` stays open
    assert (tmp_path / "live.db-wal").stat().st_size > 0
    self_update.restore(backup, live)
    other.close()
    with sqlite3.connect(live) as db:
        assert db.execute("SELECT x FROM t").fetchall() == [("old",)]


def test_nothing_is_imported_after_the_installer(install, session, monkeypatch):
    """The installer replaces the package under the running update: the rollback, the restore
    and the result must need no import (a new module would be the new version's, or none)."""

    class NoImports:
        def find_spec(self, name, path=None, target=None):
            raise ImportError(f"imported after the installer: {name}")

    real = self_update._install

    def install_then_forbid(*args):
        done = real(*args)
        sys.meta_path.insert(0, NoImports())
        return done

    monkeypatch.setattr(self_update, "_install", install_then_forbid)
    install.installs(migrate_like_the_new_version(), version=BROKEN_NEW)
    try:
        assert run()[0] == 1
    finally:
        sys.meta_path[:] = [f for f in sys.meta_path if not isinstance(f, NoImports)]
    assert (result().outcome, result().database) == ("rolled_back", "restored")


def test_an_unfinished_updates_mark_goes_once_none_of_its_sessions_is_stopped(
    install, session, capsys
):
    sess = state.get_session(session)
    update.write_pending(update.Pending({"s": sess.repo}, None))
    assert self_update.unfinished() is None  # s runs
    assert not update.pending_path().exists()


def test_the_login_token_stays_out_of_the_log_and_the_result(install, session, monkeypatch):
    """`lado ui` prints its login link: neither update.log nor the result's tail (which the UI
    shows) keeps the token, and the result is the owner's only."""
    monkeypatch.setattr(
        self_update.server_run, "running", lambda: {"host": "127.0.0.1", "port": 8123, "url": "u"}
    )
    monkeypatch.setattr(self_update.server_run, "stop", lambda: None)
    monkeypatch.setattr(self_update.server_run, "health", lambda url: {"version": NEW})
    assert run()[0] == 0
    log = (state.home() / "update.log").read_text()
    assert "http://127.0.0.1:8123/?token=…" in log
    assert TOKEN not in log
    assert TOKEN not in "\n".join(result().tail)
    assert stat.S_IMODE(update.result_path().stat().st_mode) == 0o600


def test_a_check_at_the_same_time_is_no_running_update(install):
    """Two looks at the lock at once (two server threads, the detached update's own check)
    do not take each other for an update: a look shares the lock, only an update holds it."""
    with open(state.home() / "update.lock", "a") as looking:
        fcntl.flock(looking, fcntl.LOCK_SH | fcntl.LOCK_NB)  # another look, now
        assert self_update.running_pid() is None
        assert self_update.refusal(update.installer()) is None


def test_an_update_of_the_ui_that_does_not_start_says_so_in_its_result(install, session):
    """The page waits for its id: a detached update that ends before it starts (here PyPI
    has no such version) writes a failed result with no log, and stops nothing."""
    assert main(["update", "--yes", "98.0.0", "--id", "u-9"]) == 1
    done = result()
    assert (done.id, done.outcome, done.log, done.to) == ("u-9", "failed", None, "98.0.0")
    assert done.reason == ("the update did not start: PyPI has no LADO 98.0.0; nothing was stopped")
    assert done.ended_at
    assert not (state.home() / "update.log").exists()
    assert not state.get_session(session).stopped_at


def test_an_update_of_the_ui_refused_by_a_running_one_writes_no_result(install, session):
    update.write_result(update.Result("running", __version__, NEW, "2026-10-09T10:00:00+00:00"))
    with open(state.home() / "update.lock", "a") as held:
        fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert main(["update", "--yes", NEW, "--id", "u-9"]) == 1
    assert (result().outcome, result().id) == ("running", None)  # the running one's


@pytest.mark.parametrize(
    "current, releases, to",
    [
        ("0.36.0", ["0.36.0", "0.37.0rc1"], None),
        ("0.37.0rc1", ["0.36.0", "0.37.0rc1", "0.37.0rc2"], "0.37.0rc2"),
    ],
)
def test_the_latest_plan_offers_a_release_candidate_only_to_a_pre_release(
    install, published, monkeypatch, current, releases, to
):
    import lado

    monkeypatch.setattr(lado, "__version__", current, raising=False)
    published(**{version: "2026-10-01" for version in releases})
    found = self_update.latest_plan()
    assert (found.to.version if found else None) == to


OLD = "0.1.0"
OLD_SCHEMA = state.SCHEMA_VERSION - 4
MADE = datetime.datetime(2026, 10, 20, 14, 3).timestamp()  # local time


@pytest.fixture
def older(install, published, tmp_path):
    """The index also has OLD, whose wheel says `schema` (OLD_SCHEMA by default); its file's
    dict overridden by `file`."""

    def publish(schema: int | None = OLD_SCHEMA, **file):
        published(
            **{
                NEW: "2026-10-04",
                __version__: "2026-10-01",
                OLD: [wheel(tmp_path / "wheels", schema, OLD, **file)],
            }
        )

    publish()
    return publish


@pytest.fixture
def two_sessions(repo, fake_tmux):
    """Sessions `app` and `web2`; backups/lado.db.schema-<OLD_SCHEMA> is lado.db as it was
    before `web2` was made, at that schema, made at MADE."""
    assert main(["start", str(repo), "--provider", "claude", "--name", "app", "--no-attach"]) == 0
    copy = state.home() / "backups" / f"lado.db.schema-{OLD_SCHEMA}"
    copy.parent.mkdir()
    state.copy_db(state.home() / "lado.db", copy)
    with contextlib.closing(sqlite3.connect(copy)) as db:
        db.execute(f"PRAGMA user_version = {OLD_SCHEMA}")
    os.utime(copy, (MADE, MADE))
    assert main(["start", str(repo), "--provider", "claude", "--name", "web2", "--no-attach"]) == 0
    return copy


def warning(copy) -> str:
    return (
        f"lado: WARNING: LADO {OLD} knows lado.db up to schema {OLD_SCHEMA}; lado.db has "
        f"schema {state.SCHEMA_VERSION}.\n"
        f"  lado.db goes back to {copy}, made 2026-10-20 14:03\n"
        f"  by the upgrade from schema {OLD_SCHEMA}. Everything LADO recorded since then is "
        "lost: sessions,\n"
        "  runs, gates, messages, projects, model servers, models, default models, git servers,\n"
        "  commit authors.\n"
        "  Repositories, worktrees and project folders stay on disk.\n"
        "  Sessions not in that copy are not started again: web2\n"
    )


TOKENS_STAY = "  Git server tokens stay on disk; remove them when you no longer need them:\n"


def saved_token(id: str) -> Path:
    """A token on disk for the git server `id`; its folder."""
    folder = state.home() / "git-servers" / id
    folder.mkdir(parents=True)
    (folder / "token").write_text("glpat-test")
    return folder


def test_a_copy_without_git_servers_names_every_token_that_stays(older, two_sessions, capsys):
    with contextlib.closing(sqlite3.connect(two_sessions)) as db:
        db.execute("DROP TABLE git_servers")
        db.commit()
    os.utime(two_sessions, (MADE, MADE))
    second, first = saved_token("3f9a0c12d4e5"), saved_token("0a1b2c3d4e5f")
    (state.home() / "git-servers" / "no-token").mkdir()
    found, err = plan_warning(capsys)
    assert found.restore.tokens == [first, second]
    assert f"{warning(two_sessions)}{TOKENS_STAY}    {first}\n    {second}\n" in err


def test_a_token_of_a_server_the_copy_has_is_not_named(older, two_sessions, capsys):
    with contextlib.closing(sqlite3.connect(two_sessions)) as db:
        db.execute(
            "INSERT INTO git_servers (id, address, host, kind) "
            "VALUES ('aaa', 'https://g.lan', 'g.lan', 'gitlab')"
        )
        db.commit()
    kept, left = saved_token("aaa"), saved_token("bbb")
    found, err = plan_warning(capsys)
    assert found.restore.tokens == [left]
    assert f"{TOKENS_STAY}    {left}\n" in err
    assert str(kept) not in err


def test_no_token_folder_no_line(older, two_sessions, capsys):
    found, err = plan_warning(capsys)
    assert found.restore.tokens == []
    assert "Git server tokens" not in err


def test_an_unreadable_folder_of_tokens_is_named_and_stops_nothing(
    older, two_sessions, capsys, monkeypatch
):
    saved_token("aaa")
    folder = state.home() / "git-servers"
    listdir = os.listdir

    def refuse(path="."):
        if Path(path) == folder:
            raise PermissionError(13, "Permission denied", str(path))
        return listdir(path)

    monkeypatch.setattr(self_update.os, "listdir", refuse)
    found, err = plan_warning(capsys)
    assert found.restore.tokens == [folder]
    assert f"{TOKENS_STAY}    {folder}\n" in err


KEYS_STAY = "  Model server keys stay on disk; remove them when you no longer need them:\n"


def saved_key(id: str) -> Path:
    """A key on disk for the server `id`; its folder."""
    folder = state.home() / "model-servers" / id
    folder.mkdir(parents=True)
    (folder / "key").write_text("sk-test")
    return folder


def plan_warning(capsys) -> tuple[self_update.Plan, str]:
    found = plan_to(OLD)
    capsys.readouterr()
    self_update.print_plan(found)
    return found, capsys.readouterr().err


def schema_of(path) -> int:
    with contextlib.closing(sqlite3.connect(path)) as db:
        return db.execute("PRAGMA user_version").fetchone()[0]


def test_a_plan_to_an_older_schema_says_what_it_loses(older, two_sessions, capsys):
    found = plan_to(OLD)
    assert found.restore == self_update.Restore(
        two_sessions, OLD_SCHEMA, state.SCHEMA_VERSION, "2026-10-20 14:03", ["web2"], []
    )
    capsys.readouterr()
    self_update.print_plan(found)
    err = capsys.readouterr().err
    assert warning(two_sessions) in err
    assert "may refuse" not in err
    assert "Model server keys" not in err


def test_a_copy_without_model_servers_names_every_key_that_stays(older, two_sessions, capsys):
    with contextlib.closing(sqlite3.connect(two_sessions)) as db:
        db.execute("DROP TABLE model_servers")
        db.commit()
    os.utime(two_sessions, (MADE, MADE))
    second, first = saved_key("bbb"), saved_key("aaa")
    found, err = plan_warning(capsys)
    assert found.restore.keys == [first, second]
    assert f"{warning(two_sessions)}{KEYS_STAY}    {first}\n    {second}\n" in err


def test_a_key_of_a_server_the_copy_has_is_not_named(older, two_sessions, capsys):
    with contextlib.closing(sqlite3.connect(two_sessions)) as db:
        db.execute(
            "INSERT INTO model_servers (id, name, folded, address, kind, apis)"
            " VALUES ('aaa', 'Lab', 'lab', 'http://lab:1234', 'lm-studio', '[]')"
        )
        db.commit()
    kept, left = saved_key("aaa"), saved_key("bbb")
    found, err = plan_warning(capsys)
    assert found.restore.keys == [left]
    assert f"{KEYS_STAY}    {left}\n" in err
    assert str(kept) not in err


def test_a_folder_without_a_key_is_not_named(older, two_sessions, capsys):
    (state.home() / "model-servers" / "aaa").mkdir(parents=True)
    found, err = plan_warning(capsys)
    assert found.restore.keys == []
    assert "Model server keys" not in err


def test_an_unreadable_folder_of_keys_is_named_and_stops_nothing(
    older, two_sessions, capsys, monkeypatch
):
    saved_key("aaa")
    folder = state.home() / "model-servers"
    listdir = os.listdir

    def refuse(path="."):
        if Path(path) == folder:
            raise PermissionError(13, "Permission denied", str(path))
        return listdir(path)

    monkeypatch.setattr(self_update.os, "listdir", refuse)
    found, err = plan_warning(capsys)
    assert found.restore.keys == [folder]
    assert f"{KEYS_STAY}    {folder}\n" in err


def by_hand_back(install, repo, copy) -> list[str]:
    """The commands by hand of the way back to OLD with sessions app and web2 (the copy
    has app only) and the UI server, from a venv with pip."""
    home = state.home().absolute()
    return [
        "lado stop app",
        "lado stop web2",
        "lado server stop",
        f"{install.prefix}/bin/pip install lado=={OLD}",
        f"rm -f {home}/lado.db-wal {home}/lado.db-shm && cp {copy} {home}/lado.db",
        f"lado start {shlex.quote(str(repo))} --name app",  # "My Repo"
        "lado ui",
    ]


@pytest.fixture
def by_hand(install, monkeypatch):
    """A venv's pip in the install's prefix, and a UI server."""
    pip = install.prefix / "bin" / "pip"
    pip.write_text("#!/bin/sh\n")
    pip.chmod(0o755)
    monkeypatch.setattr(self_update.server_run, "running", lambda: {"url": "u", "port": 8123})


@pytest.mark.parametrize("relative", [False, True])
def test_the_commands_by_hand_of_an_older_schema_put_the_copy_back(
    install, older, two_sessions, by_hand, repo, monkeypatch, relative
):
    """With paths absolute, also for a LADO_HOME relative to the folder LADO runs in (set
    after the plan: reading lado.db needs an absolute one, state.schema_version)."""
    expected = by_hand_back(install, repo, two_sessions)
    found = plan_to(OLD)
    if relative:
        home = state.home()
        monkeypatch.chdir(home.parent)
        monkeypatch.setenv("LADO_HOME", home.name)
        copy = Path(home.name) / "backups" / two_sessions.name
        found.restore = dataclasses.replace(found.restore, copy=copy)
    assert found.by_hand() == expected


def test_an_update_by_hand_to_an_older_schema_prints_the_way_back_and_stops_nothing(
    install, older, two_sessions, by_hand, repo, capsys, monkeypatch
):
    monkeypatch.delenv("LADO_UPDATE_INSTALLER")
    capsys.readouterr()
    assert main(["update", "--yes", OLD]) == 1
    out = capsys.readouterr().out
    lines = "".join(f"  {line}\n" for line in by_hand_back(install, repo, two_sessions))
    assert out.endswith("By hand:\n" + lines)
    assert install.called() == []
    assert not state.get_session("app").stopped_at
    assert schema_of(state.home() / "lado.db") == state.SCHEMA_VERSION


def test_a_plan_to_an_older_version_of_the_same_schema_warns_of_nothing(older, session, capsys):
    older(state.SCHEMA_VERSION)
    found = plan_to(OLD)
    assert found.restore is None
    capsys.readouterr()
    self_update.print_plan(found)
    assert "lado.db" not in capsys.readouterr().err


def test_the_commands_by_hand_of_the_same_schema_restore_nothing_and_start_all(
    install, older, two_sessions, by_hand, repo
):
    older(state.SCHEMA_VERSION)
    lines = plan_to(OLD).by_hand()
    assert not any(" cp " in line for line in lines)
    assert [line for line in lines if line.startswith("lado start")] == [
        f"lado start {shlex.quote(str(repo))} --name app",
        f"lado start {shlex.quote(str(repo))} --name web2",
    ]


def test_no_wheel_is_fetched_without_lado_db_or_for_an_update_forward(older, tmp_path):
    older(url=(tmp_path / "missing.whl").as_uri())
    assert state.schema_version() is None
    assert plan_to(OLD).restore is None  # no lado.db: the missing wheel is never asked for
    assert plan_to(NEW).restore is None


@pytest.mark.parametrize(
    "spoil, line",
    [
        (
            "copy",
            f"lado: LADO {OLD} needs lado.db at schema {OLD_SCHEMA}, and lado.db has schema "
            f"{state.SCHEMA_VERSION}; {{backups}} holds no lado.db.schema-{OLD_SCHEMA} to go back "
            "to (docs/install.md, Going back to an older version); nothing was stopped\n",
        ),
        (
            "wheel",
            f"lado: cannot learn which lado.db schema LADO {OLD} needs: lado-{OLD}-py3-none-any"
            ".whl does not match its sha256 on PyPI; nothing was stopped\n",
        ),
    ],
)
def test_an_update_to_an_older_schema_that_cannot_go_back_stops_nothing(
    install, older, two_sessions, capsys, monkeypatch, spoil, line
):
    if spoil == "copy":
        two_sessions.rename(two_sessions.with_name(f"lado.db.schema-{state.SCHEMA_VERSION}"))
    else:
        older(digests={"sha256": "0" * 64})
    stopped = []
    monkeypatch.setattr(self_update.runtime, "stop_session", lambda *a, **k: stopped.append(a))
    capsys.readouterr()
    assert main(["update", "--yes", OLD]) == 1
    assert capsys.readouterr().err == line.format(backups=state.home() / "backups")
    assert stopped == [] and install.called() == []
    assert not update.result_path().exists()
    with pytest.raises(runtime.LadoError):
        plan_to(OLD)


def test_an_update_to_an_older_schema_puts_the_copy_back_and_resumes_what_it_has(
    install, older, two_sessions, capsys
):
    kept = two_sessions.read_bytes()
    assert main(["update", "--yes", OLD]) == 0
    out = capsys.readouterr().out
    assert f"Restored lado.db from {two_sessions} (schema {OLD_SCHEMA})" in out
    live = state.home() / "lado.db"
    assert schema_of(live) == OLD_SCHEMA
    with sqlite3.connect(live) as db:
        assert db.execute("SELECT name FROM sessions").fetchall() == [("app",)]
    assert two_sessions.read_bytes() == kept  # the copy stays
    # A LADO before 0.44 has no --wait-for-login (argparse would refuse it with exit 2).
    starts = [c for c in install.called() if c.startswith("start")]
    assert [c.split()[-2:] for c in starts] == [["app", "--no-attach"]]
    done = result()
    assert (done.outcome, done.database) == ("ok", "restored")


def test_a_restore_that_fails_rolls_back_with_lado_db_as_it_was(
    install, older, two_sessions, monkeypatch
):
    def broken(source, target):
        raise sqlite3.OperationalError("disk I/O error")

    monkeypatch.setattr(self_update, "restore", broken)
    assert main(["update", "--yes", OLD]) == 1
    done = result()
    assert (done.outcome, done.database) == ("rolled_back", "kept")
    assert "disk I/O error" in done.reason
    assert state.schema_version() == state.SCHEMA_VERSION
    assert install.version_file.read_text().strip() == __version__


def test_an_old_version_that_fails_after_the_restore_is_rolled_back_restoring_nothing(
    install, older, two_sessions, monkeypatch
):
    monkeypatch.setattr(
        self_update.server_run, "running", lambda: {"host": "127.0.0.1", "port": 8123, "url": "u"}
    )
    monkeypatch.setattr(self_update.server_run, "stop", lambda: None)
    install.fails("ui")
    before = listing()
    assert main(["update", "--yes", OLD]) == 1
    done = result()
    assert (done.outcome, done.database) == ("rolled_back", "kept")
    assert install.version_file.read_text().strip() == __version__
    assert state.schema_version() == OLD_SCHEMA  # the version before migrates it on resume
    assert listing() == before


def test_a_copy_gone_before_the_restore_leaves_lado_db_and_backups_as_they_were(
    install, older, two_sessions
):
    """The plan saw the copy; it is gone by the restore: lado.db is not replaced by an empty
    database, and no empty file is made where the copy was."""
    found = plan_to(OLD)
    two_sessions.unlink()
    before = listing()
    kept = schema_of(state.home() / "lado.db")
    assert self_update.run(found, lambda *a, **k: None) == 1
    done = result()
    assert (done.outcome, done.database) == ("rolled_back", "kept")
    assert state.schema_version() == kept == state.SCHEMA_VERSION
    with contextlib.closing(sqlite3.connect(state.home() / "lado.db")) as db:
        assert db.execute("SELECT name FROM sessions ORDER BY name").fetchall() == [
            ("app",),
            ("web2",),
        ]
    assert listing() == before


def test_a_copy_gone_before_the_rollbacks_restore_is_a_failed_rollback(
    install, session, monkeypatch
):
    monkeypatch.setattr(
        self_update.server_run, "running", lambda: {"host": "127.0.0.1", "port": 8123, "url": "u"}
    )
    monkeypatch.setattr(self_update.server_run, "stop", lambda: None)
    # The new version migrates; reinstalling the old one, the copy goes.
    install.installs(
        migrate_like_the_new_version()
        + f'\nif [ "$1" = "{__version__}" ]; then rm -f "{copy_path()}"; fi'
    )
    install.fails("ui")
    assert run()[0] == 1
    done = result()
    assert done.outcome == "rollback_failed"
    assert "lado.db not restored: " in done.reason
    assert state.schema_version() == 999  # not an empty database
    assert not copy_path().exists()


def test_a_loop_that_does_not_end_in_a_rollback_with_nothing_to_restore_names_no_backup(
    install, session, monkeypatch
):
    monkeypatch.setattr(
        self_update.server_run, "running", lambda: {"host": "127.0.0.1", "port": 8123, "url": "u"}
    )
    monkeypatch.setattr(self_update.server_run, "stop", lambda: None)
    waits = iter([True, False])
    monkeypatch.setattr(self_update.loop, "wait_stopped", lambda s, timeout=None: next(waits))
    install.fails("ui")
    assert run()[0] == 1
    done = result()
    assert done.outcome == "rollback_failed"
    assert done.reason.endswith("lado.db not restored: the session loop of s did not end")


def _held_check(seen) -> str:
    """Installer lines that write to `seen` whether the server's lock is held."""
    code = "import fcntl, sys; fcntl.flock(open(sys.argv[1], 'a'), fcntl.LOCK_EX | fcntl.LOCK_NB)"
    lock = state.home() / "server.lock"
    return (
        f'"{sys.executable}" -c "{code}" "{lock}" 2>/dev/null'
        f' && echo free > "{seen}" || echo held > "{seen}"'
    )


@pytest.fixture
def ui_ran(monkeypatch):
    """A UI server ran before the update; the new one answers with the new version."""
    info = {"host": "127.0.0.1", "port": 8123, "url": "u"}
    stopped = []
    monkeypatch.setattr(self_update.server_run, "running", lambda: info)
    monkeypatch.setattr(self_update.server_run, "stop", lambda: stopped.append(1) or info)
    monkeypatch.setattr(self_update.server_run, "health", lambda url: {"version": NEW})
    return stopped


def test_the_server_stays_down_while_the_update_installs(install, session, ui_ran):
    seen = install.prefix.parent / "seen"
    install.installs(_held_check(seen))
    assert run()[0] == 0
    assert seen.read_text().strip() == "held"
    assert not server_start.held(state.home())  # let go for the resume


def test_without_a_server_the_update_keeps_one_from_starting(install, session):
    """No server ran at the plan: the stopping sessions' end hooks in `server` mode must
    not start one of the old version, which would outlive the install."""
    seen = install.prefix.parent / "seen"
    install.installs(_held_check(seen))
    assert run()[0] == 0
    assert seen.read_text().strip() == "held"
    assert not server_start.held(state.home())  # let go for the resume


def in_mode(session: str, mode: str | None) -> None:
    """The session's record as an older LADO's start wrote it, with the mode `mode` of its
    agents under the old variable; None: with no mode."""
    key = f"$.{OLD_MODE_VARIABLE}"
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


ONE_WAY = "red until lado update resumes every session the one way"
RED = pytest.mark.xfail(strict=True, reason=ONE_WAY)


@pytest.mark.xfail(strict=True, reason=ONE_WAY)
@pytest.mark.parametrize("recorded", [OLD_MODE, None, "server"], ids=["old", "none", "server"])
@pytest.mark.parametrize(
    "installs",
    [
        {"script": ""},  # updated
        {"script": "", "version": BROKEN_NEW},  # rolled back
        {"script": "exit 3"},  # the installer failed
    ],
    ids=["updated", "rolled-back", "failed"],
)
def test_the_update_resumes_every_session_with_the_updater_s_environment_as_it_is(
    install, session, monkeypatch, recorded, installs
):
    in_mode(session, recorded)
    monkeypatch.delenv(OLD_MODE_VARIABLE, raising=False)
    install.installs(**installs)
    run()
    assert {mode for command, mode, _ in install.envs() if command == "start"} == {"unset"}


@pytest.mark.parametrize(
    "recorded",
    [
        pytest.param(OLD_MODE, id="old", marks=RED),
        pytest.param(None, id="none", marks=RED),
        pytest.param("server", id="server"),
    ],
)
def test_every_session_resumes_after_the_server(install, session, ui_ran, recorded):
    """Its `lado start` would otherwise start a server of its own, on LADO's default
    address, before `lado ui` brings back the one that ran."""
    in_mode(session, recorded)
    assert run()[0] == 0
    assert [c.split()[0] for c in install.called()] == ["--version", "ui", "start"]


@pytest.mark.xfail(strict=True, reason=ONE_WAY)
def test_the_server_resumes_first_on_a_release_whose_agents_reach_it():
    assert self_update._server_first(None)
    assert self_update._server_first(self_update.SERVER_DEFAULT_SINCE)
    assert self_update._server_first("0.52.0")
    assert not self_update._server_first("0.51.0")


@pytest.mark.parametrize(
    "recorded, updater",
    [
        pytest.param(OLD_MODE, None, id="old-unset", marks=RED),
        pytest.param(OLD_MODE, OLD_MODE, id="old-old"),
        pytest.param("server", None, id="server-unset"),
        pytest.param("server", OLD_MODE, id="server-old", marks=RED),
    ],
)
def test_a_failed_resume_s_command_names_no_mode(
    install, session, repo, monkeypatch, recorded, updater
):
    in_mode(session, recorded)
    if updater:
        monkeypatch.setenv(OLD_MODE_VARIABLE, updater)
    else:
        monkeypatch.delenv(OLD_MODE_VARIABLE, raising=False)
    install.fails("start")
    code, said = run()
    assert code == 1
    command = f"lado start {repo} --name s"
    assert f"lado: session s did not resume (exit code 1); resume it with {command}" in said
    assert result().sessions_failed == [{"name": "s", "command": command}]
    assert runtime.resume_command(state.get_session(session)) == command


# A release before `server` became LADO's default mode (self_update.SERVER_DEFAULT_SINCE).
BEFORE_DEFAULT = "0.50.0"


@pytest.fixture
def before_default(install, published, tmp_path, monkeypatch):
    """The index also has BEFORE_DEFAULT, at lado.db's schema; a UI server ran, and comes
    back on it."""
    published(
        **{
            NEW: "2026-10-04",
            __version__: "2026-10-01",
            BEFORE_DEFAULT: [wheel(tmp_path / "wheels", state.SCHEMA_VERSION, BEFORE_DEFAULT)],
        }
    )
    info = {"host": "127.0.0.1", "port": 8123, "url": "u"}
    monkeypatch.setattr(self_update.server_run, "running", lambda: info)
    monkeypatch.setattr(self_update.server_run, "stop", lambda: info)
    monkeypatch.setattr(self_update.server_run, "health", lambda url: {"version": BEFORE_DEFAULT})


@pytest.mark.parametrize(
    "updater",
    [
        pytest.param(None, id="unset", marks=RED),
        pytest.param(OLD_MODE, id="old"),
        pytest.param("server", id="server", marks=RED),
    ],
)
def test_an_update_to_a_release_before_the_default_resumes_by_that_release_s_rules(
    install, session, before_default, monkeypatch, updater
):
    """Its `lado start` gets the updater's environment as it is, and runs its sessions as
    that release does; the server comes back after them."""
    in_mode(session, "server")
    if updater:
        monkeypatch.setenv(OLD_MODE_VARIABLE, updater)
    else:
        monkeypatch.delenv(OLD_MODE_VARIABLE, raising=False)
    assert run(BEFORE_DEFAULT)[0] == 0
    started = {mode for command, mode, _ in install.envs() if command == "start"}
    assert started == {updater or "unset"}
    assert [c.split()[0] for c in install.called()] == ["--version", "start", "ui"]


@pytest.mark.parametrize(
    "version, updater",
    [
        pytest.param(BEFORE_DEFAULT, None, id="before-unset", marks=RED),
        pytest.param(BEFORE_DEFAULT, OLD_MODE, id="before-old", marks=RED),
        pytest.param(NEW, None, id="new-unset", marks=RED),
        pytest.param(NEW, OLD_MODE, id="new-old"),
    ],
)
def test_the_plan_of_an_update_says_nothing_about_modes(
    install, session, before_default, monkeypatch, version, updater
):
    in_mode(session, OLD_MODE)
    if updater:
        monkeypatch.setenv(OLD_MODE_VARIABLE, updater)
    else:
        monkeypatch.delenv(OLD_MODE_VARIABLE, raising=False)
    said = []
    self_update.print_plan(plan_to(version), lambda text="", **_: said.append(text))
    said += plan_to(version).by_hand()
    shown = "\n".join(said)
    assert said and not re.search(r"\bmodes?\b", shown) and OLD_MODE_VARIABLE not in shown


def test_a_server_mode_session_resumes_after_the_server(install, session, ui_ran):
    """Its `lado start` would otherwise start a server of its own, on LADO's default
    address, before `lado ui` brings back the one that ran; the updater's own mode (none
    here) does not decide."""
    in_mode(session, agent_client.SERVER)
    assert run()[0] == 0
    assert [c.split()[0] for c in install.called()] == ["--version", "ui", "start"]


def test_a_server_mode_session_resumes_after_the_server_when_the_install_failed(
    install, session, ui_ran
):
    in_mode(session, agent_client.SERVER)
    install.installs("exit 1")
    assert run()[0] == 1
    assert [c.split()[0] for c in install.called()] == ["ui", "start"]


def test_a_default_mode_session_resumes_before_the_server_whatever_the_updater_s_mode(
    install, session, ui_ran, monkeypatch
):
    monkeypatch.setenv(agent_client.MODE_VARIABLE, agent_client.SERVER)
    assert run()[0] == 0
    assert [c.split()[0] for c in install.called()] == ["--version", "start", "ui"]


@pytest.mark.parametrize(
    "recorded, updater, resumed",
    [
        (agent_client.SERVER, None, agent_client.SERVER),
        (agent_client.INPROCESS, agent_client.SERVER, agent_client.INPROCESS),
        (None, agent_client.SERVER, agent_client.INPROCESS),
        (agent_client.SERVER, agent_client.SERVER, agent_client.SERVER),
    ],
)
@pytest.mark.parametrize(
    "installs",
    [
        {"script": ""},  # updated
        {"script": "", "version": BROKEN_NEW},  # rolled back
        {"script": "exit 3"},  # the installer failed
    ],
)
def test_the_update_resumes_each_session_in_the_mode_it_recorded(
    install, session, monkeypatch, recorded, updater, resumed, installs
):
    in_mode(session, recorded)
    if updater:
        monkeypatch.setenv(agent_client.MODE_VARIABLE, updater)
    install.installs(**installs)
    run()
    assert {mode for command, mode, _ in install.envs() if command == "start"} == {resumed}


@pytest.mark.parametrize(
    "updater, prefix",
    [(agent_client.INPROCESS, "LADO_AGENT_API=server "), (None, "")],
)
def test_a_failed_resume_names_the_session_s_mode_when_the_updater_s_start_takes_another(
    install, session, monkeypatch, updater, prefix
):
    """A `server`-mode session: an updater with LADO_AGENT_API=inprocess names its mode;
    one without the variable, whose start takes `server` mode, names none."""
    in_mode(session, agent_client.SERVER)
    if updater:
        monkeypatch.setenv(agent_client.MODE_VARIABLE, updater)
    else:
        monkeypatch.delenv(agent_client.MODE_VARIABLE)
    install.fails("start")
    code, said = run()
    assert code == 1
    command = f"{prefix}lado start {state.get_session(session).repo} --name s"
    assert f"lado: session s did not resume (exit code 1); resume it with {command}" in said
    assert result().sessions_failed == [{"name": "s", "command": command}]


@pytest.mark.parametrize(
    "recorded, printing, prefix",
    [
        (agent_client.SERVER, agent_client.INPROCESS, "LADO_AGENT_API=server "),
        (agent_client.INPROCESS, agent_client.SERVER, "LADO_AGENT_API=inprocess "),
        (agent_client.SERVER, agent_client.SERVER, ""),
        (agent_client.INPROCESS, agent_client.INPROCESS, ""),
        (None, agent_client.SERVER, ""),
        # A printing process without the variable starts in `server` mode, the default.
        (agent_client.SERVER, None, ""),
        (agent_client.INPROCESS, None, "LADO_AGENT_API=inprocess "),
    ],
)
def test_the_resume_command_names_a_mode_not_the_printing_process_s(
    install, session, repo, monkeypatch, recorded, printing, prefix
):
    in_mode(session, recorded)
    if printing:
        monkeypatch.setenv(agent_client.MODE_VARIABLE, printing)
    else:
        monkeypatch.delenv(agent_client.MODE_VARIABLE)
    sess = state.get_session(session)
    assert runtime.resume_command(sess) == f"{prefix}lado start {repo} --name s"


@pytest.mark.parametrize(
    "recorded, updater, resumed, order",
    [
        (agent_client.SERVER, None, agent_client.INPROCESS, ["start", "ui"]),
        (agent_client.INPROCESS, None, agent_client.INPROCESS, ["start", "ui"]),
        (agent_client.SERVER, agent_client.INPROCESS, agent_client.INPROCESS, ["start", "ui"]),
        (agent_client.INPROCESS, agent_client.SERVER, agent_client.SERVER, ["ui", "start"]),
    ],
)
def test_an_update_to_a_release_before_the_default_resumes_in_the_updater_s_mode_or_inprocess(
    install, session, before_default, monkeypatch, recorded, updater, resumed, order
):
    """The way back gives back the old behaviour: `inprocess`, unless the updater's own
    environment names a mode; the server first when that mode is `server`."""
    in_mode(session, recorded)
    if updater:
        monkeypatch.setenv(agent_client.MODE_VARIABLE, updater)
    else:
        monkeypatch.delenv(agent_client.MODE_VARIABLE)
    assert run(BEFORE_DEFAULT)[0] == 0
    assert {mode for command, mode, _ in install.envs() if command == "start"} == {resumed}
    assert [c.split()[0] for c in install.called()] == ["--version", *order]


def test_the_first_release_of_the_default_resumes_each_session_in_its_recorded_mode(
    install, session, published, tmp_path, monkeypatch
):
    """From a later LADO (the final after its RC) it is a way back: the index gives that
    release's wheel, at lado.db's schema."""
    first = self_update.SERVER_DEFAULT_SINCE
    published(
        **{
            __version__: "2026-10-01",
            first: [wheel(tmp_path / "wheels", state.SCHEMA_VERSION, first)],
        }
    )
    in_mode(session, agent_client.SERVER)
    monkeypatch.setenv(agent_client.MODE_VARIABLE, agent_client.INPROCESS)
    run(first)
    assert {mode for command, mode, _ in install.envs() if command == "start"} == {"server"}


def test_a_failed_resume_on_a_release_before_the_default_names_no_mode(
    install, session, before_default, repo, monkeypatch
):
    """Its command runs on that release from the updater's shell: unset there means
    `inprocess`, as the update resumed it."""
    in_mode(session, agent_client.SERVER)
    monkeypatch.delenv(agent_client.MODE_VARIABLE)
    install.fails("start")
    code, said = run(BEFORE_DEFAULT)
    assert code == 1
    command = f"lado start {repo} --name s"
    assert f"lado: session s did not resume (exit code 1); resume it with {command}" in said
    assert result().sessions_failed == [{"name": "s", "command": command}]


@pytest.mark.parametrize(
    "updater, line",
    [
        (
            None,
            f"The sessions resume in inprocess mode: LADO {BEFORE_DEFAULT} runs its agents so "
            "unless LADO_AGENT_API says otherwise.",
        ),
        (agent_client.SERVER, "The sessions resume in server mode, as LADO_AGENT_API says."),
    ],
)
def test_the_plan_of_an_update_to_a_release_before_the_default_names_the_sessions_mode(
    install, session, before_default, monkeypatch, updater, line
):
    in_mode(session, agent_client.SERVER)
    if updater:
        monkeypatch.setenv(agent_client.MODE_VARIABLE, updater)
    else:
        monkeypatch.delenv(agent_client.MODE_VARIABLE)
    said = []
    self_update.print_plan(plan_to(BEFORE_DEFAULT), lambda text="", **_: said.append(text))
    assert line in said
    said.clear()
    self_update.print_plan(plan_to(NEW), lambda text="", **_: said.append(text))
    assert not any(text.startswith("The sessions resume in") for text in said)
    # By hand, each session's start runs on that release from the same shell.
    assert f"lado start {shlex.quote(state.get_session(session).repo)} --name s" in (
        plan_to(BEFORE_DEFAULT).by_hand()
    )


def test_the_resume_command_names_the_socket_then_the_mode(install, session, repo):
    on_socket(session, "lado-a")
    in_mode(session, agent_client.SERVER)
    assert runtime.resume_command(state.get_session(session), quoted=True) == (
        f"LADO_TMUX_SOCKET=lado-a LADO_AGENT_API=server lado start {shlex.quote(str(repo))} "
        "--name s"
    )


@pytest.mark.parametrize(
    "installs",
    [
        {"script": ""},  # updated
        {"script": "", "version": BROKEN_NEW},  # rolled back
        {"script": "exit 3"},  # the installer failed
    ],
)
@pytest.mark.parametrize("mode", [agent_client.SERVER, agent_client.INPROCESS])
def test_the_update_s_own_commands_say_who_starts_a_server(
    install, session, ui_ran, monkeypatch, installs, mode
):
    """`lado ui` and each session's `lado start`, which may start the server: labelled
    `update`, in a variable a LADO before the label ignores. Never the installer's."""
    in_mode(session, mode)
    monkeypatch.delenv("LADO_STARTED_BY", raising=False)
    install.installs(**installs)
    run()
    labels = {(command, by) for command, _, by in install.envs() if command in ("start", "ui")}
    assert labels == {("start", "update"), ("ui", "update")}
    assert "LADO_STARTED_BY" not in os.environ
