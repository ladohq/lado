"""The one UI server of a LADO_HOME as a process: `lado server` in the foreground, started in
the background by `lado ui`, stopped by `lado server stop` (`stop_by_hand`). A stop waits for
the open UI requests up to SHUTDOWN_GRACE, then for the sessions' passes and the socket's
watcher together up to KEEP_EVERY + KEEP_JOIN, never for an Agent API request under way: its
client tries it again under the same id, and the next server processes it once. Whatever
hangs after that, the server ends itself SHUTDOWN_LIMIT after its first stop signal, its
threads' stacks in server.log (`_overran`); its stoppers wait STOP_TIMEOUT, past that limit.

The server holds an exclusive lock on LADO_HOME/server.lock while it runs and writes
LADO_HOME/server.json (url, host, port, pid, version, agent_api, started) for the commands that
look for it: `url` reaches it from this machine, `host` is the address it listens on,
`agent_api` the socket of the Agent API (lado.server.agent_socket), opened before the UI's
port, `started` its time.time() before it read the hooks' queues at its start. The file
counts only while the lock is held: with the lock free it was left by a server that died,
and it is removed (its pid may belong to another process by now). A server started in the
background writes its output and request errors to LADO_HOME/server.log.

While it serves, it runs the regular passes of every running session, a thread per session
under the session's lock (Keeper, lado.loop.passes).
"""

import contextlib
import errno
import fcntl
import ipaddress
import json
import os
import re
import signal
import socket
import sqlite3
import stat
import subprocess
import sys
import threading
import time
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import IO

import lado
from lado import agent_api, logins, providers, server_start, state, telemetry, terminal
from lado.runtime import LadoError

DEFAULT_PORT = 8000
LAST_PORT = 8020  # the last port tried when the ones before it are busy
READY_TIMEOUT = 15.0  # seconds `lado ui` waits for a server it started
# Seconds a stopping server waits for open requests; its event streams end at once (app.Server).
SHUTDOWN_GRACE = 1
CONTAINER_NOTE = (
    "the LADO server runs in a container and listens on {host}:{port} inside it; who "
    "reaches it depends on how the container publishes the port "
    "(127.0.0.1:{port}:{port}: this computer only). Published to other machines, the "
    "token travels unencrypted (plain HTTP)."
)
# A host name or an IPv4 address: letters, digits, `.` and `-`, at most 253 characters,
# neither first nor last a `.` or `-`.
PUBLIC_HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?")
PROBE = ("192.0.2.1", 9)  # TEST-NET-1: a UDP connect picks the route and sends nothing


def lock_path():
    return state.home() / "server.lock"


def info_path():
    return state.home() / "server.json"


def log_path():
    return state.home() / "server.log"


def bound_log() -> None:
    """Keep server.log within its bound while a server writes it: its output was opened
    with O_APPEND, so after a copy and truncation its next line lands at the new end."""
    telemetry.trim(log_path())


def resume_sessions(application) -> threading.Thread:
    """In the background while the server serves: in a container, resume its sessions
    (runtime.resume_at_start), each line on stderr (docker logs), until the server stops
    (`application.state.stopping`). The thread."""
    from lado import runtime, update

    def say(line: str) -> None:
        print(line, file=sys.stderr, flush=True)

    def resume() -> None:
        if not update.in_container():
            return
        try:
            # Only what ran before this server: a session taken since is a start under way.
            runtime.resume_at_start(say, application.state.stopping, STARTED)
        except Exception as error:  # one resume's failure is its own line; this is the rest
            telemetry.record("server:resume", error)
            say(f"lado: could not resume the sessions: {type(error).__name__}: {error}")

    thread = threading.Thread(target=resume, daemon=True)
    thread.start()
    return thread


def housekeeping(stop: threading.Event) -> None:
    """A running server's chores, at its start and every telemetry.KICK_EVERY until `stop`:
    server.log's bound, the requests kept a day (`prune`), the MCP SDK servers of agents
    gone (lado.agent_api.drop_gone), and the statistics sender when something is due."""
    while True:
        bound_log()
        prune()
        drop_built()
        telemetry.kick()
        if stop.wait(telemetry.KICK_EVERY):
            return


# Seconds between two looks of the keeper at the sessions whose passes it runs.
KEEP_EVERY = 1.0
# Seconds from a session's start within which a running server takes it (a look, and a
# margin for a loaded machine): until then it is no session without passes
# (runtime.session_status).
TAKES_WITHIN = KEEP_EVERY + 2.0
# Seconds a stopping server waits for its sessions' threads to let go of their locks.
KEEP_JOIN = 3.0
# Seconds of a stop's planned waits: the open requests, then the keeper's last look and its
# sessions' threads together with the socket's watcher (`_serve`).
SHUTDOWN_WAITS = SHUTDOWN_GRACE + KEEP_EVERY + KEEP_JOIN
# Seconds from its first stop signal within which a server ends its process, by force past
# it (`_overran`): the planned waits, and a margin for the steps between them on a slow or
# loaded machine.
SHUTDOWN_LIMIT = SHUTDOWN_WAITS + 3.0
# Seconds a stopper (`stop`, `keep_down`, `stop_starting`) waits for the server to end: its
# limit, and a margin for the forced end itself (the threads' stacks, the journal's line,
# the kernel's reaping) and a stopper that polls on a loaded machine.
STOP_TIMEOUT = SHUTDOWN_LIMIT + 4.0
# This process's server's start (server.json's `started`) while it serves: what
# runtime._hold_until reads in the server's own process instead of its lock and file.
STARTED: float | None = None


