"""The one way LADO starts `lado server` in the background: for `lado ui`, for `lado start`
and `lado attach` in `server` mode, and for an agent's hook or `lado mcp` that finds no
server (lado.agent_client). The standard library, lado.interpreter and lado.launch_env
only: an agent's hook imports it.

`start` starts the server of the LADO_HOME its environment names, and only of that one: no
LADO_HOME, or a folder that is not there (it never makes it: an uninstalled home stays
gone), starts nothing. Nor does a held server lock: a server runs or is starting, or LADO
keeps it down (`lado update`, `lado uninstall`, a test). A start writes LADO_HOME/server-start
with its time, and none is tried within THROTTLE of it unless forced, so a server that
cannot start is not tried by every hook. Two starts at once are decided by the server's own
lock: a server started here that finds the lock held exits quietly (lado.server.run).

The server gets the caller's environment without what an agent's launch set
(launch_env.without_launch) and without its CLI's variables, with LADO's settings kept
(launch_env.SERVER_SETTINGS): never an agent's token, config folders or temporary folder,
which go when that agent stops. It runs in LADO_HOME, in a session of its own, its output
appended to LADO_HOME/server.log (the owner's only), and its start line there names `who`
started it (`--started-by`).
"""

import fcntl
import os
import subprocess
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from lado import interpreter, launch_env

THROTTLE = 10.0  # seconds after a start in which no other is tried, unless forced
STAMP = "server-start"
LOCK = "server.lock"
LOG = "server.log"
# The variables of the terminal an agent's process runs in, which a server must not take.
TERMINAL_VARS = ("TMUX", "TMUX_PANE")


def command(*args: str) -> list[str]:
    """The argv of `lado <args>` with LADO's own Python (the integration tests' fake
    provider replaces it with its own)."""
    return interpreter.run_module("lado.cli", *args)


@dataclass
class Started:
    """A server started in the background: its process and where its lines in server.log
    begin."""

    process: subprocess.Popen
    log_from: int


def home(env: Mapping[str, str] | None = None) -> Path | None:
    """The LADO_HOME of `env` (os.environ) when it names a folder that is there; else
    None."""
    env = os.environ if env is None else env
    value = env.get("LADO_HOME")
    if not value or not os.path.isdir(value):
        return None
    return Path(value)


def held(folder: Path) -> bool:
    """Whether a process holds the server lock of the LADO_HOME `folder`."""
    try:
        fd = os.open(folder / LOCK, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600)
    except OSError:
        return True  # a lock we cannot open is no lock we can take: start nothing
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return True
    finally:
        os.close(fd)  # and the lock with it
    return False


def throttled(folder: Path) -> bool:
    """Whether a start was tried in the last THROTTLE seconds."""
    try:
        at = float((folder / STAMP).read_text())
    except (OSError, ValueError):
        return False
    return 0 <= time.time() - at < THROTTLE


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
    lock. Raises OSError when the process cannot start."""
    env = os.environ if env is None else env
    folder = home(env) if folder is None else folder if folder.is_dir() else None
    if folder is None or held(folder) or (not force and throttled(folder)):
        return None
    stamp = _private(folder / STAMP, os.O_WRONLY | os.O_TRUNC)
    with os.fdopen(stamp, "w") as out:
        out.write(repr(time.time()))
    args = ["server"] + ([] if host is None else ["--host", host])
    args += [] if port is None else ["--port", str(port)]
    with os.fdopen(_private(folder / LOG, os.O_WRONLY | os.O_APPEND), "a") as log:
        log_from = log.seek(0, os.SEEK_END)
        process = subprocess.Popen(
            command(*args, "--started-by", who),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            env=server_env(env),
            cwd=folder,
            start_new_session=True,  # not ended with the terminal or agent that started it
        )
    return Started(process, log_from)
