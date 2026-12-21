"""The one way LADO starts `lado server` in the background: for `lado ui`, for `lado start`
and `lado attach` in `server` mode, and for an agent's hook or `lado mcp` that finds no
server (lado.agent_client). The standard library, lado.interpreter and lado.launch_env
only: an agent's hook imports it.

`start` starts the server of the LADO_HOME its environment names, and only of that one: no
LADO_HOME, or a folder that is not there (it never makes it: an uninstalled home stays
gone), starts nothing. Nor does a held server lock (a forced start waits up to LOCK_WAIT
for it, as long as the server it starts, as a check of the lock holds it for a moment too):
a server runs or is starting, or LADO keeps it down (`lado update`, `lado uninstall`, a
test); `kept_down` tells LADO's own hold, the update's lock (UPDATE_LOCK) held with it,
from a server starting (`starting`), so that a client waits for no server that will not
come, and within its budget for one that will. A start writes LADO_HOME/server-start
with its time, and none is tried within THROTTLE of it unless forced, so a server that
cannot start is not tried by every hook; a server that has come up removes it (`up`), so
that one which dies afterwards is started again by the next client at once. Two starts at
once are decided by the server's own lock: a server started here that finds the lock held
exits quietly (lado.server.run).

The server is no process's child: `start` runs this module as a short-lived launcher, in
a session of its own, which starts the server in another session of its own, writes the
server's pid to the starter and exits, so the system adopts the server (pid 1, launchd, or
the nearest process that adopts orphans). A CLI that ends its MCP server's process tree,
or an agent's stop, never ends the server a hook or `lado mcp` of that agent started, and
none of the processes the server runs for a call has that agent's among its ancestors.
The starter knows the server by its pid (`Started`).

The server gets the caller's environment without what an agent's launch set
(launch_env.without_launch) and without its CLI's variables, with LADO's settings kept
(launch_env.SERVER_SETTINGS): never an agent's token, config folders or temporary folder,
which go when that agent stops. It runs in LADO_HOME, its output appended to
LADO_HOME/server.log (the owner's only), and its start line there names `who` started it
(`--started-by`).
"""

import fcntl
import os
import subprocess
import sys
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from lado import interpreter, launch_env

THROTTLE = 10.0  # seconds after a start in which no other is tried, unless forced
STAMP = "server-start"
LOCK = "server.lock"
UPDATE_LOCK = "update.lock"  # held by `lado update` and `lado uninstall` while they run
LOG = "server.log"
LAUNCH_WAIT = 5.0  # seconds a starter waits for its launcher to name the server's pid
# Seconds a starting server (lado.server.run.serve) and a forced start try for the server's
# lock before they take it as a server's: a check of it (`held`, `starting`, `kept_down`, a
# server's `running`) holds it for milliseconds, up to 50 ms measured on a loaded machine
# (LAD-425), a server for its whole life.
LOCK_WAIT = 2.0
LOCK_POLL = 0.01  # seconds between their tries
# The variables of the terminal an agent's process runs in, which a server must not take.
TERMINAL_VARS = ("TMUX", "TMUX_PANE")


def command(*args: str) -> list[str]:
    """The argv of `lado <args>` with LADO's own Python (the integration tests' fake
    provider replaces it with its own)."""
    return interpreter.run_module("lado.cli", *args)


@dataclass
class Started:
    """A server started in the background: its pid (no child of the starter's, see the
    module) and where its lines in server.log begin."""

    pid: int
    log_from: int


def home(env: Mapping[str, str] | None = None) -> Path | None:
    """The LADO_HOME of `env` (os.environ) when it names a folder that is there; else
    None."""
    env = os.environ if env is None else env
    value = env.get("LADO_HOME")
    if not value or not os.path.isdir(value):
        return None
    return Path(value)


def held(folder: Path, wait: float = 0.0) -> bool:
    """Whether a process holds the server lock of the LADO_HOME `folder`, trying every
    LOCK_POLL seconds for up to `wait` seconds: a check of the lock (this, `starting`, a
    server's `running`) holds it for a moment only, a server starting for its whole life."""
    try:
        fd = os.open(folder / LOCK, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600)
    except OSError:
        return True  # a lock we cannot open is no lock we can take: start nothing
    deadline = time.monotonic() + wait
    try:
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return False
            except OSError:
                if time.monotonic() >= deadline:
                    return True
            time.sleep(LOCK_POLL)
    finally:
        os.close(fd)  # and the lock with it


def _locked(path: Path) -> bool:
    """Whether another process holds a lock on the file at `path`; False when there is no
    such file: it is opened read-only and never made."""
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except OSError:
        return True
    finally:
        os.close(fd)  # and the shared lock with it
    return False


def kept_down(folder: Path) -> bool:
    """Whether LADO keeps the server of the LADO_HOME `folder` down: its lock held and the
    update's lock too (`lado update`, `lado uninstall`), not a server starting. Makes no
    file: the uninstall deletes the home."""
    return _locked(folder / UPDATE_LOCK) and _locked(folder / LOCK)


