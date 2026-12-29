"""Helpers for tests that run real agent processes: integration (fake agent) and live tests;
`launched`, `cut_off`, `window_closed` and `stop_while_typing` also for unit tests."""

import atexit
import contextlib
import errno
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import zipfile
from collections.abc import Mapping
from pathlib import Path

import pytest
import yaml

from lado import agent_env, interpreter, log, loop, runtime, state, tmux

# The variable that chose where an agent's hooks and `lado mcp` reached LADO before LADO
# kept one way, and its value for the agent's own process: LADO reads neither now. An agent
# launched so by an older LADO still has them. Spelled in parts so that the check for
# leftover words finds them only in LADO's history.
OLD_MODE_VARIABLE = "LADO_AGENT_" + "API"
OLD_MODE = "in" + "process"


def bytes_name(folder: Path, raw: bytes, text: str = "s") -> Path:
    """A file whose name is `raw`, bytes that are no UTF-8, written in `folder`; the test
    is skipped where the file system takes no such name (macOS's APFS: EILSEQ), as no user
    there can have one."""
    path = folder / os.fsdecode(raw)
    try:
        path.write_text(text)
    except OSError as error:
        if error.errno != errno.EILSEQ:
            raise
        pytest.skip(f"the file system takes no name that is not UTF-8: {error.strerror}")
    return path


def cut_off(recipient: str) -> str:
    """The refusal of a message whose delivery a session's end cut off."""
    return (
        f"The session stopped before this message reached {recipient}, so it was not "
        "delivered. Send it again after Resume."
    )


def window_closed(recipient: str) -> str:
    """The refusal of a message to an agent whose window was closed in a running session."""
    return (
        f"{recipient}'s window is closed, so the message did not reach it. LADO will mark "
        f"{recipient} stopped shortly and tell you the message was not delivered."
    )


def stop_while_typing(monkeypatch, session: str) -> None:
    """Under fake_tmux: the session stops as a message is typed, which then fails as it does
    on a tmux server with other sessions."""

    def typed(*_):
        runtime.stop_session(session)
        raise tmux.TmuxError(f"can't find session: {session}")

    monkeypatch.setattr(tmux, "send_text", typed)


def fake_logs(session: str, agent: str) -> Path:
    """Where the fake agent keeps its inputs.jsonl and seen.json (fake_provider.py):
    outside its config folder, which LADO removes when the agent stops."""
    return state.home() / "fake-agents" / session / agent


def paused(session: str, agent: str, n: int) -> bool:
    """Whether the fake agent's n-th `pause` began (fake_agent.py)."""
    return (fake_logs(session, agent) / f"paused-{n}").exists()


def release(session: str, agent: str, n: int) -> None:
    """Let the fake agent's n-th `pause` end (fake_agent.py), or end at once when it comes."""
    (fake_logs(session, agent) / f"release-{n}").touch()


def unreceived(session: str, agent: str) -> int:
    """How many messages to the agent it has not received yet (state.UNRECEIVED): what a
    finish or stop now would drop."""
    with state.connect() as db:
        return db.execute(
            "SELECT count(*) FROM messages WHERE session = ? AND recipient = ?"
            f" AND {state.UNRECEIVED}",
            (session, agent, *state.UNRECEIVED_ARGS),
        ).fetchone()[0]


def settled(session: str, agent: str) -> bool:
    """Whether the agent is idle and every message to it has left LADO's queue (none
    pending or sent): its turn is over and so is all the turn owes it. Wait for this, not
    for idle, before a human command that follows another turn, or before reading "the
    last message" to the agent. Idle alone is not enough: at a turn's end the hook queues
    the reminder of a human message answered in no chat before it marks the agent idle,
    and the reminder makes it busy again a moment later. The fake agent runs only what is
    typed into its window: a command that reaches it mid-turn, in a LADO tool's result, is
    text to it and never runs (LAD-284). A delivered message whose body was never read is
    taken: the fake agent reads bodies only when told to."""
    found = state.get_agent(session, agent)
    if found is None or found.status != state.IDLE:
        return False
    with state.connect() as db:
        return not db.execute(
            "SELECT 1 FROM messages WHERE session = ? AND recipient = ? AND state IN (?, ?)",
            (session, agent, state.PENDING, state.SENT),
        ).fetchone()


def launched(call: tuple) -> tuple[dict[str, str], list[str]]:
    """The environment and the command of an agent's window, from a recorded
    `tmux.new_session` or `tmux.new_window` call (the `fake_tmux` fixture)."""
    cmd = call[-1]
    prefix = interpreter.run_module("lado.agent_env")
    assert cmd[: len(prefix)] == prefix
    file, *argv = cmd[len(prefix) :]
    return json.loads(Path(file).read_text()), argv


def provider_launch(cli, agent, sess, spec, notice: str | None = None):
    """The provider `cli`'s launch of `agent` written into its config folder, as a launch
    writes it before the CLI's config is settled (base.prepare, Provider.write_launch): its
    Launch. The spec gets its folder's git folders where it has none, as lado.runtime gives
    them; the CLI's commands at the place run in the spec's environment (else this
    process's) with the launch's variables."""
    import dataclasses

    from lado.providers import base, gitpaths

    if spec.git is None:
        spec = dataclasses.replace(spec, git=gitpaths.folders(Path(agent.cwd)))
    bundle = base.prepare(cli, agent, sess, spec, notice)
    env = {**(spec.environ or os.environ), **bundle.launch.env}
    return cli.write_launch(bundle, base.config_path(agent), Path(agent.cwd), env)