class Keeper:
    """The sessions' passes in this server: a thread per running session, started at the
    keeper's look every KEEP_EVERY seconds, or at once when woken (`wake`: a start in this
    process), for each session with no live thread. The thread waits for nothing: it takes
    the session's lock (lado.loop.wait_for_lock) or ends at once, the next look tries again,
    so that another holder of the lock keeps the session; it binds the session's record (its
    tmux socket and timings: runtime.session_environment) for its whole life, runs
    lado.loop.passes, and ends with them, with `stop` (the server stops), or when the
    session's record changes (a start again). A session whose tmux session is gone is left
    before its lock, and not looked at again until it is started again (`_start`). The look and each
    thread run apart, so a pass hung in one session holds up neither another session's
    passes nor the look. A failure of the look is written to server.log and journaled once
    while it repeats, `server:loop`, as is a thread's own outside a pass, once per session
    until its passes run again (lado.loop.passes keeps a pass's)."""

    def __init__(self, stop: threading.Event):
        from lado import loop  # it imports lado.runtime

        self.stop, self.woken = stop, threading.Event()
        self.threads: dict[str, threading.Thread] = {}
        self.errors = loop.RepeatedErrors(_say, where="server:loop")
        self.gone: dict[str, tuple] = {}  # a session left with its tmux gone: its start then
        self.failed: dict[str, str] = {}  # a session's thread's failure told, while it repeats

    def wake(self) -> None:
        self.woken.set()

    def run(self) -> None:
        """Look until `stop`, on one connection to lado.db (state.kept_connection), then wait
        up to KEEP_JOIN for the threads to end."""
        with state.kept_connection():
            while not self.stop.is_set():
                self.woken.clear()
                self.look()
                self.woken.wait(KEEP_EVERY)
        deadline = time.monotonic() + KEEP_JOIN
        for thread in list(self.threads.values()):
            thread.join(max(0.0, deadline - time.monotonic()))

    def look(self) -> None:
        """Start a thread for each running session that has no live one."""
        from lado import loop

        if loop.home_gone():
            return  # a connection would make it again
        try:
            # Not under home_not_made: that opens lado.db outside the lock of its making, and
            # the look runs every second, also while another process makes a new one.
            sessions = state.list_sessions()
        except state.SchemaError:
            return  # the server refuses that database anyway
        except Exception:
            if not loop.home_gone():
                self.errors.failed()
            return
        self.errors.worked()
        self.threads = {name: t for name, t in self.threads.items() if t.is_alive()}
        for sess in sessions:
            if sess.stopped_at:
                self.gone.pop(sess.name, None)
                continue
            if sess.name in self.threads:
                continue  # alive
            if sess.name in self.gone:
                if self.gone[sess.name] == _start(sess):
                    continue  # its tmux is gone, and it was not started again
                del self.gone[sess.name]
            thread = threading.Thread(target=self._session, args=(sess,), daemon=True)
            self.threads[sess.name] = thread
            thread.start()

    def _session(self, sess: state.Session) -> None:
        from lado import execution, loop, runtime

        # Its record's socket and timings; a session an older LADO started without recording
        # its socket runs on the server's own, as `lado ls` looks for it (on_its_socket).
        if execution.SOCKET_VARIABLE in sess.environment:
            bound = runtime.session_environment(sess)
        else:
            bound = runtime.on_its_socket(sess)
        try:
            # The thread makes no deleted home again (its passes end at once on one); in
            # this thread only: the server's others are not bound.
            with state.home_not_made(), bound:
                if loop.home_gone():
                    return
                start = _start(sess)
                if not _tmux_there(sess.name):
                    self.gone[sess.name] = start
                    return
                lock = loop.wait_for_lock(sess.name)
                if lock is None:
                    # A probe has it, or the process of an older LADO's session loop left
                    # running by an upgrade outside `lado update`: the next look tries again.
                    return
                recorded = sess.environment
                value = recorded.get("LADO_LOOP_INTERVAL")
                interval = loop.interval_from(value) if value else loop.INTERVAL

                def why(session: str) -> str | None:
                    now = state.get_session(session)
                    if now is not None and not now.stopped_at and now.environment != recorded:
                        return "the session's record changed: it was started again"
                    return loop.why_stop(session)

                with lock:
                    loop.passes(sess.name, interval, self.stop, " in lado server", why=why)
                self.failed.pop(sess.name, None)
        except Exception as error:  # a bug outside a pass: the next look starts another
            if loop.home_gone():
                return  # it failed on the deleted home: a line would make it again
            said = f"{type(error).__name__}: {error}"
            if self.failed.get(sess.name) != said:
                self.failed[sess.name] = said
                telemetry.record("server:loop", error, session=sess.name)
                _say(f"the passes of session {sess.name} ended on an error: {error!r}")


