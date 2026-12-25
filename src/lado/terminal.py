"""An agent's terminal for the UI: the stream of its tmux window.

A viewer is a tmux session of its own whose only window is the agent's, linked into it
(`link-window`), and one `tmux attach` client to it on a pty: whoever reads the stream
cannot reach another agent's window, and tmux's keys are off in it (no prefix, no status
line, a key table of its own with only the wheel bound). A viewer is labelled with tmux user
options as it is made (VIEWER, HOME, SESSION): `lado stop` and the UI server's start find
their viewers by these labels only, never by name.

In VIEW nothing is written to the client (`Terminal.write` refuses), and its pty always has
the window's size (`Terminal.follow_window`), so it never changes it; tmux's ignore-size
flag also keeps it out while another client is attached. The client is not tmux's read-only
kind: with one attached, tmux refuses LADO's own send-keys ("client is read-only"). In
CONTROL the input goes to the agent, and tmux gives the window the size of the client that
was active last (`window-size latest`), also for the human's `lado attach`.

An agent without a terminal (unknown, its session stopped, its window gone; later an agent
that runs over ACP) raises NoTerminal. The stream is blocking: the UI server reads it in a
thread.
"""

import fcntl
import os
import pty
import select
import signal
import struct
import subprocess
import termios

from lado import execution, logins, state, telemetry

VIEW, CONTROL = "view", "control"
MODES = (VIEW, CONTROL)
VIEWER, HOME, SESSION = "@lado-viewer", "@lado-home", "@lado-session"
VERSION = execution.TERMINAL_VERSION  # attach-session -f ignore-size (never read-only: see above)
READ_SIZE = 65536


class NoTerminal(Exception):
    """The agent has no terminal to show; the text says why."""


class ReadOnly(Exception):
    """Input to a terminal opened to view."""


def _check(session: str, agent: str) -> state.Session:
    """The session's row, when the agent may have a terminal there."""
    sess = state.get_session(session)
    if sess is None:
        raise NoTerminal(f'unknown session "{session}"')
    if sess.stopped_at:
        raise NoTerminal(f'session "{session}" is stopped')
    if state.get_agent(session, agent) is None:
        raise NoTerminal(f'no agent "{agent}" in session "{session}"')
    return sess


def _home() -> str:
    return str(state.home().resolve())


def _options(mode: str) -> dict[str, str]:
    return {
        "prefix": "None",
        "prefix2": "None",
        "status": "off",
        "mouse": "on" if mode == CONTROL else "off",  # the wheel's bindings need it
    }


def open(session: str, agent: str, mode: str) -> "Terminal":
    """The agent's terminal: a viewer session with its window, and a client attached to it."""
    if mode not in MODES:
        raise ValueError(f"mode is {' or '.join(MODES)}, not {mode}")
    sess = _check(session, agent)
    # The session's backend, kept by the terminal: its size checks and its close, later and
    # in another thread, reach the session's own tmux server.
    backend = execution.for_session(sess)
    labels = {VIEWER: "1", HOME: _home(), SESSION: session}
    try:
        viewer = backend.open_terminal(session, agent, labels, _options(mode), mode == VIEW)
    except execution.Unsupported as error:
        raise NoTerminal(str(error)) from error
    except execution.ExecutionError as error:
        raise NoTerminal(f'agent "{agent}" has no window: {error}') from error
    try:
        process, fd = _attach(viewer.argv, viewer.size)
    except BaseException:
        backend.close_terminal(viewer.name)
        raise
    return Terminal(session, agent, viewer.name, mode, process, fd, viewer.size, backend)


def _attach(argv: list[str], size: tuple[int, int]) -> tuple[subprocess.Popen, int]:
    """Run `argv`, an attach to a terminal, on a new pty of `size`: the process and the
    pty's end."""
    master, slave = pty.openpty()
    try:
        _set_size(slave, size)
        # Not inside the tmux of whoever started the server: tmux would refuse to nest.
        env = {k: v for k, v in execution.clean_env().items() if k != "TMUX"}
        env["TERM"] = "xterm-256color"
        process = subprocess.Popen(
            argv,
            stdin=slave,
            stdout=slave,
            stderr=slave,
            env=env,
            start_new_session=True,
        )
    except BaseException:
        os.close(master)
        raise
    finally:
        os.close(slave)
    return process, master


def _set_size(fd: int, size: tuple[int, int]) -> None:
    cols, rows = size
    fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))