def claude_prompt(argv: list[str]) -> str:
    """The system prompt a Claude Code agent's argv appends, read from its file."""
    return Path(argv[argv.index("--append-system-prompt-file") + 1]).read_text()


def forget_tasks(session: str) -> None:
    """Delete the task messages LADO queued for the session's workers (runtime.spawn_worker),
    as if each worker got and read its task before the test: a unit test of messages then
    sees only its own."""
    with state.connect() as db:
        db.execute(
            "DELETE FROM messages WHERE session = ? AND sender = ? AND summary = 'your task'",
            (session, state.LADO),
        )


_template: Path | None = None  # the first repo made by this process, copied for the next ones

# git config that keeps git from starting gc or maintenance in the background after a command.
NO_MAINTENANCE = {"gc.auto": "0", "maintenance.auto": "false"}


def no_maintenance_env(environ: dict[str, str]) -> dict[str, str]:
    """`environ` plus GIT_CONFIG_* entries that apply NO_MAINTENANCE to every git command."""
    env = dict(environ)
    count = int(env.get("GIT_CONFIG_COUNT", "0"))
    for key, value in NO_MAINTENANCE.items():
        env[f"GIT_CONFIG_KEY_{count}"], env[f"GIT_CONFIG_VALUE_{count}"] = key, value
        count += 1
    env["GIT_CONFIG_COUNT"] = str(count)
    return env


# An agent's shell has these set (its session, its LADO home, its tmux): the tests run there
# as is, and nothing of theirs reaches the agent's LADO, also not from a subprocess. LADO's
# image sets LADO_CONTAINER, LADO_REPOS and LADO_ENV_DIR, compose LADO_LISTEN and
# LADO_PUBLIC_HOST: a test that wants one sets it itself.
AGENT_SHELL = (
    "LADO_AGENT",
    "LADO_SESSION",
    "LADO_HOME",
    "LADO_TMUX_SOCKET",
    "TMUX",
    "LADO_CONTAINER",
    "LADO_REPOS",
    "LADO_ENV_DIR",
    "LADO_LISTEN",
    "LADO_PUBLIC_HOST",
)


def without_agent_launch(environ: Mapping[str, str]) -> dict[str, str]:
    """`environ` without AGENT_SHELL, and without what the launch of the agent whose shell
    the tests run in set (agent_env.LAUNCH_VARS, the list included) but its TMPDIR. The test
    run's environment reaches the agents the tests start: one would take the outer agent's
    variables for its own (a Claude agent's CLAUDE_CODE_TMPDIR, a model server's key), and
    agent_env.without_launch would drop a TMPDIR a test sets. TMPDIR stays: the run's
    temporary files belong in the agent's own temporary folder."""
    launch = {*environ.get(agent_env.LAUNCH_VARS, "").split(","), agent_env.LAUNCH_VARS}
    dropped = (set(AGENT_SHELL) | launch) - {"TMPDIR"}
    return {k: v for k, v in environ.items() if k not in dropped}


PRIVATE_URL = "https://example.invalid/acme/private"  # reached only through private_access


def private_access(local: str, url: str = PRIVATE_URL) -> dict[str, str]:
    """Variables that let git reach the https `url` (which resolves nowhere) as the local
    repository `local`, by a url.<local>.insteadOf entry numbered after the process's own
    GIT_CONFIG_* entries: put in a layer of variables (the outside folder, a project's
    secrets), they stand for the access a token gives, so a git call reaches `url` only
    when it got that layer."""
    count = int(os.environ.get("GIT_CONFIG_COUNT", "0"))
    return {
        "GIT_CONFIG_COUNT": str(count + 1),
        f"GIT_CONFIG_KEY_{count}": f"url.{local}.insteadOf",
        f"GIT_CONFIG_VALUE_{count}": url,
    }


def install_kit(folder: Path) -> str:
    """Install the kit in `folder` as `lado kits add <folder>` would, in the test's LADO_HOME
    (read in place, no question); its name, from its kit.yaml. The same folder again is no
    error."""
    name = yaml.safe_load((folder / "kit.yaml").read_text())["name"]
    if not state.add_kit(state.InstalledKit(name, folder=str(folder))):
        assert state.get_kit(name).folder == str(folder), f"another {name} is installed"
    return name


def git(folder: str | Path, *args: str) -> str:
    """git in `folder` as an agent or the human runs it (LADO's own git, git_workspace, runs
    only the commands it needs); its output stripped. A failure raises, with git's words."""
    done = subprocess.run(
        ["git", "-C", str(folder), *args], capture_output=True, text=True, check=False
    )
    if done.returncode:
        raise AssertionError(f"git {' '.join(args)}: {done.stderr.strip()}")
    return done.stdout.strip()