def _start(sess: state.Session) -> tuple:
    """What tells one start of the session from the next: its record, and its supervisor's
    launch and window (a resume makes a new launch; the window opens after the record)."""
    supervisor = state.get_agent(sess.name, "supervisor")
    launch = (supervisor.instance, supervisor.window_at) if supervisor else None
    return (tuple(sorted(sess.environment.items())), launch)


def _tmux_there(session: str) -> bool:
    """Whether the session's tmux session is there, on its recorded socket; True when tmux
    cannot tell (the pass then says what fails)."""
    from lado import execution

    try:
        return execution.for_session(session).alive(session)
    except execution.ExecutionError:
        return True


def _say(text: str) -> None:
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} lado: sessions' passes: {text}", flush=True)


_keeper: Keeper | None = None  # this process's server's, while it serves


def _forget_keeper() -> None:
    global STARTED, _keeper
    STARTED, _keeper = None, None


def wake() -> None:
    """Have this process's keeper look at once (a session started in the server's own
    process); nothing in any other process, whose start the keeper sees at its next look."""
    if _keeper is not None:
        _keeper.wake()


# How long the server keeps a hook event's id and answer (lado.state.store_request): a
# client tries an event again for 25 s at most, and a day covers any outage.
KEEP_EVENTS = 24 * 3600


def drop_built() -> None:
    """Drop the MCP SDK servers kept for agents whose launch is gone (lado.agent_api); a
    failure is journaled, and the next round tries again."""
    try:
        agent_api.drop_gone()
    except Exception as error:
        telemetry.record("server:prune", error)


def prune() -> None:
    """Forget the hook events and tool calls kept more than KEEP_EVENTS ago. A failure is
    journaled, and the next round tries again; a database of another schema, which the
    server refuses anyway, is left as it is."""
    try:
        state.prune_requests(time.time() - KEEP_EVENTS)
    except state.SchemaError:
        pass
    except Exception as error:
        telemetry.record("server:prune", error)


def take_lock(wait: float = 0) -> IO | None:
    """The server lock, held until the returned file is closed or the process ends; None
    when another process holds it for longer than `wait` seconds, tried every
    server_start.LOCK_POLL."""
    deadline = time.monotonic() + wait
    lock = state.open_lock(lock_path())
    while True:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return lock
        except OSError:
            if time.monotonic() >= deadline:
                lock.close()
                return None
            time.sleep(server_start.LOCK_POLL)


def _held() -> bool:
    lock = take_lock()
    if lock is None:
        return True
    lock.close()
    return False


class ServerDied(Exception):
    """A server that ended without its own cleanup (killed, out of memory, crashed): its
    server.json was left with its lock free."""


def _died(left: Path) -> None:
    """Journal the server whose server.json `left` was found with the lock free."""
    try:
        info = json.loads(left.read_text())
    except (OSError, ValueError):
        info = {}
    if not isinstance(info, dict):
        info = {}
    started = info.get("started")
    when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(started)) if started else "?"
    telemetry.record(
        "server:died",
        ServerDied(
            f"the LADO server (pid {info.get('pid', '?')}, version {info.get('version', '?')}, "
            f"started {when}) ended without stopping"
        ),
    )


def remove_dead_socket() -> None:
    """Remove the Agent API's socket a dead server left at this LADO_HOME's path
    (agent_socket.socket_path, computed: also when server.json is gone or names another).
    Only for the holder of the server's lock with no server running: a server opens its
    socket only while it holds the lock. Anything there that is not a socket is left."""
    from lado.server import agent_socket

    path = agent_socket.socket_path(state.home(), os.getuid())
    with contextlib.suppress(OSError):
        if stat.S_ISSOCK(path.lstat().st_mode):
            path.unlink()


def running() -> dict | None:
    """The running server's server.json; None when no server runs or it has not written
    the file yet. A file left by a server that died is journaled (`server:died`) and
    removed: once per dead server; its socket goes too (remove_dead_socket)."""
    lock = take_lock()
    if lock is not None:
        with lock:  # removed while held: a server starting now cannot have written it yet
            if info_path().exists():
                _died(info_path())
            info_path().unlink(missing_ok=True)
            remove_dead_socket()
        return None
    try:
        info = json.loads(info_path().read_text())
    except (OSError, ValueError):
        return None
    return {"host": "127.0.0.1", **info}  # a LADO before `--host` wrote none


def network_address() -> str | None:
    """This machine's IPv4 address in its network: the source address of its route to the
    outside, found anew at each call; None without one (no network)."""
    with contextlib.suppress(OSError, ValueError):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(PROBE)
            found = probe.getsockname()[0]
        ip = ipaddress.ip_address(found)
        if not (ip.is_loopback or ip.is_unspecified):
            return found
    return None


def public_host(env: Mapping[str, str]) -> tuple[str | None, str | None]:
    """LADO_PUBLIC_HOST when it is a host name or address, else None; with the warning for
    a value that is not one (empty is unset, with no warning)."""
    value = env.get("LADO_PUBLIC_HOST", "")
    if not value:
        return None, None
    if PUBLIC_HOST.fullmatch(value):
        return value, None
    return None, (
        f"LADO_PUBLIC_HOST is not a host name or address: {value}; "
        "the link for other devices does not use it"
    )