class Terminal:
    """One open terminal: read its output, write input (CONTROL), follow sizes, close."""

    def __init__(
        self,
        session: str,
        agent: str,
        viewer: str,
        mode: str,
        process: subprocess.Popen,
        fd: int,
        size: tuple[int, int],
        backend: execution.ExecutionBackend,
        keep: bool = False,
    ):
        self.session, self.agent, self.viewer, self.mode = session, agent, viewer, mode
        self.process, self.fd, self.size = process, fd, size
        self.backend = backend  # where the viewer is
        self.keep = keep  # the session attached to is not the terminal's own (a login window)
        self.closed = False

    def read(self, timeout: float = 0.25) -> bytes | None:
        """The output that came, b"" when none came within `timeout` seconds, None at the
        end (the client ended: the viewer or the agent's window is gone)."""
        if self.closed:
            return None
        try:
            ready, _, _ = select.select([self.fd], [], [], timeout)
            if not ready:
                return b""
            return os.read(self.fd, READ_SIZE) or None
        except (OSError, ValueError):  # EIO once the client is gone; closed meanwhile
            return None

    def write(self, data: bytes) -> None:
        if self.mode != CONTROL:
            raise ReadOnly("this terminal is open to view: take control to type")
        while data:
            data = data[os.write(self.fd, data) :]

    def resize(self, size: tuple[int, int]) -> None:
        _set_size(self.fd, size)
        self.size = size
        self.process.send_signal(signal.SIGWINCH)

    def follow_window(self) -> tuple[int, int] | None:
        """VIEW: keep the client as large as the window (whose size the human or a CONTROL
        client sets), or it shows only a part of it. The new size when it changed."""
        try:
            size = self.backend.terminal_size(self.viewer)
        except execution.ExecutionError:
            return None  # the viewer is gone: read() ends
        if size == self.size:
            return None
        self.resize(size)
        return size

    def close(self) -> None:
        """End the client and remove the viewer; the agent and its window stay."""
        if self.closed:
            return
        self.closed = True
        self.process.terminate()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        os.close(self.fd)
        if not self.keep:
            self.backend.close_terminal(self.viewer)


def open_login(provider: str) -> Terminal:
    """The terminal of `provider`'s login window (lado.logins), in CONTROL: a client
    attached to the window's own session, which nobody else owns, so no viewer; closing it
    leaves the window and its command running. A window whose command ended is attached to
    as well, for the UI to learn how it ended (lado.logins.look)."""
    found = logins.windows().get(provider)
    if found is None:
        raise NoTerminal(f"no login window of {provider} is open")
    name = found.name
    try:
        window = execution.host_terminal(name)
        process, fd = _attach(window.argv, window.size)
    except execution.ExecutionError as error:
        raise NoTerminal(f"the login window of {provider} ended: {error}") from error
    return Terminal(
        name, provider, name, CONTROL, process, fd, window.size, execution.local(), True
    )


def login_ended(provider: str) -> NoTerminal | None:
    """Why `provider`'s login terminal ended for good: its command ended, or its window is
    gone (Close); None while it runs."""
    if provider in logins.open_windows():
        return None
    return NoTerminal(f"the login window of {provider} ended")


def ended(session: str, agent: str) -> NoTerminal | None:
    """Why the agent's terminal ended for good (a new one would fail as well), or None when
    a new one may open."""
    try:
        sess = _check(session, agent)
    except NoTerminal as gone:
        return gone
    backend = execution.for_session(sess)
    if not backend.alive(session):
        return NoTerminal(f'the tmux session of "{session}" is gone')
    try:
        shown = backend.agents(session)
    except (execution.Missing, execution.NoSocket):
        raise
    except execution.ExecutionError:
        shown = []  # gone meanwhile
    if agent not in shown:
        return NoTerminal(f'agent "{agent}" has no window')
    return None


def close_viewers(session: str | None = None) -> list[str]:
    """Remove this LADO_HOME's viewers (of one LADO session, when given), found by their
    labels only: a session named like a viewer, or another LADO_HOME's viewer, stays. Their
    clients end, and the UI's streams with them. The names of the viewers removed."""
    labels = (VIEWER, HOME, SESSION)
    if session is not None:
        return execution.for_session(session).close_viewers(labels, _home(), session)
    closed = execution.local().close_viewers(labels, _home(), None)
    # A viewer is made on its session's socket: each other one a session recorded. Read only
    # and on any schema, so neither the server's start nor an uninstall makes lado.db.
    # Such a socket's cleanup is a courtesy: a tmux there that fails (another version's
    # server) is journaled and skipped, never stops the server's start or an uninstall.
    for sock in sorted(set(state.recorded_sockets().values()) - {execution.socket()}):
        try:
            closed += execution.LocalBackend(sock).close_viewers(labels, _home(), None)
        except execution.ExecutionError as error:
            telemetry.record("terminal:close_viewers", error)
    return closed
