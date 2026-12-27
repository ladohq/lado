"""The one interface of the core's git: every git command LADO runs in a session's
repository, its workers' and runs' worktrees, a folder checked to hold a session, a
project's repositories and the providers' look-ups goes through a GitWorkspace
(tests/test_git_workspace_imports.py holds the rule). Its only implementation,
LocalGitWorkspace, runs git on this machine through lado.trusted_git, so it runs no program
a repository's files name.

A workspace is got for a session (`for_session`), a handle of a folder (`at`: a worker's
worktree) or a folder of this machine of no session (`local`); getting one runs no git. Its
root and every folder its verbs name are handles of a place (lado.places), of the
workspace's own: LocalGitWorkspace serves this machine and refuses a plain path or a handle
of another place by name before git runs. Its git runs on the environment it was given,
else the one bound in the current context (GIT_ENV, bound by lado.runtime.git_environment
for a call that acts for a session in `lado server`: a finish, a run's close), else the
process's, read at each operation. The UI's own reads (the work view, the finish preview)
bind nothing: they run on the server's environment, as a login shell per request would cost
too much.

Results are parsed values and frozen records. A path git printed is a ReportedPath: the
core shows it, compares it or gives it back to the same workspace as the handle that
workspace makes of it (`handle`, of its own place), and never opens it; what must open one
(the common folder's info/exclude, the worktree lock's name, a leftover worktree's status
and removal) is done here."""

import abc
import contextlib
import contextvars
import fcntl
import hashlib
import os
import platform
import subprocess
import time
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING, NewType

from lado import places, trusted_git
from lado.errors import FolderProblem, Hint, LadoError

if TYPE_CHECKING:
    from lado import state

ReportedPath = NewType("ReportedPath", str)  # a path git printed: shown, never opened

# The environment of LADO's git in the current context, bound by a call in `lado server`
# (lado.runtime.git_environment); unset, the process's. A thread starts unbound.
GIT_ENV: contextvars.ContextVar[Mapping[str, str] | None] = contextvars.ContextVar(
    "lado_git_env", default=None
)

WORKTREE, BRANCH = "worktree", "branch"  # what of a work may be gone (gone())
WORKTREES_EXCLUDE = "/.lado/worktrees/"
WORKTREE_WAIT = 60  # seconds a worktree change waits for another one of its repository
XCODE_TOOLS = "xcode-select --install"


def macos() -> bool:
    return platform.system() == "Darwin"


def no_git(env: Mapping[str, str] | None = None) -> FolderProblem:
    """No git on the PATH of `env`, the environment git ran on; None: the process's."""
    from lado import gitcache  # the kits' cache: not for the providers' processes to load

    if macos():
        hint = Hint("Install the Xcode command line tools (or `brew install git`):", XCODE_TOOLS)
    else:
        hint = Hint(
            "Install git (or with your distribution's package manager):", "sudo apt install git"
        )
    return FolderProblem("no_git", gitcache.not_found(os.environ if env is None else env), hint)


class GitFailed(LadoError):
    """git ran and failed: git's stderr, else `git <args> failed`; with its result."""

    def __init__(self, result: subprocess.CompletedProcess, args: tuple[str, ...]) -> None:
        super().__init__(result.stderr.strip() or f"git {' '.join(args)} failed")
        self.returncode, self.stdout, self.stderr = result.returncode, result.stdout, result.stderr


def first_line(text: str) -> str:
    return next((line.strip() for line in text.splitlines() if line.strip()), "")


def _run_git(
    folder: str, *args: str, env: Mapping[str, str] | None = None, timeout: float | None = None
) -> subprocess.CompletedProcess:
    """git in `folder`, on `env`, else the bound one (GIT_ENV), else the process's."""
    if env is None:
        env = GIT_ENV.get()
    return _call(lambda: trusted_git.run(folder, *args, env=env, timeout=timeout), env)


def _call(
    call: Callable[[], subprocess.CompletedProcess], env: Mapping[str, str] | None
) -> subprocess.CompletedProcess:
    try:
        return call()
    except FileNotFoundError as exc:
        raise no_git(env) from exc
    except OSError as exc:
        raise LadoError(f"cannot run git: {exc}") from exc