def lado_git(command: list[str], env: Mapping[str, str] | None) -> tuple[list[str], object]:
    """A git command LADO ran (lado.trusted_git.argv): its arguments after `-C <folder>`, and
    the environment it ran on without the GIT_COMMON_DIR of a content command's replaced
    folder (None: the process's, as for any other command)."""
    if env is not None and "GIT_COMMON_DIR" in env:
        env = {k: v for k, v in env.items() if k != "GIT_COMMON_DIR"}
        env = None if env == dict(os.environ) else env
    return command[command.index("-C") + 2 :], env


def git_version() -> tuple[int, ...]:
    """The git on PATH's version, as (major, minor)."""
    words = subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.split()
    return tuple(int(n) for n in words[2].split(".")[:2] if n.isdigit())


def init_repo(path: Path) -> Path:
    """A git repo with one empty commit on main, and a committer for agents that commit.

    Most tests need one; git runs only for the first, the others are copies of it."""
    global _template
    if _template is None:
        _template = Path(tempfile.mkdtemp(prefix="lado-test-repo-"), "repo")
        atexit.register(shutil.rmtree, _template.parent, ignore_errors=True)
        _template.mkdir()
        git = ["git", "-C", str(_template)]
        subprocess.run([*git, "init", "-q", "-b", "main"], check=True)
        subprocess.run([*git, "config", "user.name", "LADO test"], check=True)
        subprocess.run([*git, "config", "user.email", "test@lado.invalid"], check=True)
        # No background gc or maintenance: it would hold lock files while we copy the repo.
        for key, value in NO_MAINTENANCE.items():
            subprocess.run([*git, "config", key, value], check=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "init"], check=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    # A lock file is a git process at work, gone by the time a copy would need it.
    shutil.copytree(_template, path, symlinks=True, ignore=shutil.ignore_patterns("*.lock"))
    return path


def publish(work: Path, files: dict[str, str], tag: str | None = None) -> str:
    """Commit `files` in the repo `work` (made by init_repo), tag the commit, push it to a
    bare repo beside it (created on first use) and return the bare repo's file:// URL."""
    git = ["git", "-C", str(work)]
    for name, text in files.items():
        (work / name).parent.mkdir(parents=True, exist_ok=True)
        (work / name).write_text(text)
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "publish"], check=True)
    if tag:
        subprocess.run([*git, "tag", tag], check=True)
    remote = work.with_name(work.name + ".git")
    if not remote.exists():
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remote)], check=True)
    subprocess.run([*git, "push", "-q", "--tags", str(remote), "main"], check=True)
    return remote.as_uri()


def pypi_index(**releases) -> dict:
    """PyPI's JSON of lado with these releases: version -> its upload day (YYYY-MM-DD), or
    the list of its files' dicts."""
    files = {
        version: [{"upload_time_iso_8601": f"{day}T10:00:00.000Z", "yanked": False}]
        if isinstance(day, str)
        else day
        for version, day in releases.items()
    }
    return {"info": {"name": "lado"}, "releases": files}


def wheel(path: Path, schema: int | None, version: str = "0.1.0", **file) -> dict:
    """A wheel of lado in the folder `path` whose lado/state.py holds `SCHEMA_VERSION =
    <schema>` (no such line with None), and its file as PyPI's index lists it (a `file://`
    URL, its sha256); `file` sets or overrides keys of that dict."""
    path.mkdir(parents=True, exist_ok=True)
    name = f"lado-{version}-py3-none-any.whl"
    written = path / name
    source = '"""lado.db."""\n\n'
    if schema is not None:
        source += f"SCHEMA_VERSION = {schema}\n"
    with zipfile.ZipFile(written, "w") as zipped:
        zipped.writestr("lado/__init__.py", f'__version__ = "{version}"\n')
        zipped.writestr("lado/state.py", source)
    digest = hashlib.sha256(written.read_bytes()).hexdigest()
    return {
        "packagetype": "bdist_wheel",
        "filename": name,
        "url": written.as_uri(),
        "digests": {"sha256": digest},
        "upload_time_iso_8601": "2026-10-01T10:00:00.000Z",
        "yanked": False,
        **file,
    }


def write_index(path: Path, **releases) -> Path:
    """A local index for LADO_UPDATE_INDEX: pypi_index(**releases) in `path`."""
    path.write_text(json.dumps(pypi_index(**releases)))
    return path


def spoil_snapshot(session: str, run: str, text: str = "{not json") -> None:
    """Give a run a flow snapshot this LADO cannot read, as a bad row or an older LADO's
    flow format would."""
    with state.connect() as db:
        db.execute(
            "UPDATE runs SET snapshot = ? WHERE session = ? AND name = ?", (text, session, run)
        )


def database() -> bytes:
    """The bytes of lado.db with its WAL folded in: equal bytes mean nothing was written in
    between. Not through state.connect(), which refuses an older schema."""
    path = state.home() / "lado.db"
    db = sqlite3.connect(path)
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    db.close()
    return path.read_bytes()