def _open_warning(where: str) -> str:
    return (
        f"the LADO server listens on {where}, open to other machines: whoever "
        "reaches it with the token can run commands as you, and the token travels "
        "unencrypted (plain HTTP). Use it only on a network you trust."
    )


@dataclass(frozen=True)
class Listening:
    """Where a server listening on an address is reached: `url` from this machine (what
    server.json keeps), `remote` from other devices (the base of the link for another
    device), or None with its `reason` (`loopback`, `no-address`, `unknown`).

    One rule (share-access): outside a container the address decides, with the `warning`
    of a server open to other machines; in a container (`container`, the caller's
    `update.in_container()`) only the port's publication does, which the container knows
    from `LADO_LISTEN` (`listen`) and nothing else: unknown, it prints the `note`.
    `LADO_PUBLIC_HOST` names the host for `remote`; a value that is not a host is one of
    the `problems`, for the start's warning lines."""

    url: str
    remote: str | None
    warning: str | None
    note: str | None = None
    reason: str | None = None
    problems: tuple[str, ...] = ()
    listen: str | None = None

    @classmethod
    def of(
        cls, host: str, port: int, container: bool = False, env: Mapping[str, str] | None = None
    ) -> "Listening":
        """For the address the socket took (`getsockname`), not the name it was given, and
        the server's environment (`os.environ` by default)."""
        env = os.environ if env is None else env
        named, problem = public_host(env)
        problems = (problem,) if problem else ()
        ip = ipaddress.ip_address(host)
        if ip.is_loopback:
            return cls(f"http://{host}:{port}", None, None, reason="loopback", problems=problems)
        local = f"http://127.0.0.1:{port}" if ip.is_unspecified else f"http://{host}:{port}"
        if container:
            return cls._in_container(
                local, host, port, env.get("LADO_LISTEN") or None, named, problems
            )
        if named is not None:
            address = named
        elif ip.is_unspecified:
            address = network_address() or socket.gethostname()
        else:
            address = host
        return cls(
            local, f"http://{address}:{port}", _open_warning(f"{host}:{port}"), problems=problems
        )

    @classmethod
    def _in_container(
        cls,
        local: str,
        host: str,
        port: int,
        listen: str | None,
        named: str | None,
        problems: tuple[str, ...],
    ) -> "Listening":
        remote = f"http://{named}:{port}" if named else None
        try:
            published = ipaddress.IPv4Address(listen or "")
        except ValueError:  # unset, a name or IPv6: compose refuses a name at `up`
            note = CONTAINER_NOTE.format(host=host, port=port)
            reason = None if remote else "unknown"
            return cls(local, remote, None, note, reason, problems, listen)
        if published.is_loopback:
            return cls(local, None, None, None, "loopback", problems, listen)
        if remote is None and not published.is_unspecified:
            remote = f"http://{listen}:{port}"
        reason = None if remote else "no-address"
        return cls(local, remote, _open_warning(f"{listen}:{port}"), None, reason, problems, listen)


def _ipv4(host: str) -> None:
    if ":" in host:
        raise LadoError(f"cannot listen on {host}: IPv6 is not supported yet")


def address(host: str) -> str:
    """The IPv4 address the server listens on for `host` (an address or a name), as
    server.json keeps it: `localhost` is 127.0.0.1."""
    _ipv4(host)
    try:
        return socket.gethostbyname(host)
    except OSError as error:
        raise LadoError(f"cannot listen on {host}: {error.strerror or error}") from error


def _bound(host: str, port: int) -> socket.socket | None:
    """A socket bound to the address; None when the port is busy there. LadoError when
    the server cannot listen there at all (no such address on this machine, no such name,
    a port it may not take)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        sock.bind((host, port))
    except OSError as error:
        sock.close()
        if isinstance(error, socket.gaierror) or error.errno != errno.EADDRINUSE:
            raise LadoError(f"cannot listen on {host}:{port}: {error.strerror or error}") from error
        return None
    return sock


def _busy_locally(port: int) -> bool:
    """Whether another process listens on 127.0.0.1:`port`."""
    try:
        probe = _bound("127.0.0.1", port)
    except LadoError:
        return False  # not busy: the bind on 0.0.0.0 says why it cannot listen
    if probe is None:
        return True
    probe.close()
    return False


def bind(
    host: str, port: int | None, first: int = DEFAULT_PORT, last: int = LAST_PORT
) -> socket.socket:
    """A listening socket: on `port` exactly (0: any free one), or with None on the first
    free port from `first` to `last`. Only a busy port moves on to the next one, whether the
    kernel says so at bind or at listen: Linux lets two SO_REUSEADDR sockets bind one port,
    and the one that listens second gets EADDRINUSE (two servers starting at once)."""
    _ipv4(host)
    for candidate in [port] if port is not None else range(first, last + 1):
        # Every address is reached locally on 127.0.0.1, and macOS lets 0.0.0.0 take a port
        # another process holds there: that one would answer the local link.
        if candidate and host == "0.0.0.0" and _busy_locally(candidate):
            continue
        sock = _bound(host, candidate)
        if sock is None:
            continue
        try:
            sock.listen(128)
        except OSError as error:
            sock.close()
            if error.errno != errno.EADDRINUSE:
                raise
            continue
        return sock
    if port is not None:
        raise LadoError(f"port {port} is busy; leave out --port to take a free one")
    raise LadoError(f"no free port from {first} to {last}; name one with --port")


# The way out of a socket folder the server refuses (providers.base.UnsafeTempDir.kind).
_FOLDER_WAY_OUT = {
    providers.base.LINK: "LADO uses only a folder of your own there: remove the link and "
    "start the server again",
    providers.base.FILE: "LADO uses only a folder of your own there: remove the file and "
    "start the server again",
    providers.base.OTHER_OWNER: "LADO never uses another user's folder: ask that user or the "
    "machine's administrator to remove it, then start the server again",
}


def open_agent_api():
    """The Agent API's entry of this LADO_HOME (lado.server.agent_socket), listening; a
    LadoError naming its folder and the way out when the folder is not the user's own."""
    from lado.server import agent_socket

    path = agent_socket.socket_path(state.home(), os.getuid())
    try:
        return agent_socket.Entry.open(path)
    except providers.base.UnsafeTempDir as error:
        raise LadoError(
            f"cannot open the Agent API: {error}; {_FOLDER_WAY_OUT[error.kind]}"
        ) from error
    except OSError as error:
        raise LadoError(f"cannot open the Agent API at {path}: {error}") from error