def _result(result: subprocess.CompletedProcess, args: tuple[str, ...]) -> str:
    if result.returncode != 0:
        raise GitFailed(result, args)
    return result.stdout.strip()


def _git(folder: str, *args: str) -> str:
    """git's output in `folder`, stripped; GitFailed when it fails. For this module's own
    reads and the tests: the core asks a GitWorkspace."""
    return _result(_run_git(folder, *args), args)


def _worktree_lock(
    folder: str, env: Mapping[str, str] | None = None, timeout: float | None = None
) -> Path:
    """The file of the worktree lock of `folder`'s repository under LADO_HOME's
    locks/worktrees/, named by a digest of its git common directory's real path (the path
    itself may be longer than a file name can be): a repository and its linked worktrees
    share git's list of worktrees, so they share the lock. The common directory is read on
    `env` within `timeout`, as the workspace's other git."""
    from lado import state  # LADO_HOME: not for the providers' processes to load

    args = ("rev-parse", "--git-common-dir")
    found = _result(_run_git(folder, *args, env=env, timeout=timeout), args)
    common = Path(folder, found)  # relative to it
    name = hashlib.sha256(os.fsencode(os.path.realpath(common))).hexdigest()
    return state.home() / "locks" / "worktrees" / name


@contextlib.contextmanager
def _worktrees_locked(
    folder: str, env: Mapping[str, str] | None = None, timeout: float | None = None
) -> Iterator[None]:
    """Hold the worktree lock of `folder`'s repository: an exclusive lock of its file
    (_worktree_lock), the file kept. Two `git worktree` commands at once race inside git:
    each reads every worktree's files under .git/worktrees/, which the other one is still
    writing, and one fails ("failed to read .git/worktrees/<name>/commondir"). The lock
    holds across threads and processes; a process that dies lets go of it. It waits up to
    WORKTREE_WAIT for another holder, then refuses, naming the repository: a long git
    command of another start never hangs this one without a word."""
    path = _worktree_lock(folder, env, timeout)
    path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + WORKTREE_WAIT
    with open(path, "a") as lock:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise LadoError(
                        f"another change of the worktrees of {folder} still runs; try again"
                    ) from None
                time.sleep(0.02)
        yield  # closing the file lets go of the lock


@dataclass(frozen=True)
class Commit:
    sha: str
    subject: str
    at: datetime


@dataclass(frozen=True)
class WorkState:
    """Where a worker's work stands now: its branch against the repo's current branch
    (`base`) and its worktree. With its branch gone, the commits are counted from its
    worktree's HEAD (tip()); a worktree that is gone has no changes, and with both gone
    there is no work: nothing ahead or behind, no last commit."""

    branch: str
    base: str
    ahead: int  # commits on the branch that are not in base: 0 means merged
    behind: int  # commits in base that are not on the branch
    changes: list[str]  # `git status --porcelain` lines of its worktree
    last_commit: Commit | None  # None when the branch and the worktree are gone
    gone: list[str]  # of WORKTREE, BRANCH: those no longer there (gone())

    @property
    def uncommitted(self) -> int:
        return len(self.changes)


@dataclass(frozen=True)
class WorktreeEntry:
    """A worktree git lists: its folder, and the branch checked out there (None: a
    detached HEAD)."""

    path: ReportedPath
    branch: str | None


@dataclass(frozen=True)
class Top:
    """The root of the repository a folder is in (`root`), or why there is none: git says
    it is not a repository (`not_repo`), or refused with `line`."""

    root: ReportedPath | None
    not_repo: bool = False
    line: str = ""


@dataclass(frozen=True)
class Leftover:
    """A branch a cut start left, the worktree it is checked out in (None: none; `there`:
    its folder is still there), and whether they hold work."""

    branch: str
    path: ReportedPath | None
    there: bool
    holds_work: bool


def named(which: list[str], worktree: str, branch: str) -> list[str]:
    """`worktree <path>` and `branch <name>` for each of WORKTREE, BRANCH in `which`."""
    return [f"worktree {worktree}" if n == WORKTREE else f"branch {branch}" for n in which]


