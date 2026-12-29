"""Where agents run: ExecutionBackend, the one interface every action on an agent's process
goes through (docs/design/agents.md, "Where agents run").

Its verbs start a session's host with its first agent, launch an agent, tell whether a
session is there and which agents' windows it has, kill an agent or a session, type text
into an agent, open, size and close an agent's terminal for the UI, close a home's viewers,
open a popup (optional: a backend without one refuses it by name, Unsupported) and give the
command that attaches to a session.

Its only implementation, LocalBackend, runs them in tmux on a socket: a session's backend
(for_session) on the socket its record names, so a call reaches that session's tmux server
whoever makes it and in whatever thread. A context that acts for a session already
(tmux.using, bound by session-scoped code only) keeps its socket; a session of no recorded
socket, and local(), act on the socket bound for the context, else the process's own.
LocalBackend calls `tmux.<function>` when a verb runs, so a test that replaces one sees the
verb call it.

The host's own operations (login windows, LADO's tmux server as `lado uninstall` ends it)
act on no session: they are the module's host_* functions, on this process's socket. The
names below the imports are tmux's, re-exported so that the core names no tmux.
"""

import abc
import contextlib
import dataclasses
import uuid

from lado import errors, gui_session, places, state, tmux

ExecutionError = errors.ExecutionError  # every backend's; tmux's errors are its subclasses
Missing = errors.ProgramMissing  # the backend's program cannot run at all: never "gone"
NoSocket = tmux.NoSocket
SOCKET_VARIABLE = tmux.VARIABLE
socket = tmux.socket
using = tmux.using
without_agent_vars = tmux.without_agent_vars
clean_env = tmux.clean_env

TERMINAL_VERSION = (3, 2)  # attach-session -f ignore-size (lado.terminal)


class Unsupported(ExecutionError):
    """A verb this backend cannot do: an optional one it lacks, or one its program is too
    old for (`why`)."""

    def __init__(self, verb: str, backend: "ExecutionBackend", why: str = ""):
        super().__init__(why or f"{type(backend).__name__} has no {verb}")
        self.verb = verb


@dataclasses.dataclass(frozen=True)
class Viewer:
    """An agent's terminal as the backend made it: its name, the command that attaches to
    it, its size (columns, rows)."""

    name: str
    argv: list[str]
    size: tuple[int, int]


class ExecutionBackend(abc.ABC):
    """The verbs of a place agents run in. A backend that lacks a required one cannot be
    made (TypeError); popup is optional."""

    socket: str | None  # the tmux socket it acts on; None: the context's, else the process's
    place: places.Place  # where its agents run: their working folders are handles of it

    @abc.abstractmethod
    def start_host(
        self, session: str, agent: str, cwd: places.Handle, command: list[str]
    ) -> list[str]:
        """Start the session with its first agent's window in `cwd`, a folder of the
        backend's place; what starting the host said."""

    @abc.abstractmethod
    def launch(self, session: str, agent: str, cwd: places.Handle, command: list[str]) -> None:
        """Open an agent's window in the running session, in `cwd`, a folder of the
        backend's place."""

    @abc.abstractmethod
    def alive(self, session: str) -> bool:
        """Whether the session is there; Missing and NoSocket are raised, never False."""

    @abc.abstractmethod
    def agents(self, session: str) -> list[str]:
        """The names of the session's agents' windows; an error when they cannot be listed
        (also for a gone session), never an empty list for a failure."""

    @abc.abstractmethod
    def kill(self, session: str, agent: str) -> None:
        """Close the agent's window and its program; one that is gone already is fine."""

    @abc.abstractmethod
    def kill_session(self, session: str) -> None:
        """End the session with all its agents."""

    @abc.abstractmethod
    def type_text(self, session: str, agent: str, text: str) -> None:
        """Type `text` into the agent's program and submit it."""

    @abc.abstractmethod
    def open_terminal(
        self,
        session: str,
        agent: str,
        labels: dict[str, str],
        options: dict[str, str],
        ignore_size: bool,
    ) -> Viewer:
        """A viewer of the agent's window, made with `labels` and set with `options`; with
        `ignore_size` its size counts only while no other client is attached."""

    @abc.abstractmethod
    def terminal_size(self, viewer: str) -> tuple[int, int]:
        """The viewer's window size (columns, rows)."""

    @abc.abstractmethod
    def close_terminal(self, viewer: str) -> None:
        """Remove the viewer; one that is gone already is fine."""

    @abc.abstractmethod
    def close_viewers(
        self, labels: tuple[str, str, str], home: str, session: str | None
    ) -> list[str]:
        """Remove the viewers labelled (`labels`: viewer, home, session) as `home`'s, of
        `session` when given; their names."""

    @abc.abstractmethod
    def attach_command(self, session: str) -> list[str]:
        """The command that attaches a terminal to the session."""

    def popup(self, session: str, title: str, argv: list[str], env: dict[str, str]) -> int:
        """Run `argv` in a popup on each client attached to the session; on how many."""
        raise Unsupported("popup", self)