def check_no_secret_in_db(home: Path, secret: str) -> None:
    """`secret` is in none of the bytes of lado.db and its side files in `home`, read while
    the session's processes may still use them. When the last connection closes, SQLite moves
    the WAL into lado.db and deletes lado.db-wal and lado.db-shm: so the side files are read
    first, one that is gone is skipped (no check before the read, which would only move the
    race), and lado.db, which then holds the WAL's pages, last; it must exist."""
    for name in ("lado.db-wal", "lado.db-shm", "lado.db"):
        try:
            data = (home / name).read_bytes()
        except FileNotFoundError:
            if name == "lado.db":
                raise
            continue
        assert secret.encode() not in data, f"the secret is in {home / name}"


def previous_schema() -> None:
    """Turn the LADO_HOME database back to SCHEMA_VERSION - 1, as an older LADO left it.
    Undoes the last step of state.MIGRATIONS: change it with each new migration."""
    schema_before(state.SCHEMA_VERSION)


def schema_before(version: int) -> None:
    """Turn the LADO_HOME database back to the version before `version` (13 at the oldest),
    undoing the steps of state.MIGRATIONS from the latest on. Step 22 changes only data that
    cannot come back (the needs it drops): undoing it sets the version alone."""
    assert state.MIGRATIONS[46] == [state.SESSIONS_ENVIRONMENT]
    assert state.MIGRATIONS[45] == [state.AGENT_REQUESTS_TABLE, state.AGENTS_TURN_AT]
    assert state.MIGRATIONS[44] == [state.DROP_GITHUB_TAKEOVER]
    assert state.MIGRATIONS[43] == [state.COMMIT_AUTHOR_TABLE, *state.PROJECTS_AUTHOR]
    assert state.MIGRATIONS[42] == [state.GITHUB_TAKEOVER_TABLE]
    assert state.MIGRATIONS[41] == state.GIT_SERVERS_AUTHOR
    assert state.MIGRATIONS[40] == [state.GIT_SERVERS_TABLE]
    assert state.MIGRATIONS[39] == [state.MESSAGES_READ_REMINDED, state.OLD_MESSAGES_READ_REMINDED]
    assert state.MIGRATIONS[38] == state.MODELS_BY_ID
    assert state.MIGRATIONS[37] == [state.MODEL_SERVERS_TABLE, state.MODELS_TABLE_38]
    assert state.MIGRATIONS[36] == [state.SESSIONS_POWER]
    assert state.MIGRATIONS[35] == state.AGENTS_MODEL
    assert state.MIGRATIONS[34] == [state.AGENTS_WINDOW_AT, state.AGENTS_WINDOWS_OPENED]
    assert state.MIGRATIONS[33] == [state.PROJECT_VARIABLES_TABLE]
    assert state.MIGRATIONS[32] == [state.SESSIONS_PROJECT]
    assert state.MIGRATIONS[31] == [state.PROJECTS_TABLE]
    assert state.MIGRATIONS[30] == [state.GATES_ANSWER_NOTE]
    assert state.MIGRATIONS[29] == [state.GATES_CLOSED_EVENT, state.gates_closed_events]
    assert state.MIGRATIONS[28] == [state.SESSIONS_RESUME_AT_START]
    assert state.MIGRATIONS[27] == [state.SESSIONS_TITLE]
    assert state.MIGRATIONS[26] == [
        state.USAGE,
        state.USAGE_TIME,
        state.usage_from_history,
        *state.USAGE_TRIGGERS,
    ]
    assert state.MIGRATIONS[25] == state.RECOMMENDATION
    assert state.MIGRATIONS[24] == [state.AGENTS_READ_ONLY]
    assert state.MIGRATIONS[23] == [state.MESSAGES_PRINTED]
    assert state.MIGRATIONS[22] == [state.closed_runs_without_needs]
    assert state.MIGRATIONS[21] == [state.GATES_NOTE]
    assert state.MIGRATIONS[20] == state.ARTIFACTS_TABLES
    assert state.MIGRATIONS[19] == state.AGENTS_RESUME
    assert state.MIGRATIONS[18] == [state.MESSAGES_CHANNEL]
    assert state.MIGRATIONS[17] == state.KITS_TABLE
    assert state.MIGRATIONS[16] == state.MARKETPLACES_TABLE
    assert state.MIGRATIONS[15] == [state.AGENTS_WAITING_FOR]
    assert state.MIGRATIONS[14] == state.NOTES_STEP
    assert state.MIGRATIONS[13] == state.EVENTS_JOURNAL
    assert state.MIGRATIONS[12] == state.MESSAGES_HUMAN
    assert 13 <= version <= state.SCHEMA_VERSION == 47
    with state.connect() as db:
        db.execute("ALTER TABLE sessions DROP COLUMN environment")
        if version == 47:
            db.execute("PRAGMA user_version = 46")
            return
        db.execute("DROP TABLE agent_requests")
        db.execute("ALTER TABLE agents DROP COLUMN turn_at")
        if version == 46:
            db.execute("PRAGMA user_version = 45")
            return
        db.execute(state.GITHUB_TAKEOVER_TABLE)
        if version == 45:
            db.execute("PRAGMA user_version = 44")
            return
        db.execute("DROP TABLE commit_author")
        for column in ("author_name", "author_email"):
            db.execute(f"ALTER TABLE projects DROP COLUMN {column}")
        if version == 44:
            db.execute("PRAGMA user_version = 43")
            return
        db.execute("DROP TABLE github_takeover")
        if version == 43:
            db.execute("PRAGMA user_version = 42")
            return
        for column in ("author_name", "author_email"):
            db.execute(f"ALTER TABLE git_servers DROP COLUMN {column}")
        if version == 42:
            db.execute("PRAGMA user_version = 41")
            return
        db.execute("DROP TABLE git_servers")
        if version == 41:
            db.execute("PRAGMA user_version = 40")
            return
        db.execute("ALTER TABLE messages DROP COLUMN read_reminded")
        if version == 40:
            db.execute("PRAGMA user_version = 39")
            return
        db.execute("DROP TABLE cli_defaults")
        db.execute("ALTER TABLE models RENAME TO models_39")
        db.execute(state.MODELS_TABLE_38)
        db.execute(
            "INSERT INTO models (folded, name, cli, model, server, created_at)"
            " SELECT folded, name, cli, model, server, created_at FROM models_39"
        )
        db.execute("DROP TABLE models_39")
        if version == 39:
            db.execute("PRAGMA user_version = 38")
            return
        db.execute("DROP TABLE models")
        db.execute("DROP TABLE model_servers")
        if version == 38:
            db.execute("PRAGMA user_version = 37")
            return
        db.execute("ALTER TABLE sessions DROP COLUMN power")
        if version == 37:
            db.execute("PRAGMA user_version = 36")
            return
        for column in ("model", "model_source", "model_detail"):
            db.execute(f"ALTER TABLE agents DROP COLUMN {column}")
        for column in ("effort", "effort_source", "effort_detail"):
            db.execute(f"ALTER TABLE agents DROP COLUMN {column}")
        if version == 36:
            db.execute("PRAGMA user_version = 35")
            return
        db.execute("ALTER TABLE agents DROP COLUMN window_at")
        if version == 35:
            db.execute("PRAGMA user_version = 34")
            return
        db.execute("DROP TABLE project_variables")
        if version == 34:
            db.execute("PRAGMA user_version = 33")
            return
        db.execute("ALTER TABLE sessions DROP COLUMN project")
        if version == 33:
            db.execute("PRAGMA user_version = 32")
            return
        db.execute("DROP TABLE projects")
        if version == 32:
            db.execute("PRAGMA user_version = 31")
            return
        db.execute("ALTER TABLE gates DROP COLUMN answer_note")
        if version == 31:
            db.execute("PRAGMA user_version = 30")
            return
        db.execute("ALTER TABLE gates DROP COLUMN closed_event")
        if version == 30:
            db.execute("PRAGMA user_version = 29")
            return
        db.execute("ALTER TABLE sessions DROP COLUMN resume_at_start")
        if version == 29:
            db.execute("PRAGMA user_version = 28")
            return
        db.execute("ALTER TABLE sessions DROP COLUMN title")
        if version == 28:
            db.execute("PRAGMA user_version = 27")
            return
        for source in state.USAGE_SOURCES:
            db.execute(f"DROP TRIGGER usage_from_{source.name}")
        db.execute("DROP TABLE usage")  # its index with it
        if version == 27:
            db.execute("PRAGMA user_version = 26")
            return
        for statement in state.RECOMMENDATION:
            table, column = statement.split()[2], statement.split()[5]
            db.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
        if version == 26:
            db.execute("PRAGMA user_version = 25")
            return
        db.execute("ALTER TABLE agents DROP COLUMN read_only")
        if version == 25:
            db.execute("PRAGMA user_version = 24")
            return
        db.execute("ALTER TABLE messages DROP COLUMN printed_at")
        if version == 24:
            db.execute("PRAGMA user_version = 23")
            return
        if version == 23:
            db.execute("PRAGMA user_version = 22")
            return
        db.execute("ALTER TABLE gates DROP COLUMN note_id")
        if version <= 21:
            for table in state.JOURNALED_V21:
                for op in state.ALL_OPS:
                    db.execute(f"DROP TRIGGER changes_{table}_{op}")
            db.execute("DROP TABLE attachments")
            db.execute("DROP TABLE artifact_records")
            db.execute("DROP TABLE artifacts")
        if version <= 20:
            db.execute("ALTER TABLE agents DROP COLUMN resume_at")
            db.execute("ALTER TABLE agents DROP COLUMN resumes")
        if version <= 19:
            db.execute("ALTER TABLE messages DROP COLUMN channel")
        if version <= 18:
            for op in state.ALL_OPS:
                db.execute(f"DROP TRIGGER changes_kits_{op}")
            db.execute("DROP TABLE kits")
        if version <= 17:
            for op in state.ALL_OPS:
                db.execute(f"DROP TRIGGER changes_marketplaces_{op}")
            db.execute("DROP TABLE marketplaces")
        if version <= 16:
            db.execute("ALTER TABLE agents DROP COLUMN waiting_for")
        if version <= 15:
            for statement in state.NOTES_STEP:
                column = statement.split("ADD COLUMN ")[1].split()[0]
                db.execute(f"ALTER TABLE notes DROP COLUMN {column}")
        if version <= 14:
            db.execute("DROP TRIGGER changes_events_insert")
        if version == 13:
            for statement in state.MESSAGES_HUMAN:
                column = statement.split("ADD COLUMN ")[1].split()[0]
                db.execute(f"ALTER TABLE messages DROP COLUMN {column}")
        db.execute(f"PRAGMA user_version = {version - 1}")