class GitWorkspace(abc.ABC):
    """The core's git in one repository (`root`), the folder the workspace was got for, a
    handle of its place. An operation that names a folder (a worktree) takes a handle of the
    same place and runs there, in the same repository."""

    root: places.Handle

    @property
    def place(self) -> places.Place:
        return self.root.place

    @abc.abstractmethod
    def handle(self, reported: ReportedPath) -> places.Handle:
        """A path this workspace's git printed, as a handle of its place: the only way one
        becomes a handle."""

    @abc.abstractmethod
    def current_branch(self) -> str | None:
        """The current branch; None on a detached HEAD."""

    @abc.abstractmethod
    def head_name(self) -> str:
        """HEAD's short name (`rev-parse --abbrev-ref HEAD`)."""

    @abc.abstractmethod
    def origin_url(self) -> str | None:
        """The URL of `origin` as git has it; None without one. Show it only through
        lado.runtime.public_remote."""

    @abc.abstractmethod
    def top(self) -> Top:
        """The root of the repository the folder is in, read with git's words in English."""

    @abc.abstractmethod
    def has_commit(self) -> bool:
        """Whether HEAD has a commit, git's words in English; GitFailed when git refuses."""

    @abc.abstractmethod
    def has_branch(self, name: str) -> bool:
        """Whether the local branch `name` is there."""

    @abc.abstractmethod
    def branches(self, prefix: str) -> list[str]:
        """The local branches whose names start with `prefix` (ending in "/")."""

    @abc.abstractmethod
    def add_worktree(self, path: places.Handle, start: str, new_branch: str | None = None) -> None:
        """A worktree at `path` on `start`, with `new_branch` made there, under the
        worktree lock; checked out without the repository's own filters and hooks."""

    @abc.abstractmethod
    def remove_worktree(self, path: places.Handle, force: bool = False) -> None:
        """`git worktree remove` of `path`, under the worktree lock."""

    @abc.abstractmethod
    def prune_worktrees(self) -> None:
        """`git worktree prune`, under the worktree lock."""

    @abc.abstractmethod
    def delete_branch(self, name: str) -> None:
        """`git branch -D name`."""

    @abc.abstractmethod
    def worktrees(self, locked: bool = True) -> list[WorktreeEntry]:
        """The worktrees git lists, the main one first, under the worktree lock; `locked`
        False: a read that takes no lock (the projects' unpushed scan, of repositories
        LADO may never have touched)."""

    @abc.abstractmethod
    def gone(self, worktree: places.Handle, branch: str) -> list[str]:
        """Which of a worker's or run's worktree and branch are no longer there (WORKTREE,
        BRANCH): deleted by hand, or by an end that stopped half way."""

    @abc.abstractmethod
    def tip(self, worktree: places.Handle, branch: str, missing: list[str]) -> str | None:
        """The commit the work stands on: its branch, or, with the branch gone, its
        worktree's HEAD (a branch checked out in a worktree is deleted only after a detach,
        and the detached HEAD keeps the commits); None when both are gone."""

    @abc.abstractmethod
    def work_state(self, worktree: places.Handle, branch: str) -> WorkState:
        """Where the work of a worktree and its branch stands against HEAD."""

    @abc.abstractmethod
    def merged(self, commit: str) -> bool:
        """Whether `commit` is in HEAD (`merge-base --is-ancestor`); False when git ran and
        failed; a git that cannot run raises, as every operation."""

    @abc.abstractmethod
    def has_changes(self, folder: places.Handle, *flags: str) -> bool:
        """Whether `git status --porcelain <flags>` in `folder` lists anything."""

    @abc.abstractmethod
    def remove_work(
        self, worktree: places.Handle, branch: str, missing: list[str], force: bool = False
    ) -> None:
        """Remove a worktree and its branch, but those in `missing` (gone()). Only after
        LADO's own check that no work is lost (lado.runtime.keeps_work): that check is the
        one gate, so the branch goes with `-D`. `-d` would check again by another rule,
        against the branch's upstream when it has one, and refuse a branch merged here
        whose last commits were never pushed."""

    @abc.abstractmethod
    def leftover(self, branch: str) -> Leftover:
        """`branch`, the worktree it is checked out in and whether they hold work: a commit
        HEAD lacks, or a file but those of the branch, an ignored one too."""

    @abc.abstractmethod
    def remove_leftover(self, leftover: Leftover) -> None:
        """Remove a leftover's worktree (or git's entry of a gone one) and its branch."""

    @abc.abstractmethod
    def exclude_worktrees(self) -> None:
        """Keep `.lado/worktrees/` out of `git status` (the common folder's info/exclude)."""

    @abc.abstractmethod
    def include_worktrees(self) -> None:
        """Drop exclude_worktrees' line; the file and every other line stay."""

    @abc.abstractmethod
    def filter_keys(self) -> list[tuple[str, str]]:
        """(scope, key) of each `filter.*` key the config git reads names."""

    @abc.abstractmethod
    def config_value(self, key: str) -> str | None:
        """`key`'s value in the config git reads; None unset; GitFailed when git cannot."""

    @abc.abstractmethod
    def remote_urls(self) -> list[str]:
        """The `remote.*.url` values of the config git reads."""

    @abc.abstractmethod
    def upstreams(self) -> list[tuple[str, str, str]]:
        """(branch, upstream, track) of each local branch."""

    @abc.abstractmethod
    def detached_commits(self, folder: places.Handle) -> int:
        """How many commits of a detached HEAD in `folder` no branch holds; 0 on a branch."""

    @abc.abstractmethod
    def stash_count(self) -> int:
        """How many stashes the repository has."""

    @abc.abstractmethod
    def rev_parse_path(self, *args: str) -> ReportedPath | None:
        """`rev-parse --path-format=absolute <args>`; None outside git or when git cannot
        run."""


