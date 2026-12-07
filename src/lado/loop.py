"""The session loop: one hidden process per running session, `lado loop <session>`.

It sweeps the session's unconfirmed messages (lado.runtime.sweep) every few seconds, so a
message is typed again on time, and the queue of an idle agent typed in, even when no send
and no hook of its agent runs. It holds
an exclusive lock on LADO_HOME/loop/<session>.lock while it runs, so a second loop of the
session exits (after LOCK_WAIT) and `lado ls` sees a session without one; the lock goes
with the process, and `lado start` or `lado attach` start a loop whose lock is free. A
repeating error is written once with its traceback, then only counted. It ends by itself,
writing why to LADO_HOME/loop.log, when its session stops, its tmux session is gone, or the
database is no longer of its own schema; and, writing nothing, when LADO_HOME holds no
lado.db (home_gone). `lado stop` returns only after the loop has ended (wait_stopped).
"""

import contextlib
import fcntl
import math
import os
import sqlite3
import subprocess
import sys
import time
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import IO

from lado import providers, state, telemetry, tmux


def interval_from(value: str | None) -> float:
    """The seconds between two sweeps: `value`, LADO_LOOP_INTERVAL's, else 2. Only tests set
    it (the integration tests' conftest); a value that is no positive number is refused."""
    if value is None:
        return 2.0
    try:
        seconds = float(value)
    except ValueError:
        seconds = 0.0
    if not (0 < seconds < math.inf):
        raise ValueError(f"LADO_LOOP_INTERVAL must be a positive number of seconds, not {value!r}")
    return seconds


# Also what wait_stopped waits for, in the processes started with LADO_LOOP_INTERVAL alike.
INTERVAL = interval_from(os.environ.get("LADO_LOOP_INTERVAL"))
LOCK_WAIT = 0.1  # seconds a starting loop tries to take the lock before it exits
REPEAT_NOTE = 60.0  # seconds between two lines about the same repeating error
LOCK_GRACE = 60.0  # seconds a locked lado.db may fail the passes before it is journaled

# Why a loop ends after `lado stop`, which kills the tmux session, then marks it stopped.
STOPPED = "the session is stopped"
TMUX_GONE = "its tmux session is gone"


def lock_path(session: str) -> Path:
    return state.home() / "loop" / f"{session}.lock"


def why_stop(session: str) -> str | None:
    """Why the session's loop must end now by the database, or None while it has work.
    Whether its tmux session is gone the pass learns from its window list (tmux_gone).
    Another schema of the database is a state.SchemaError (run ends on it)."""
    sess = state.get_session(session)
    if sess is None:
        return "the session is gone"
    if sess.stopped_at:
        return STOPPED
    return None


def tmux_gone(session: str, error: Exception) -> bool:
    """Whether a pass failed with `error` because the session's tmux session is gone: a
    failing tmux call says only that, so has-session tells, once, on a failure only. A tmux
    that cannot run says nothing about the session (an error of the pass)."""
    if not isinstance(error, tmux.TmuxError) or isinstance(error, tmux.TmuxMissing):
        return False
    try:
        return not tmux.has_session(session)
    except tmux.TmuxError:
        return False


def take_lock(session: str) -> IO | None:
    """The session's loop lock, held until the returned file is closed or the process ends;
    None when another process holds it."""
    path = lock_path(session)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = state.open_lock(path)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        lock.close()
        return None
    return lock


def running(session: str) -> bool:
    """Whether a loop of the session runs: its lock is held."""
    if not lock_path(session).exists():
        return False
    lock = take_lock(session)
    if lock is None:
        return True
    lock.close()
    return False


def wait_stopped(session: str, timeout: float | None = None) -> bool:
    """Whether the session's loop has ended within `timeout` seconds (three intervals by
    default): after a stop it ends at its next pass. Every stop waits for it
    (runtime.stop_session), `lado update` too, so no loop of the old LADO is left."""
    deadline = time.monotonic() + (3 * INTERVAL if timeout is None else timeout)
    while running(session):
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.05)
    return True


def start(session: str) -> None:
    """Start the session's loop as a process of its own, outside tmux, that outlives the
    command starting it. If one runs already, the new one exits after LOCK_WAIT."""
    subprocess.Popen(
        providers.lado_command("loop", session),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env=tmux.clean_env(),  # not as the agent whose `lado mcp` may start the session
        start_new_session=True,  # not ended with the terminal or tmux client that started it
    )


def ensure(session: str) -> None:
    """Start the loop of a running session whose loop is gone (killed, crashed)."""
    if not running(session):
        start(session)


def forget(session: str) -> None:
    """Remove the lock file of a session that is gone."""
    lock_path(session).unlink(missing_ok=True)


def home_gone() -> bool:
    """Whether LADO_HOME holds no lado.db (deleted, by hand or by `lado uninstall`): the
    loop then ends writing nothing, as a line or a connection would make it again."""
    return not (state.home_path() / "lado.db").exists()