def already_runs(info: dict | None, host: str, port: int | None, needing: list[str]) -> str:
    """The refusal of `lado server` asked for `host` and `port` while a server runs (its
    server.json `info`, None while it starts) and the sessions `needing` it run
    (sessions_needing): the way that works to reach it, `lado ui`, or to move it there,
    `lado ui --host --port` (_ui_restart in lado.cli, a port of 0 or none kept), which in a
    container is refused as there, the container's .env setting the address; and the way
    to stop it, `--force` while those sessions run, as a plain stop refuses then."""
    from lado import update

    said = "a LADO server already runs"
    if info is not None:
        said += f" at {info['url']}"
        try:
            asked = address(host)
        except LadoError:
            asked = host  # the move's own start says why it cannot listen there
        h, p = asked, port or info["port"]
        if (h, p) == (info["host"], info["port"]):
            said += "; open it with lado ui"
        elif update.in_container():
            said += "; in a container its address is set by the container's .env"
        else:
            said += f"; to move it to {h}:{p} run lado ui --host {h} --port {p}"
    if needing:
        return (
            f"{said}; it serves the running sessions {', '.join(needing)}: to stop it anyway: "
            "lado server stop --force (their agents start it again at their next step)"
        )
    return f"{said}; to stop it: lado server stop"


def serve(host: str, port: int | None, new_token: bool, started_by: str | None = None) -> int:
    """`lado server`: serve until stopped (Ctrl-C, SIGTERM from `lado server stop`).
    `started_by` names who started it in the background (lado.server_start). It tries for
    the lock up to server_start.LOCK_WAIT, as a check of the lock holds it for milliseconds,
    a server for its life. With another server holding the lock it exits 0 without a word,
    as two starts at once are no failure, and a refusal of its start, which nobody reads,
    is journaled `server:start`; by hand it is refused (already_runs)."""
    state.close_home()
    lock = take_lock(server_start.LOCK_WAIT)
    if lock is None:
        if started_by is not None:
            return 0
        raise LadoError(already_runs(running(), host, port, sessions_needing()))
    with lock:
        bound_log()  # the lock's holder only: a server that lost never touches the log
        if info_path().exists():  # left by a server that died: journaled before it goes
            _died(info_path())
            info_path().unlink(missing_ok=True)
        remove_dead_socket()
        try:
            return _serve(host, port, new_token, started_by)
        except LadoError as error:
            if started_by is not None:
                telemetry.record("server:start", error)
            raise