class LocalGitWorkspace(GitWorkspace):
    """The core's git on this machine, through lado.trusted_git; its root and every folder
    a verb names are handles of this machine (places.served)."""

    def __init__(
        self,
        root: places.Handle,
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> None:
        self.root, self.env, self.timeout = root, env, timeout
        self.folder = self._here("a workspace", root)  # where its git runs

    def _here(self, verb: str, handle: places.Handle) -> str:
        """The folder on this machine of a handle a verb was given (places.served)."""
        return str(places.served(verb, handle, places.LOCAL).local_path())

    def handle(self, reported: ReportedPath) -> places.Handle:
        return places.local(reported)

    def _run(self, *args: str, folder: str | None = None) -> subprocess.CompletedProcess:
        return _run_git(folder or self.folder, *args, env=self.env, timeout=self.timeout)

    def _out(self, *args: str, folder: str | None = None) -> str:
        return _result(self._run(*args, folder=folder), args)

    def _env(self) -> Mapping[str, str] | None:
        """The given environment, else the bound one; None: the process's."""
        return self.env if self.env is not None else GIT_ENV.get()

    def current_branch(self) -> str | None:
        try:
            return self._out("symbolic-ref", "--short", "HEAD")
        except LadoError:
            return None

    def head_name(self) -> str:
        return self._out("rev-parse", "--abbrev-ref", "HEAD")

    def origin_url(self) -> str | None:
        try:
            return self._out("remote", "get-url", "origin")
        except LadoError:
            return None

    def _in_english(self, *args: str) -> subprocess.CompletedProcess:
        """git whose words decide: they must not be translated."""
        env = self._env()
        english = {**(env if env is not None else os.environ), "LC_ALL": "C"}
        return _run_git(self.folder, *args, env=english, timeout=self.timeout)

    def top(self) -> Top:
        done = self._in_english("rev-parse", "--show-toplevel")
        if done.returncode == 0:
            return Top(ReportedPath(done.stdout.strip()))
        line = first_line(done.stderr) or f"git exited {done.returncode}"
        return Top(None, "not a git repository" in done.stderr, line)

    def has_commit(self) -> bool:
        args = ("rev-parse", "--verify", "--quiet", "HEAD")
        done = self._in_english(*args)
        if done.returncode and first_line(done.stderr):  # --quiet: no commit says nothing
            raise GitFailed(done, args)
        return done.returncode == 0

    def has_branch(self, name: str) -> bool:
        return self._run("rev-parse", "--verify", "--quiet", f"refs/heads/{name}").returncode == 0

    def branches(self, prefix: str) -> list[str]:
        refs = self._out("for-each-ref", "--format=%(refname:short)", f"refs/heads/{prefix}")
        return refs.split()

    def add_worktree(self, path: places.Handle, start: str, new_branch: str | None = None) -> None:
        folder, env = self._here("add_worktree", path), self._env()
        with _worktrees_locked(self.folder, self.env, self.timeout):
            result = _call(
                lambda: trusted_git.add_worktree(self.folder, folder, start, new_branch, env=env),
                env,
            )
        _result(result, ("worktree", "add", folder))

    def _worktree(self, *args: str, locked: bool = True) -> str:
        if not locked:
            return self._out("worktree", *args)
        with _worktrees_locked(self.folder, self.env, self.timeout):
            return self._out("worktree", *args)

    def remove_worktree(self, path: places.Handle, force: bool = False) -> None:
        folder = self._here("remove_worktree", path)
        self._worktree("remove", *(["--force"] if force else []), folder)

    def prune_worktrees(self) -> None:
        self._worktree("prune")

    def delete_branch(self, name: str) -> None:
        self._out("branch", "-D", name)

    def worktrees(self, locked: bool = True) -> list[WorktreeEntry]:
        found: list[WorktreeEntry] = []
        for block in self._worktree("list", "--porcelain", locked=locked).split("\n\n"):
            lines = block.splitlines()
            if not lines or not lines[0].startswith("worktree "):
                continue
            ref = next((x.removeprefix("branch ") for x in lines if x.startswith("branch ")), None)
            path = ReportedPath(lines[0].removeprefix("worktree "))
            found.append(WorktreeEntry(path, ref.removeprefix("refs/heads/") if ref else None))
        return found

    def gone(self, worktree: places.Handle, branch: str) -> list[str]:
        missing = [] if Path(self._here("gone", worktree)).is_dir() else [WORKTREE]
        if not self.has_branch(branch):
            missing.append(BRANCH)
        return missing

    def tip(self, worktree: places.Handle, branch: str, missing: list[str]) -> str | None:
        folder = self._here("tip", worktree)
        if BRANCH not in missing:
            return branch
        if WORKTREE not in missing:
            return self._out("rev-parse", "HEAD", folder=folder)
        return None

    def work_state(self, worktree: places.Handle, branch: str) -> WorkState:
        folder = self._here("work_state", worktree)
        missing = self.gone(worktree, branch)
        behind, ahead, last = "0", "0", None
        commit = self.tip(worktree, branch, missing)
        if commit:
            counts = self._out("rev-list", "--left-right", "--count", f"HEAD...{commit}")
            behind, ahead = counts.split()
            # The commit time as seconds: git's ISO form ends in "Z" for UTC (git 2.45+),
            # which Python 3.10's fromisoformat does not read.
            log = self._out("log", "-1", "--format=%H%x00%ct%x00%s", commit)
            sha, at, subject = log.split("\0", 2)
            last = Commit(sha, subject, datetime.fromtimestamp(int(at), timezone.utc))
        changes = "" if WORKTREE in missing else self._out("status", "--porcelain", folder=folder)
        return WorkState(
            branch,
            self.head_name(),
            int(ahead),
            int(behind),
            changes.splitlines(),
            last,
            missing,
        )

    def merged(self, commit: str) -> bool:
        return self._run("merge-base", "--is-ancestor", commit, "HEAD").returncode == 0

    def has_changes(self, folder: places.Handle, *flags: str) -> bool:
        here = self._here("has_changes", folder)
        return bool(self._out("status", "--porcelain", *flags, folder=here))

    def remove_work(
        self, worktree: places.Handle, branch: str, missing: list[str], force: bool = False
    ) -> None:
        self._here("remove_work", worktree)  # refused before the prune below too
        if WORKTREE in missing:
            self.prune_worktrees()  # else git still has the branch checked out there
        else:
            self.remove_worktree(worktree, force)
        if BRANCH not in missing:
            self.delete_branch(branch)

    def leftover(self, branch: str) -> Leftover:
        path = next((e.path for e in self.worktrees() if e.branch == branch), None)
        there = path is not None and Path(path).is_dir()
        ahead = self._out("rev-list", "--count", f"HEAD..{branch}")
        holds = ahead != "0" or (there and self.has_changes(self.handle(path), "--ignored"))
        return Leftover(branch, path, there, holds)

    def remove_leftover(self, leftover: Leftover) -> None:
        if leftover.there:
            self.remove_worktree(self.handle(leftover.path))
        elif leftover.path is not None:
            self.prune_worktrees()  # its folder is gone: git still has it checked out
        self.delete_branch(leftover.branch)

    def _exclude_file(self) -> Path:
        return Path(self.folder, self._out("rev-parse", "--git-common-dir"), "info", "exclude")

    def exclude_worktrees(self) -> None:
        exclude = self._exclude_file()
        lines = exclude.read_text().splitlines() if exclude.exists() else []
        if WORKTREES_EXCLUDE in lines and "/.lado/" not in lines:
            return
        # LADO 0.3 and earlier excluded all of .lado/.
        lines = [line for line in lines if line not in ("/.lado/", WORKTREES_EXCLUDE)]
        exclude.parent.mkdir(parents=True, exist_ok=True)
        exclude.write_text("\n".join([*lines, WORKTREES_EXCLUDE]) + "\n")

    def include_worktrees(self) -> None:
        exclude = self._exclude_file()
        if not exclude.exists():
            return
        lines = exclude.read_text().splitlines()
        if WORKTREES_EXCLUDE not in lines:
            return
        kept = [line for line in lines if line != WORKTREES_EXCLUDE]
        exclude.write_text("".join(f"{line}\n" for line in kept))

    def filter_keys(self) -> list[tuple[str, str]]:
        args = ("config", "--show-scope", "--name-only", "--get-regexp", r"^filter\.")
        lines = self._run(*args).stdout.splitlines()
        return [(scope, key) for scope, _, key in (line.partition("\t") for line in lines)]

    def config_value(self, key: str) -> str | None:
        done = self._run("config", "--get", key)
        if done.returncode not in (0, 1):  # 1: not set
            raise GitFailed(done, ("config", "--get", key))
        return done.stdout.strip() or None

    def remote_urls(self) -> list[str]:
        done = self._run("config", "--get-regexp", r"^remote\..*\.url$")
        if done.returncode != 0:  # 1: none
            return []
        return [line.split(" ", 1)[1] for line in done.stdout.splitlines() if " " in line]

    def upstreams(self) -> list[tuple[str, str, str]]:
        format = "--format=%(refname:short)%00%(upstream)%00%(upstream:track)"
        refs = self._out("for-each-ref", "refs/heads", format)
        return [tuple(line.split("\0")) for line in refs.splitlines()]  # type: ignore[misc]

    def detached_commits(self, folder: places.Handle) -> int:
        here = self._here("detached_commits", folder)
        try:
            self._out("symbolic-ref", "-q", "HEAD", folder=here)
            return 0
        except GitFailed:
            pass  # detached: no branch is checked out
        args = ("rev-list", "--count", "HEAD", "--not", "--branches", "--remotes")
        return int(self._out(*args, folder=here))

    def stash_count(self) -> int:
        return len(self._out("stash", "list").splitlines())

    def rev_parse_path(self, *args: str) -> ReportedPath | None:
        try:
            done = trusted_git.run(
                self.folder, "rev-parse", "--path-format=absolute", *args, env=self._env()
            )
        except OSError:
            return None
        return ReportedPath(done.stdout.strip()) if done.returncode == 0 else None


def for_session(sess: "state.Session") -> GitWorkspace:
    """The workspace of the session's repository; runs no git."""
    return at(places.repo(sess))


def at(
    folder: places.Handle, env: Mapping[str, str] | None = None, timeout: float | None = None
) -> GitWorkspace:
    """The workspace of the folder a handle names, served at its place (this machine only:
    another place's handle is refused, ForeignPlace); git on `env` (None: the bound one,
    else the process's), each command within `timeout` seconds (None: no limit;
    TimeoutExpired passes up), but add_worktree's and rev_parse_path's, which take none
    (lado.trusted_git.add_worktree has no timeout). Runs no git."""
    return LocalGitWorkspace(folder, env, timeout)


def local(
    folder: str, env: Mapping[str, str] | None = None, timeout: float | None = None
) -> GitWorkspace:
    """The workspace of a folder of this machine with no session there yet, or of none (a
    start's checks, projects, a clone, commit authors, the providers' look-ups), as `at`."""
    return at(places.local(folder), env, timeout)
