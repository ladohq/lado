"""The core's refusals that sit below it: LadoError, and why a folder cannot hold a session
(FolderProblem, with its Hint); and the neutral errors of every way of running agents
(ExecutionError, ProgramMissing). A leaf module, so that lado.git_workspace, which the
providers import, raises the same classes as lado.runtime, which re-exports them."""

from dataclasses import dataclass
from typing import Literal


class LadoError(RuntimeError):
    # The name the error journal and the statistics give these types (lado.telemetry),
    # from before they moved here; lado.runtime still has them.
    __module__ = "lado.runtime"


FolderProblemKind = Literal[
    "missing",
    "not_folder",
    "no_git",
    "git_broken",
    "not_repo",
    "git_refused",
    "no_commits",
    "in_project",  # inside LADO's projects/: lado.projects.refusal
]


@dataclass(frozen=True)
class Hint:
    """What the human can do about a refusal: a sentence and one command to copy, then
    `more` steps, each with its own sentence and command (the UI shows the first; a step
    that needs more has a way of its own there, lado.clone.ServerWay)."""

    text: str
    command: str
    more: tuple["Hint", ...] = ()

    def lines(self) -> list[str]:
        """Each step as its line, as the CLI prints them."""
        return [f"{self.text} {self.command}", *(f"{s.text} {s.command}" for s in self.more)]

    def line(self) -> str:
        """The hint as one line, as `lado doctor` and the kits' git failures print it."""
        return ". ".join(self.lines())


class FolderProblem(LadoError):
    """Why a folder cannot hold a session (`check_repo`), by kind, with a hint when the
    human can fix it. A LadoError, so every caller that refuses on one refuses on this."""

    __module__ = "lado.runtime"

    def __init__(self, kind: FolderProblemKind, text: str, hint: Hint | None = None) -> None:
        super().__init__(text)
        self.kind = kind
        self.hint = hint


class ExecutionError(RuntimeError):
    """An action on an agent's process failed (lado.execution), whatever backend ran it:
    tmux's errors are its subclasses. Not a LadoError: a backend's failure is no refusal of
    the core (runtime.REFUSALS) unless a caller says so."""


class ProgramMissing(ExecutionError):
    """The backend's program cannot run at all: it says nothing about a session or window,
    so a caller never reads it as "gone"."""