def _serve(host: str, port: int | None, new_token: bool, started_by: str | None) -> int:
    import uvicorn

    from lado import update
    from lado.server import agent_socket, app, auth

    with contextlib.ExitStack() as later:
        # Before the start's read of the hooks' queues: what that read applies is a request
        # after the start (lado.runtime._hold_until).
        started = time.time()
        token = auth.token(new=new_token)
        # LADO's MCP SDK, before the agents are served: a launch's first tool list and its
        # start hook come together, and the SDK's load (over a second on a cold cache) in
        # the first one's path slowed the other, which has one attempt of 2 s
        # (agent_client.ONE_ATTEMPT), tenfold.
        from lado import mcp_server  # noqa: F401

        # Before the UI's port: a refused folder stops the start with nothing taken.
        entry = open_agent_api()
        later.callback(entry.close)
        # What the agents' hooks queued while no server ran: applied before they are served
        # live (a live request reads its own launch's first anyway).
        try:
            agent_socket.read_queues()
        except Exception as error:
            telemetry.record("server:agent-queue", error)
        sock = bind(host, port)
        listens, bound = sock.getsockname()
        listening = Listening.of(listens, bound, update.in_container())
        # Said after the start line, so that in server.log they follow the server they are
        # about, never the one before it.
        notes = [f"lado: warning: {problem}" for problem in listening.problems]
        if listening.warning:
            notes.append(f"lado: warning: {listening.warning}")
        if listening.note:
            notes.append(f"lado: note: {listening.note}")
        if app.bundle_missing(app.STATIC):
            notes.append(f"lado: warning: the web UI's bundle is missing: {app.BUILD_HINT}")
        # No access log: it would write the login link, token included, to server.log.
        application = app.create_app(token, bound, host=listens)
        config = uvicorn.Config(
            application,
            log_level="info",
            access_log=False,
            timeout_graceful_shutdown=SHUTDOWN_GRACE,
        )
        # Served: the throttle of the start that started it ends, so one that finds it gone
        # later starts another at once; a server that fails before keeps it (server_start).
        server = app.Server(
            config,
            stopping=entry.stopping,
            serving=lambda: server_start.up(state.home()),
            on_signal=arm_deadline,
        )
        url = listening.url
        info = {
            "url": url,
            "host": listens,
            "port": bound,
            "pid": os.getpid(),
            "version": lado.__version__,
            "agent_api": str(entry.path),
            "started": started,
        }
        written = info_path().with_suffix(".tmp")
        fd = os.open(written, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.fchmod(fd, 0o600)  # also a .tmp an older LADO left
        with os.fdopen(fd, "w") as out:
            out.write(json.dumps(info))
        written.replace(info_path())
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        print(
            f"{stamp} LADO server {lado.__version__} at {url}, listening on {listens}:{bound}, "
            f"pid {os.getpid()}" + (f", started by {started_by}" if started_by else ""),
            flush=True,
        )
        for line in notes:
            print(line, file=sys.stderr, flush=True)
        # Terminals a server of this LADO_HOME left open when it died: nobody reads them.
        left = terminal.close_viewers()
        if left:
            print(f"Closed {len(left)} terminal viewers left over: {', '.join(left)}", flush=True)
        # And its login windows (lado.logins): only the UI gets to them.
        left = logins.end_windows()
        if left:
            print(f"Closed {len(left)} login windows left over: {', '.join(left)}", flush=True)
        print(f"Open the UI with: lado ui (token in {auth.token_path()})", flush=True)
        # uvicorn shuts down on SIGTERM or SIGINT, then raises the signal again: end with 0
        # through the `finally` below instead of being killed by it.
        signal.signal(signal.SIGTERM, _exit)
        stop = threading.Event()
        threading.Thread(target=housekeeping, args=(stop,), daemon=True).start()
        watching = threading.Thread(target=agent_socket.watch, args=(entry, stop), daemon=True)
        watching.start()
        # The sessions' passes: only the holder of the server's lock gets here.
        global STARTED, _keeper
        STARTED, _keeper = started, Keeper(stop)
        later.callback(_forget_keeper)
        keeping = threading.Thread(target=_keeper.run, daemon=True)
        keeping.start()
        # The socket listens already: /api/health answers while the sessions come back.
        resume_sessions(application)
        try:
            server.run(sockets=[sock])
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            _keeper.wake()
            # Both got `stop` at once: the keeper's threads let go of the sessions' locks, and
            # the watcher's check under way ends before the entry closes (CHECK_EVERY fits).
            deadline = time.monotonic() + KEEP_EVERY + KEEP_JOIN
            for thread in (keeping, watching):
                thread.join(max(0.0, deadline - time.monotonic()))
            info_path().unlink(missing_ok=True)
            with contextlib.suppress(Exception):  # tmux gone or failing: nothing to end
                logins.end_windows()
    return 0


def _exit(signum, frame) -> None:
    arm_deadline()
    raise SystemExit(0)


_deadline: threading.Timer | None = None


def arm_deadline() -> None:
    """At the server's first stop signal (SIGTERM, SIGINT): its process ends by force
    (`_overran`) unless it has ended within SHUTDOWN_LIMIT. A later signal changes nothing.
    Armed at the signal, not at uvicorn's shutdown: a hang may keep its loop from getting
    there. No lock: signal handlers run on the main thread only, and a second signal runs
    inside the first's handler, so a lock would hang it; such a nested one may arm a second
    timer, which ends the process the same way."""
    global _deadline
    if _deadline is not None:
        return
    timer = threading.Timer(SHUTDOWN_LIMIT, _overran)
    timer.daemon = True
    timer.start()
    _deadline = timer


def _overran() -> None:
    """The server's stop overran SHUTDOWN_LIMIT: one line and every thread's stack to stderr
    (server.log for a server in the background), `server:stop` in the error journal while
    LADO_HOME is there (an uninstall may have deleted it: the exit makes nothing there),
    server.json removed as an ordinary end removes it, then the process ends at once with 1.
    What that cuts a kill -9 cuts too: SQLite rolls back, the kernel frees the file locks,
    the next server removes the socket, a client retries its request. No step's failure
    keeps the end from coming."""
    import faulthandler

    line = f"lado: the LADO server did not finish its stop in {SHUTDOWN_LIMIT:g}s; ending it now"
    try:
        with contextlib.suppress(Exception):
            print(f"{line}; its threads:", file=sys.stderr, flush=True)
            faulthandler.dump_traceback(sys.stderr, all_threads=True)
        home = state.home_path()
        with contextlib.suppress(Exception):
            if home.is_dir():
                telemetry.record("server:stop", LadoError(line))
        with contextlib.suppress(Exception):
            (home / "server.json").unlink(missing_ok=True)  # info_path() would make the home
    finally:
        os._exit(1)


Started = server_start.Started


def start_background(host: str | None, port: int | None, who: str = "ui") -> Started | None:
    """Start `lado server` as a process of its own that outlives the command starting it, its
    output going to server.log (lado.server_start); None when the server's lock is held (one
    is starting: wait_ready waits for it). Started by `who` (`ui` for `lado ui`), or by
    `update` for the commands of `lado update` (server_start.started_by)."""
    who = server_start.started_by(who)
    return server_start.start(who, force=True, host=host, port=port, folder=state.home())


def other_version(info: dict) -> bool:
    """Whether the running server of server.json `info` is of another LADO than this one: an
    upgrade outside `lado update` leaves the earlier LADO's server running."""
    return info.get("version") != lado.__version__


def ensure(who: str) -> dict | None:
    """The server of this LADO_HOME running and answering, for `lado start` and `lado
    attach`: started for `who` and waited for (wait_ready) when it is not, restarted on its
    address (`restart`) when it is of another LADO (other_version). The server.json of a
    server it started, with `restarted_from`, the old one's version, for a restart; None
    when one of this LADO ran already, or this process is the server (the UI's start).
    LadoError, naming server.log, when it does not come up; naming `lado server stop
    --force` when the other version's does not stop."""
    info = running()
    if info is not None and info["pid"] == os.getpid():
        return None
    if info is not None and _healthy(info["url"]):
        if not other_version(info):
            return None
        try:
            restarted = restart((info["host"], info["port"]), who=who)
        except NotStopped as error:
            raise LadoError(
                f"the running LADO server is version {info.get('version')}, this LADO is "
                f"{lado.__version__}, and stopping it failed: {error}; stop it with "
                "`lado server stop --force`, then run the command again"
            ) from error
        return {**restarted, "restarted_from": info.get("version")}
    try:
        started = server_start.start(who, force=True, folder=state.home())
    except OSError as error:
        raise LadoError(f"cannot start the LADO server: {error}; see {log_path()}") from error
    info = wait_ready(started)
    return info if started is not None else None


# LADO's own server, asked directly: a proxy of the environment (HTTP_PROXY without a
# NO_PROXY that names 127.0.0.1) would stand between `lado start` and the server it waits for.
_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _answer(ask: str | urllib.request.Request, timeout: float) -> dict | None:
    """The JSON object a server answers, asked past any proxy (_DIRECT); None for no answer,
    an error or another value."""
    with contextlib.suppress(OSError, ValueError):
        with _DIRECT.open(ask, timeout=timeout) as answer:
            said = json.load(answer)
            return said if isinstance(said, dict) else None
    return None


def health(url: str, timeout: float = 1) -> dict | None:
    """What the server at `url` answers on /api/health; None when it does not."""
    return _answer(f"{url}/api/health", timeout)


def access(url: str, token: str, timeout: float = 2) -> dict | None:
    """What the server at `url` answers on /api/access with the token: the link for another
    device by the server's environment; None when it does not answer it (an older server,
    an error)."""
    headers = {"Authorization": f"Bearer {token}"}
    return _answer(urllib.request.Request(f"{url}/api/access", headers=headers), timeout)


def _healthy(url: str) -> bool:
    said = health(url)
    return bool(said and said.get("ok") is True)


def wait_ready(started: Started | None = None, timeout: float | None = None) -> dict:
    """The server's server.json once it answers; LadoError naming server.log after
    `timeout` seconds, or at once when the server `started` ends before."""
    timeout = READY_TIMEOUT if timeout is None else timeout
    deadline = time.monotonic() + timeout
    while True:
        info = running()
        if info and _healthy(info["url"]):
            return info
        if started is not None and _gone(started.pid):
            if _held():
                started = None  # it lost the lock to another server starting: wait for that one
            else:
                with open(log_path()) as log:
                    # From the start's end of the log, or its start when the server bounded it.
                    end = log.seek(0, os.SEEK_END)
                    log.seek(started.log_from if started.log_from <= end else 0)
                    lines = log.read().strip().splitlines()
                said = f": {lines[-1]}" if lines else ""
                raise LadoError(f"the LADO server ended as it started{said}; see {log_path()}")
        if time.monotonic() > deadline:
            raise LadoError(f"the LADO server did not come up in {timeout:g}s; see {log_path()}")
        time.sleep(0.1)


def _gone(pid: int) -> bool:
    """Whether the process `pid` has ended: reaped when it is this process's child, else
    no longer there (a pid we may not signal is no longer our server's) or a zombie its
    parent has not reaped yet (a server a long-lived `lado mcp` of an earlier LADO started,
    as its child; lado.server_start leaves none to its starter now)."""
    try:
        done, _ = os.waitpid(pid, os.WNOHANG)
        return done == pid
    except ChildProcessError:
        pass
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, PermissionError):
        return True
    return _zombie(pid)