def refuse_unless_isolated() -> None:
    """These tests start and kill tmux servers and agents: never let them near a live LADO."""
    home = state.home().resolve()
    if not home.is_relative_to(Path(tempfile.gettempdir()).resolve()):
        pytest.exit(f"agent tests need LADO_HOME in a temp dir, not {home}", returncode=2)
    if not re.fullmatch(r"lado-test-[0-9a-f]{8}", tmux.socket()):
        pytest.exit(f"agent tests need a test tmux socket, not {tmux.socket()}", returncode=2)


# How long to wait for an agent before failing. Generous: a wait ends as soon as its check is
# true, and the tests run in parallel, often beside other agents' checks on a loaded machine,
# where starting an agent (Python processes, `lado mcp` among them with the MCP library) can
# take seconds.
TIMEOUT = 30


def wait_for(check, what: str, session: str, timeout: float = TIMEOUT, interval: float = 0.02):
    """Poll `check` until it returns something true, and return that."""
    deadline = time.monotonic() + timeout
    while not (result := check()):
        if time.monotonic() > deadline:
            pytest.fail(
                f"timed out after {timeout:g}s waiting for {what}; {last_state(session)}\n"
                f"{diagnostics(session)}"
            )
        time.sleep(interval)
    return result


def check_loop_ended_by_stop(session: str) -> None:
    """The session's latest line in loop.log says its loop ended for `lado stop`. Either
    reason counts: stop kills the tmux session, then marks the session stopped, and the loop
    may see either first."""
    path = state.home() / "loop.log"
    prefix = f" {session}: "
    lines = [
        line.split(prefix, 1)[1]
        for line in (path.read_text().splitlines() if path.exists() else [])
        if prefix in line
    ]
    last = lines[-1] if lines else "nothing"
    if last not in [f"loop ended: {reason}" for reason in (loop.STOPPED, loop.TMUX_GONE)]:
        pytest.fail(f"loop.log, last line of {session}: {last}")