class LocalBackend(ExecutionBackend):
    """tmux on `socket`; None: the socket bound for the context, else the process's own. Its
    place is this machine whatever its socket (a socket picks a tmux server here): a working
    folder that is not a handle of it is refused (places.served) before tmux runs."""

    place = places.LOCAL

    def __init__(self, socket: str | None):
        self.socket = socket

    def __repr__(self) -> str:
        return f"LocalBackend({self.socket!r})"

    def _on(self) -> contextlib.AbstractContextManager:
        return _on(self.socket)

    def start_host(self, session, agent, cwd, command):
        folder = str(places.served("start_host", cwd, self.place).local_path())
        with self._on():
            # The first new-session on a socket starts LADO's tmux server, whose audit
            # session its agents inherit (lado.gui_session).
            return tmux.new_session(
                session,
                agent,
                folder,
                command,
                before_attempt=lambda: gui_session.ensure_server(tmux.socket()),
            )

    def launch(self, session, agent, cwd, command):
        folder = str(places.served("launch", cwd, self.place).local_path())
        with self._on():
            tmux.new_window(session, agent, folder, command)

    def alive(self, session):
        with self._on():
            return tmux.has_session(session)

    def agents(self, session):
        with self._on():
            return tmux.list_windows(session)

    def kill(self, session, agent):
        with self._on():
            tmux.kill_window(session, agent)

    def kill_session(self, session):
        with self._on():
            tmux.kill_session(session)

    def type_text(self, session, agent, text):
        with self._on():
            tmux.send_text(session, agent, text)

    def open_terminal(self, session, agent, labels, options, ignore_size):
        with self._on():
            found = tmux.version()
            if found and found < TERMINAL_VERSION:
                why = "an agent's terminal needs tmux 3.2 or later (see `lado doctor`)"
                raise Unsupported("terminal", self, why)
            viewer = f"lado-view-{uuid.uuid4().hex[:8]}"
            own = tmux.new_viewer(viewer, labels)
            try:
                # After the main session is killed (lado stop), there is no window to link.
                tmux.link_viewer(
                    viewer, own, session, agent, {**options, "key-table": tmux.VIEWER_TABLE}
                )
                size = tmux.window_size(f"={viewer}:")
            except BaseException:
                self.close_terminal(viewer)
                raise
            return Viewer(viewer, tmux.attach_viewer_argv(viewer, ignore_size), size)

    def terminal_size(self, viewer):
        with self._on():
            return tmux.window_size(f"={viewer}:")

    def close_terminal(self, viewer):
        with self._on(), contextlib.suppress(tmux.TmuxError):  # gone with its client or window
            tmux.kill_session(viewer)

    def close_viewers(self, labels, home, session):
        closed = []
        with self._on():
            for name, viewer, of_home, of_session in tmux.sessions_with(*labels):
                if viewer == "1" and of_home == home and session in (None, of_session):
                    self.close_terminal(name)
                    closed.append(name)
        return closed

    def attach_command(self, session):
        with self._on():
            return tmux.attach_argv(session)

    def popup(self, session, title, argv, env):
        with self._on():
            return tmux.popup(session, title, argv, env)


def _on(sock: str | None) -> contextlib.AbstractContextManager:
    return tmux.using(sock) if sock else contextlib.nullcontext()


def recorded_socket(sess: state.Session | None) -> str | None:
    """The tmux socket `sess` recorded at its start; None for no row or none recorded."""
    return sess.environment.get(SOCKET_VARIABLE) if sess else None


def for_session(session: str | state.Session) -> ExecutionBackend:
    """The backend of the place `session` runs in: the tmux socket bound for the context when
    one acts for a session already (using: a hook's server half, the session's passes, a hook
    in the agent's own process), else the one its record names; no row or none recorded,
    local()'s place."""
    if (bound := tmux.bound()) is not None:
        return LocalBackend(bound[0])  # None: the session recorded none, NoSocket at use
    sess = state.get_session(session) if isinstance(session, str) else session
    return LocalBackend(recorded_socket(sess))


def local() -> ExecutionBackend:
    """The backend of this process's own place."""
    return LocalBackend(None)


# The host's own operations, on this process's socket.


def host_sessions(*options: str) -> list[list[str]]:
    """Each tmux session's name and its user options' values ('' where unset); none when
    LADO's tmux server does not run."""
    return tmux.sessions_with(*options)


def host_open_window(name: str, cwd: str, command: list[str], options: dict[str, str]) -> None:
    """A window of its own running `command` (a login window, lado.logins), its `options`
    set as it is made; it ends with `command`."""
    tmux.new_labelled_session(
        name, cwd, command, options, before_attempt=lambda: gui_session.ensure_server(socket())
    )


def host_pane_text(name: str) -> str:
    """The text of the window `name` with its history (tmux.pane_text)."""
    return tmux.pane_text(name)


def host_kill(name: str) -> None:
    tmux.kill_session(name)


def host_terminal(name: str) -> Viewer:
    """The window `name` as a terminal to attach to: never a viewer of its own."""
    return Viewer(
        name, tmux.attach_viewer_argv(name, ignore_size=False), tmux.window_size(f"={name}:")
    )


def host_server_running() -> bool:
    return tmux.server_running()


def host_kill_server() -> None:
    tmux.kill_server()


def host_pane_pids(session: str, sock: str | None) -> list[int]:
    """The process of each pane of `session`'s windows, on the tmux socket `sock` it
    recorded (None: this process's); none when it or its tmux server is gone."""
    with _on(sock):
        return tmux.pane_pids(session)