def _zombie(pid: int) -> bool:
    """Whether `pid` has ended and waits for its parent to reap it; False when that cannot
    be told."""
    with contextlib.suppress(OSError, IndexError):
        # /proc/<pid>/stat: `pid (command) state ...`; the command may hold spaces.
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z"
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        found = subprocess.run(
            ["ps", "-o", "stat=", "-p", str(pid)], capture_output=True, text=True, timeout=5
        )
        return found.stdout.strip().startswith("Z")
    return False


def keep_down() -> tuple[IO, dict | None]:
    """Stop the running server and hold its lock, so that no agent's hook, `lado mcp` or
    command starts one (lado.server_start) until the lock is closed: the open lock, and the
    server.json of the server it stopped (None when none ran). One that starts meanwhile is
    stopped too; LadoError when none stays down within STOP_TIMEOUT."""
    deadline = time.monotonic() + STOP_TIMEOUT
    stopped = None
    while True:
        stopped = stop() or stopped
        lock = take_lock()
        if lock is not None:
            return lock, stopped
        if time.monotonic() > deadline:
            raise LadoError(f"the LADO server did not stay down in {STOP_TIMEOUT:g}s")
        time.sleep(0.05)  # one starting: its server.json comes, then stop() ends it


class NotStopped(LadoError):
    """The running server did not stop for a restart (`restart`): why."""