def notification(session: str, agent: str, native: str, lado_hook: list[str]) -> subprocess.Popen:
    """`agent`'s hook of `native` as a notification (`--class notification`, one attempt of
    2 s), started as its CLI starts it with the argv `lado_hook` of `lado hook` (the fake
    agent's, which knows the fake providers and starts a server that does): a process of
    its own with the test's environment, the launch's token and its queue. `wait()` for
    its end."""
    from lado import agent_client, agent_queue, agent_token
    from lado.providers import base

    me = state.get_agent(session, agent)
    env = {
        **os.environ,
        agent_token.VARIABLE: agent_token.mint(session, agent, me.instance),
        agent_queue.VARIABLE: str(base.queue_path(me)),
    }
    ids = ("--session", session, "--agent", agent, "--instance", me.instance)
    hook = [*lado_hook, native, *ids, "--class", agent_client.NOTIFICATION]
    process = subprocess.Popen(
        hook, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, env=env, text=True
    )
    process.stdin.write("{}")
    process.stdin.close()
    return process


def take_down():
    """Stop any `lado server` of the test's LADO_HOME and hold its lock (server_run.keep_down),
    so that no agent's hook or `lado mcp` starts one on demand (lado.server_start): the open
    lock file, held until it is closed. A hook reads the lock as a server starting
    (lado.server_start.starting): it tries again within its budget, and what it queues
    waits as `starting`. Its failure shows the end of server.log: what a server that would
    not end was doing."""
    from lado.server import run as server_run

    try:
        return server_run.keep_down()[0]
    except runtime.LadoError as error:
        log = state.home_path() / "server.log"
        tail = log.read_text(errors="replace").splitlines()[-40:] if log.is_file() else []
        said = "".join(f"\n  {line}" for line in tail)
        pytest.fail(
            f"the test's lado server did not stay down: {error}"
            + (f"\nthe end of {log}:{said}" if tail else "")
        )


# The start of the line a server writes when it ends itself past its stop's limit
# (lado.server.run._overran), the threads' stacks after it.
FORCED_END = "lado: the LADO server did not finish its stop in"


def forced_end() -> str | None:
    """What server.log of the test's LADO_HOME holds from a server's forced end on (its line
    and the stacks), or None."""
    log = state.home_path() / "server.log"
    text = log.read_text(errors="replace") if log.is_file() else ""
    at = text.find(FORCED_END)
    return text[at:] if at >= 0 else None


@contextlib.contextmanager
def held_down():
    """`take_down` for the time of the block; nothing to hold when the test deleted its
    LADO_HOME, as no server starts for a home that is gone."""
    if not state.home_path().is_dir():
        yield
        return
    lock = take_down()
    try:
        yield
    finally:
        lock.close()


@contextlib.contextmanager
def kept_down():
    """`held_down` with the update's lock held too, as `lado update` keeps the server down: a
    dying agent's hook then queues its event at once instead of waiting its budget for a
    server it reads as starting (lado.server_start.kept_down), so a teardown's leftover
    sweep does not find it still running."""
    if not state.home_path().is_dir():
        yield
        return
    from lado import self_update

    update_lock = self_update.take_lock()
    try:
        with held_down():
            yield
    finally:
        if update_lock is not None:
            update_lock.close()


