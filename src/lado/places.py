"""Where the core's paths of agents and runs are: a Handle names a place and an absolute
path in it. The core's seams (lado.execution, lado.git_workspace, the launch bundle of
lado.providers.base) take handles, never plain paths, and serve only the place they run
at; the only place today is this machine (LOCAL), where a handle's path is the absolute
path the core used before handles.

Handles are made here only, from the session's records (`of` decides a session's place:
nothing is stored for it) or, with `local`, for a folder of this machine of no session.
The rows keep the path's text (`str(handle.path)`)."""

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING

from lado.errors import LadoError

if TYPE_CHECKING:
    from lado import state


@dataclass(frozen=True)
class Place:
    """Where agents run: a name; a later place adds its own value."""

    name: str


LOCAL = Place("local")  # this machine


class ForeignPlace(LadoError):
    """A handle of another place where only this machine's is served."""


@dataclass(frozen=True)
class Handle:
    """A place and an absolute POSIX path in it, as a process at the place sees it. Never
    opened through itself: a seam's implementation at the place resolves it."""

    place: Place
    path: PurePosixPath

    def __post_init__(self) -> None:
        if not self.path.is_absolute():
            raise ValueError(f"{self.path} is not an absolute path")

    def __truediv__(self, part: str) -> "Handle":
        """The path `part` in this one: relative, never leaving it (no "..")."""
        relative = PurePosixPath(part)
        if not part or relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"{part!r} is not a path in {self.path}")
        return Handle(self.place, self.path / relative)

    def local_path(self) -> Path:
        """The path on this machine; ForeignPlace for a handle of another place."""
        if self.place != LOCAL:
            raise ForeignPlace(f"{self.path} is a path of {self.place.name}, not of this machine")
        return Path(self.path)


def served(verb: str, handle: object, place: Place) -> Handle:
    """`handle`, checked before a seam's `verb` acts at `place`: TypeError for anything but a
    handle, ForeignPlace for a handle of another place, each naming the verb."""
    if not isinstance(handle, Handle):
        raise TypeError(f"{verb} takes a handle of a place, not {type(handle).__name__}")
    if handle.place != place:
        raise ForeignPlace(
            f"{verb} runs at {place.name}: {handle.path} is a path of {handle.place.name}"
        )
    return handle


def _session_of(name: str, sess: "state.Session | None") -> "state.Session | None":
    from lado import state  # LADO_HOME: not for the providers' processes to load

    return sess if sess is not None else state.get_session(name)


def of(sess: "state.Session | None") -> Place:
    """The place of a session: this machine for every session (and for no row)."""
    return LOCAL


def repo(sess: "state.Session") -> Handle:
    """The session's repository."""
    return Handle(of(sess), PurePosixPath(sess.repo))


def worktree(agent: "state.Agent", sess: "state.Session | None" = None) -> Handle:
    """The agent's working folder (a worker's worktree; the supervisor's is the repository);
    its session's row read when `sess` is not given."""
    return Handle(of(_session_of(agent.session, sess)), PurePosixPath(agent.cwd))


def run_worktree(run: "state.Run", sess: "state.Session | None" = None) -> Handle:
    """The run's worktree; its session's row read when `sess` is not given."""
    return Handle(of(_session_of(run.session, sess)), PurePosixPath(run.worktree))


def agent_folder(agent: "state.Agent", sess: "state.Session | None" = None) -> Handle:
    """The agent's config folder (lado.providers.base.config_path), not made."""
    from lado.providers import base  # it imports this module

    place = of(_session_of(agent.session, sess))
    return Handle(place, PurePosixPath(base.config_path(agent)))


def local(path: str | Path) -> Handle:
    """A folder of this machine of no session."""
    return Handle(LOCAL, PurePosixPath(path))