def restart(where: tuple[str, int], who: str = "ui") -> dict:
    """Restart the running server on `where`, (host, port), for `lado ui` (another version
    or another address) or for `who` (ensure: another version): its server.json once the
    new one answers. The start's throttle is
    stamped before the old one's stop and again before its lock, held from the stop
    (keep_down), is let go, so that an agent's hook that finds no server in between starts
    none on LADO's default address: neither while the old one ends and before keep_down has
    its lock, nor after. NotStopped when the old one does not stop; LadoError when the
    server that comes up listens elsewhere (another command started it meanwhile)."""
    server_start.stamp(state.home())
    try:
        held, _ = keep_down()
    except (OSError, LadoError) as error:
        raise NotStopped(str(error)) from error
    try:
        server_start.stamp(state.home())
    finally:
        held.close()
    info = wait_ready(start_background(*where, who=who))
    if (info["host"], info["port"]) != where:
        raise LadoError(
            f"the LADO server came back at {info['url']}, listening on "
            f"{info['host']}:{info['port']}, not on {where[0]}:{where[1]}: another command "
            "started it meanwhile; stop it with `lado server stop --force`, then run `lado ui` "
            "again"
        )
    return info


def stop() -> dict | None:
    """Stop the running server and wait until its process has ended, which frees its lock;
    its server.json, or None when none runs. The lock may be another server's by then: an
    agent's hook starts one as soon as it is free (keep_down stops that one too)."""
    info = running()
    if info is None:
        return None
    os.kill(info["pid"], signal.SIGTERM)
    deadline = time.monotonic() + STOP_TIMEOUT
    while not _gone(info["pid"]):
        if time.monotonic() > deadline:
            raise LadoError(f"the LADO server (pid {info['pid']}) did not end in {STOP_TIMEOUT:g}s")
        time.sleep(0.05)
    return info


def sessions_needing() -> list[str]:
    """The sessions that need this LADO_HOME's server: the ones not stopped; none when
    lado.db cannot be read (a newer schema): the human's stop must not depend on it."""
    try:
        sessions = state.list_sessions()
    except (state.SchemaError, sqlite3.Error):
        return []
    return [s.name for s in sessions if not s.stopped_at]


def stop_by_hand(force: bool = False) -> tuple[dict | None, list[str]]:
    """`lado server stop`: stop_starting() and the sessions that need the server
    (sessions_needing). Without `force` it stops nothing and raises LadoError naming them
    while there are any; with no server and the lock free it never looks at them (and
    `running` has cleaned up after a dead server)."""
    if running() is None and not _held():
        return None, []
    names = sessions_needing()
    if names and not force:
        raise LadoError(
            f"the LADO server serves the running sessions {', '.join(names)}: stop them first "
            "with lado stop --all, or stop the server anyway with lado server stop --force; "
            "their agents start it again at their next step"
        )
    return stop_starting(), names


def stop_starting() -> dict | None:
    """`lado server stop`: stop() that also stops a server still starting, its lock taken and
    its server.json not written yet (an agent's hook started it a moment ago): it waits for
    the file, then stops that server. None when the lock is free and no server ran;
    LadoError when the lock stays held without a server for STOP_TIMEOUT (`lado update` or
    `lado uninstall` keeps it down)."""
    deadline = time.monotonic() + STOP_TIMEOUT
    while True:
        stopped = stop()
        if stopped is not None or not _held():
            return stopped
        if time.monotonic() > deadline:
            raise LadoError(
                f"the LADO server's lock ({lock_path()}) is held but no server came up in "
                f"{STOP_TIMEOUT:g}s: another LADO command (lado update, lado uninstall) keeps "
                "it down"
            )
        time.sleep(0.05)