def loops(session: str) -> list[str]:
    """Who runs the session's passes: the server's pid while its thread holds the session's
    lock (lado.server.run's keeper), else nobody."""
    # A home that is gone has no lock file, and no look at one makes it again (state.home).
    if not (state.home_path() / "loop" / f"{session}.lock").exists() or not loop.running(session):
        return []
    from lado.server import run as server_run

    info = server_run.running()
    return [str(info["pid"])] if info else ["the server, stopping"]


# The processes that hold a session's lock for the test (end_loop), ended at the test's end.
_holders: list = []

# A holder's code: the session's lock is open among its inherited files; it lets go of it as
# soon as the session is stopped (or its row is gone), as the session's loop would, so that
# a stop does not wait for it.
_HOLDER = """
import sys, time
from lado import state
session, until = sys.argv[1], time.monotonic() + float(sys.argv[2])
while time.monotonic() < until:
    sess = state.get_session(session)
    if sess is None or sess.stopped_at:
        break
    time.sleep(0.02)
"""


def end_loop(session: str) -> None:
    """End the server's thread of the session's passes and keep its passes from running, so
    that no process but the test's hands a message over, until the session is stopped: the
    session's lock is held by a process of the test's own, which lets go of it at the stop,
    as the loop would. Each try changes the session's record (a key no one reads), which
    ends the thread at its next pass, and takes the lock as soon as it is let go, before the
    keeper's next look gives it to a new thread; a new thread that took it first ends the
    same way at the next try."""
    deadline = time.monotonic() + TIMEOUT
    tries = 0
    while (held := loop.take_lock(session)) is None:
        if time.monotonic() > deadline:
            pytest.fail(f"the server's thread of {session} still runs after {TIMEOUT:g}s")
        tries += 1
        with state.connect() as db:
            db.execute(
                "UPDATE sessions SET environment = json_set(environment, '$.LADO_TEST_TRY', ?)"
                " WHERE name = ?",
                (str(tries), session),
            )
        until = time.monotonic() + loop.stop_ceiling()
        while time.monotonic() < until and (held := loop.take_lock(session)) is None:
            time.sleep(0.005)
        if held is not None:
            break
    with held:  # the holder's copy of the open lock stays, and with it the lock
        holder = subprocess.Popen(
            [sys.executable, "-c", _HOLDER, session, str(TIMEOUT * 4)],
            pass_fds=(held.fileno(),),
            env=os.environ,
        )
    _holders.append(holder)


def release_loops() -> None:
    """End the processes that hold a session's lock for the test (end_loop)."""
    while _holders:
        holder = _holders.pop()
        holder.kill()
        holder.wait(10)


def last_state(session: str) -> str:
    """One line: each agent's status and the last messages with their delivery state."""
    agents = ", ".join(f"{a.name} {a.status}" for a in state.list_agents(session)) or "none"
    messages = ", ".join(
        f"{m.sender} → {m.recipient} [{m.state}] {m.title!r}"
        for m in state.list_messages(session)[-5:]
    )
    return f"agents: {agents}; messages: {messages or 'none'}"


def keep_evidence(session: str, folder: Path, secrets: tuple[str, ...] = ()) -> Path:
    """Copy into `folder` what shows why an agent test failed: `lado log` of the session,
    hooks.log, server.log, each agent's config folder and where it worked, and each tmux
    window's screen with its scrollback. Takes what is still there: a stopped session has no
    windows left.
    Each of `secrets` (e.g. an endpoint's key) is replaced by `<redacted>` in every file kept."""
    _copy_evidence(session, folder)
    for secret in filter(None, secrets):
        for path in folder.rglob("*"):
            if path.is_file() and not path.is_symlink():
                data = path.read_bytes()
                if secret.encode() in data:
                    path.write_bytes(data.replace(secret.encode(), b"<redacted>"))
    return folder