def starting(folder: Path) -> bool:
    """Whether a server of the LADO_HOME `folder` is starting, or runs: its lock held and
    LADO not keeping it down (`kept_down`). Makes no file."""
    return _locked(folder / LOCK) and not _locked(folder / UPDATE_LOCK)


def stamp(folder: Path) -> None:
    """Write the time of a start to LADO_HOME/server-start: no other start is tried within
    THROTTLE of it unless forced."""
    with os.fdopen(_private(folder / STAMP, os.O_WRONLY | os.O_TRUNC), "w") as out:
        out.write(repr(time.time()))


def throttled(folder: Path) -> bool:
    """Whether a start was tried in the last THROTTLE seconds."""
    try:
        at = float((folder / STAMP).read_text())
    except (OSError, ValueError):
        return False
    return 0 <= time.time() - at < THROTTLE


STARTED_BY = launch_env.STARTED_BY
UPDATE = "update"  # STARTED_BY's one value, set by `lado update` (lado.self_update)


def started_by(who: str) -> str:
    """Who a server started now for `who` is started by: `update` when `lado update` runs
    this command (STARTED_BY), else `who`. The variable reaches no server (server_env) and
    no agent (launch_env.without_agent_vars)."""
    return UPDATE if os.environ.get(STARTED_BY) == UPDATE else who


def server_env(env: Mapping[str, str]) -> dict[str, str]:
    """The environment of a server started from a process with `env`."""
    found = launch_env.without_agent_vars(launch_env.without_launch(env))
    for name in TERMINAL_VARS:
        found.pop(name, None)
    for name in launch_env.SERVER_SETTINGS:
        if name in env:
            found[name] = env[name]
    return {**found, "PYTHONUNBUFFERED": "1"}


def _private(path: Path, flags: int) -> int:
    fd = os.open(path, flags | os.O_CREAT, 0o600)
    os.fchmod(fd, 0o600)  # also a file an older LADO made
    return fd


def start(
    who: str,
    force: bool = False,
    host: str | None = None,
    port: int | None = None,
    env: Mapping[str, str] | None = None,
    folder: Path | None = None,
) -> Started | None:
    """Start `lado server` of the LADO_HOME in `env` (os.environ) in the background for
    `who`, on `host` and `port` when given; None when it starts nothing (see the module).
    LADO's own commands name their LADO_HOME as `folder` (lado.state.home: LADO_HOME, or
    ~/.lado when it is unset); a client never does. `force` ignores the throttle, not the
    lock, and waits up to LOCK_WAIT for the lock to be free, so that a moment's check of
    it by a hook or another command is no server starting; a client's start tries once.
    Raises OSError when the server or its launcher cannot start."""
    env = os.environ if env is None else env
    folder = home(env) if folder is None else folder if folder.is_dir() else None
    wait = LOCK_WAIT if force else 0.0
    if folder is None or held(folder, wait) or (not force and throttled(folder)):
        return None
    stamp(folder)
    args = ["server"] + ([] if host is None else ["--host", host])
    args += [] if port is None else ["--port", str(port)]
    with os.fdopen(_private(folder / LOG, os.O_WRONLY | os.O_APPEND), "a") as log:
        log_from = log.seek(0, os.SEEK_END)
        launcher = subprocess.Popen(
            interpreter.run_module("lado.server_start", *command(*args, "--started-by", who)),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=log,
            env=server_env(env),
            cwd=folder,
            start_new_session=True,  # not ended with the terminal or agent that started it
        )
    return Started(_launched(launcher), log_from)


def _launched(launcher: subprocess.Popen) -> int:
    """The server's pid that `launcher` wrote, once it has ended; OSError when it wrote
    none within LAUNCH_WAIT (its traceback, if any, is in server.log)."""
    try:
        out, _ = launcher.communicate(timeout=LAUNCH_WAIT)
    except subprocess.TimeoutExpired:
        # A server it started already runs on without us: accepted, the server's lock
        # decides between it and the next start, though hooks.log says "could not start".
        launcher.kill()
        launcher.wait()
        raise OSError(f"the server's launcher named no pid in {LAUNCH_WAIT:g}s") from None
    try:
        return int(out)
    except ValueError:
        raise OSError(f"the server's launcher failed (exit code {launcher.returncode})") from None


def up(folder: Path) -> None:
    """Called by the server of the LADO_HOME `folder` once it has come up: the throttle of
    the start that started it ends, so a client that finds it gone later starts another at
    once (see the module)."""
    (folder / STAMP).unlink(missing_ok=True)


def launch(argv: list[str]) -> int:
    """The launcher's work (this module run as `__main__` by `start`): start `argv` in a
    session of its own, its output where the launcher's stderr goes (server.log), and
    return its pid; the launcher then exits and leaves the server to the system."""
    return subprocess.Popen(
        argv,
        stdin=subprocess.DEVNULL,
        stdout=sys.stderr,
        stderr=subprocess.STDOUT,
        start_new_session=True,
        # The server must not inherit the launcher's stdout, the starter's pipe: the
        # starter's communicate() would wait for the server's end, not the launcher's.
        close_fds=True,
    ).pid


if __name__ == "__main__":
    print(launch(sys.argv[1:]), flush=True)