def run(session: str, interval: float | None = None) -> int:
    """`lado loop <session>`: sweep the session every `interval` seconds (INTERVAL by
    default) until why_stop, or until its tmux session is gone (tmux_gone). A home without
    lado.db (home_gone) ends it at once, writing nothing, before a pass and after one that
    met it gone; while it runs, the process makes neither LADO_HOME nor lado.db again
    (state.home_not_made)."""
    if interval is None:
        interval = INTERVAL
    # Imported here: lado.runtime starts the loop.
    from lado import runtime

    if home_gone():
        return 0  # taking the lock would make LADO_HOME again
    # `running()` holds the lock for a moment, so a loop starting then waits a little.
    deadline = time.monotonic() + LOCK_WAIT
    lock = take_lock(session)
    while lock is None and time.monotonic() < deadline:
        time.sleep(LOCK_WAIT / 10)
        lock = take_lock(session)
    if lock is None:
        return 0  # the session has its loop
    with lock, state.home_not_made():
        log(session, f"loop started, pid {os.getpid()}, a pass every {interval:g} s")
        errors = RepeatedErrors(lambda text: log(session, text), session=session)
        missing: set[str] = set()  # the agents whose window the pass before did not find
        kicked: float | None = None  # when the loop last kicked the statistics sender
        while True:
            if home_gone():
                return 0
            try:
                reason = why_stop(session)
                if reason is None:
                    # First the agents that ended without a hook: what was meant for them
                    # is dropped and told, not typed into no window. The pass's one tmux
                    # call: a gone tmux session fails it (tmux_gone).
                    missing = runtime.check_windows(session, missing)
                    runtime.check_starts(session)
                    runtime.check_turns(session)
                    runtime.sweep(session)
                    errors.worked()
            except state.SchemaError as exc:
                # Every connection refuses another schema, so no pass migrates; this LADO
                # is not the one the database is for now: end.
                reason = str(exc)
            except Exception as exc:
                if home_gone():
                    return 0  # it failed on the deleted home: nothing to tell
                reason = TMUX_GONE if tmux_gone(session, exc) else None
                if reason is None:
                    errors.failed()
            if home_gone():
                return 0  # deleted during the pass: a line or the kick would make it again
            if reason:
                errors.flush()
                log(session, f"loop ended: {reason}")
                return 0
            if kicked is None or time.monotonic() - kicked >= telemetry.KICK_EVERY:
                telemetry.kick()  # cheap, never raises: the statistics sender when due
                kicked = time.monotonic()
            time.sleep(interval)


class RepeatedErrors:
    """What a loop writes about failing passes (with `write`): a new error with its
    traceback; the same error again only as a short line, at most every REPEAT_NOTE seconds,
    and as a count when passes work again or another error comes. Each error goes to the
    journal (lado.telemetry) once while it repeats; a locked lado.db (is_locked) only at
    the first repeat LOCK_GRACE seconds after it began failing the passes: a lock that
    clears sooner is no error of LADO; an error of `quiet` (the UI server's feed: the core's
    refusals, runtime.REFUSALS) never. The session loop's and the UI server's change feed
    (lado.server.feed)."""

    def __init__(
        self,
        write: Callable[[str], None],
        where: str = "loop",
        session: str | None = None,
        quiet: tuple[type[Exception], ...] = (),
    ):
        self.write = write
        self.where, self.session = where, session  # for the journal (lado.telemetry)
        self.quiet = quiet  # errors logged, never journaled
        self.last: str | None = None  # the error of the latest failing pass, while it repeats
        self.unlogged = 0  # repeats of it since its latest line
        self.noted_at = 0.0
        self.locked_since: float | None = None  # a lock not journaled yet: when it began

    def failed(self) -> None:
        """Log the error being handled, and journal it once while it repeats."""
        exc = sys.exc_info()[1]
        error = "".join(traceback.format_exception_only(type(exc), exc)).strip()
        now = time.monotonic()
        if error != self.last:
            self.flush()
            self.last, self.noted_at = error, now
            self.write(f"error in a pass, the loop goes on:\n{traceback.format_exc()}")
            self.locked_since = now if is_locked(exc) else None
            if self.locked_since is None and not isinstance(exc, self.quiet):
                telemetry.record(self.where, exc, session=self.session)
            return
        if self.locked_since is not None and now - self.locked_since >= LOCK_GRACE:
            self.locked_since = None
            telemetry.record(self.where, exc, session=self.session)
        self.unlogged += 1
        if now - self.noted_at >= REPEAT_NOTE:
            self.write(f"the same error again, {self.unlogged} times since its last line")
            self.unlogged, self.noted_at = 0, now

    def worked(self) -> None:
        """A pass went through."""
        if self.last is not None:
            self.flush()
            self.last, self.locked_since = None, None
            self.write("passes work again")

    def flush(self) -> None:
        """Log how often the error repeated since its latest line."""
        if self.unlogged:
            self.write(f"the same error repeated {self.unlogged} more times")
            self.unlogged = 0


def is_locked(exc: BaseException | None) -> bool:
    """Whether `exc` is lado.db write-locked by another connection past the busy timeout
    (SQLITE_BUSY); not "database table is locked", a conflict inside one connection."""
    return isinstance(exc, sqlite3.OperationalError) and str(exc) == "database is locked"


def log(session: str, text: str) -> None:
    """A line in LADO_HOME/loop.log; also what undoing a failed start or spawn could not do
    (lado.runtime). Never raises; bounded (lado.telemetry.bounded_append)."""
    with contextlib.suppress(OSError):
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {session}: {text.rstrip()}\n"
        telemetry.bounded_append(state.home() / "loop.log", line)