def _copy_evidence(session: str, folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    feed = log.Feed(session).read() if state.get_session(session) else []
    (folder / "lado-log.txt").write_text("".join(f"{log.format_entry(e)}\n" for e in feed))
    # server.log names who started each `lado server` of the home (`--started-by`).
    for name in ["hooks.log", "server.log"]:
        if (state.home() / name).exists():
            shutil.copy(state.home() / name, folder / name)
    configs = state.home() / "agents" / session
    if configs.is_dir():
        # A Codex agent's folder is its CODEX_HOME: links into Codex's install (kept as
        # links), and clones Codex may change while the copy runs (named, the rest kept).
        try:
            shutil.copytree(configs, folder / "agents", symlinks=True)
        except shutil.Error as exc:
            missed = "".join(f"{src}: {why}\n" for src, _, why in exc.args[0])
            (folder / "agents-not-copied.txt").write_text(missed)
    (folder / "agents.txt").write_text(
        "".join(
            f"{a.name} {a.role} {a.status} cwd {a.cwd} branch {a.branch} "
            f"provider {a.provider} config {configs / a.name}\n"
            for a in state.list_agents(session)
        )
    )
    screens = folder / "screens"
    screens.mkdir()
    try:
        windows = tmux.run("list-windows", "-t", f"={session}", "-F", "#{window_name}").split()
        for window in windows:
            screen = tmux.run("capture-pane", "-p", "-S", "-2000", "-t", f"{session}:{window}")
            (screens / f"{window}.txt").write_text(screen)
    except tmux.TmuxError as exc:
        (screens / "error.txt").write_text(f"{exc}\n")


def diagnostics(session: str) -> str:
    """The agents' windows, the hook log and the messages, to see why a wait failed."""
    out = []
    for agent in state.list_agents(session):
        out.append(f"--- {agent.name} ({agent.status})")
        try:
            out.append(tmux.capture(session, agent.name).rstrip())
        except tmux.TmuxError as exc:
            out.append(str(exc))
    log = state.home() / "hooks.log"
    if log.exists():
        out += ["--- hooks.log", log.read_text()]
    out.append("--- messages")
    out += [
        f"{m.sender} -> {m.recipient} [{m.state}] {m.title!r} {m.body[:200]!r}"
        for m in state.list_messages(session)
    ]
    out.append("--- events")
    out += [f"{e.agent}: {e.kind} {e.detail}" for e in state.list_events(session)]
    return "\n".join(out)


def bare_remote(folder: Path, branches: tuple[str, ...] = ("develop", "release/1.2")) -> str:
    """A bare repository `folder`/app.git with `main` (its HEAD) and `branches`, each a
    commit past main; its file:// URL. The remote of the clone tests (lado.clone)."""
    work = init_repo(folder / "app-work")
    git = ["git", "-C", str(work)]
    for name in branches:
        subprocess.run([*git, "checkout", "-q", "-b", name, "main"], check=True)
        subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", name], check=True)
    subprocess.run([*git, "checkout", "-q", "main"], check=True)
    remote = folder / "app.git"
    subprocess.run(["git", "clone", "-q", "--bare", str(work), str(remote)], check=True)
    return remote.as_uri()


# A stand-in for git's network commands (clone, ls-remote); every other command is the real
# git's. Each call is a line in $FAKE_GIT_LOG: its args, pid, session, whether stdin is a
# terminal, its environment and the pid of a child it keeps (its process group's), but
# when it fails. By $FAKE_GIT: `slow` prints clone progress, then waits; `fail` prints
# $FAKE_GIT_STDERR and exits 128; `ok` clones as `slow` prints, then ends its child and
# exits 0, leaving nothing; `slow-clone` is `slow` for a clone only, ls-remote the real git's.
FAKE_GIT = """#!{python}
import json, os, subprocess, sys, time
args = sys.argv[1:]
mode = os.environ.get("FAKE_GIT")
faked = (["clone"],) if mode == "slow-clone" else (["clone"], ["ls-remote"])
if args[:1] not in faked:
    os.execv({real!r}, [{real!r}, *args])
failing = mode == "fail"
quiet = {{"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}}
child = None if failing else subprocess.Popen(["sleep", "60"], **quiet)
log = os.environ.get("FAKE_GIT_LOG")
if log:
    with open(log, "a") as out:
        out.write(json.dumps({{
            "args": args, "pid": os.getpid(), "sid": os.getsid(0), "tty": os.isatty(0),
            "env": dict(os.environ), "child": child and child.pid,
        }}) + "\\n")
if failing:
    sys.stderr.write(os.environ.get("FAKE_GIT_STDERR", "fatal: failed") + "\\n")
    sys.exit(128)
if args[0] == "clone":
    os.makedirs(args[-1], exist_ok=True)
    sys.stderr.write("Cloning into '" + args[-1] + "'...\\n")
    for i in range(0, 50, 10):
        sys.stderr.write(f"Receiving objects:  {{i}}% ({{i}}/100), 1.00 MiB | 2.00 MiB/s\\r")
        sys.stderr.flush()
        time.sleep(0.05)
    if mode == "ok":
        child.kill()
        child.wait()
        sys.exit(0)
time.sleep(60)
"""


def fake_git(folder: Path, mode: str = "slow") -> dict[str, str]:
    """A fake git (FAKE_GIT) in `folder`/bin; the environment that puts it first on PATH,
    with its mode and log (`folder`/fake-git.jsonl, read with `fake_git_calls`)."""
    real = shutil.which("git")
    assert real, "git is needed"
    bin_dir = folder / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    script = bin_dir / "git"
    script.write_text(FAKE_GIT.format(python=sys.executable, real=real))
    script.chmod(0o755)
    return {
        "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
        "FAKE_GIT": mode,
        "FAKE_GIT_LOG": str(folder / "fake-git.jsonl"),
    }


def fake_git_calls(folder: Path) -> list[dict]:
    log = folder / "fake-git.jsonl"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def gone(pid: int) -> bool:
    """Whether no process `pid` runs (a zombie of another parent counts as gone)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    try:
        state_ = subprocess.run(
            ["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True
        ).stdout.strip()
    except OSError:
        return False
    return state_.startswith("Z") or not state_


def ended(pid: int, timeout: float = 10) -> bool:
    """Whether process `pid` is gone within `timeout` seconds: a kill returns before its
    target is gone, so a check right after one waits for it."""
    deadline = time.monotonic() + timeout
    while not gone(pid):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True
