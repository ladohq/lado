"""The contract every way of running agents keeps: the cases of ExecutionBackend and
GitWorkspace, each a function of a Contract, run on the local backend (tmux on the test's
socket, tests/integration/test_backend_contract.py, marker integration) and on the tests'
container backend (tests/container/test_container_contract.py, marker container), under the
same ids. A case added here runs on both."""

import fcntl
import os
import pty
import select
import struct
import subprocess
import termios
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass

import pytest

from lado import execution, git_workspace, places

WAIT = 15  # seconds a case waits for what a program or a terminal does


@dataclass
class Contract:
    """One backend and one workspace at their place, and the test's ways to look there."""

    backend: execution.ExecutionBackend
    workspace: git_workspace.GitWorkspace  # of a repository with one commit on main
    folder: places.Handle  # a folder of the place its programs may write in
    other: places.Handle  # a handle of another place
    read_file: Callable[[places.Handle], str]  # "" for no file
    write_file: Callable[[places.Handle, str], None]
    popup: bool  # whether the backend has a popup


def new_session() -> str:
    return f"contract-{uuid.uuid4().hex[:8]}"


def wait(check: Callable[[], bool], what: str) -> None:
    deadline = time.monotonic() + WAIT
    while not check():
        if time.monotonic() > deadline:
            raise AssertionError(f"not within {WAIT} s: {what}")
        time.sleep(0.1)


def same(reported: str | None, handle: places.Handle) -> bool:
    """Whether git's path is the handle's: at this machine by their real paths (a folder
    through a link, as macOS's /tmp); at another place as they are, never resolved here."""
    if reported is None:
        return False
    if handle.place != places.LOCAL:
        return reported == str(handle.path)
    return os.path.realpath(reported) == os.path.realpath(handle.path)


SLEEP = ["sh", "-c", "exec sleep 600"]


def started(c: Contract, program: list[str] = SLEEP) -> str:
    session = new_session()
    c.backend.start_host(session, "one", c.folder, program)
    return session


def test_start_alive_and_agents(c: Contract) -> None:
    argv = c.folder / f"argv-{uuid.uuid4().hex[:6]}"
    session = started(c, ["sh", "-c", f'echo "$# $0" > {argv.path}; exec sleep 600', "zero"])
    try:
        wait(lambda: c.read_file(argv) == "0 zero\n", "the program run with its argv alone")
        assert c.backend.alive(session)
        assert c.backend.agents(session) == ["one"]
        c.backend.launch(session, "two", c.folder, SLEEP)
        assert c.backend.agents(session) == ["one", "two"]
    finally:
        c.backend.kill_session(session)


def test_type_text_reaches_the_program(c: Contract) -> None:
    got = c.folder / f"got-{uuid.uuid4().hex[:6]}"
    reader = ["sh", "-c", f'while read l; do echo "$l" >> {got.path}; done']
    session = started(c, reader)
    try:
        c.backend.type_text(session, "one", "hello there")
        wait(lambda: c.read_file(got) == "hello there\n", "the typed line in the file")
    finally:
        c.backend.kill_session(session)


TERMINAL = (100, 30)  # the columns and rows of the test's terminal


def _attached(argv: list[str], marker: str, during: Callable[[], object]) -> tuple[str, object]:
    """What the terminal `argv` shows under a pseudo-terminal of TERMINAL's size, as the
    UI's terminal runs it, up to `marker` or WAIT; and what `during` gives while it is
    attached, once the marker is shown."""
    env = {k: v for k, v in os.environ.items() if k != "TMUX"}
    env["TERM"] = "xterm-256color"
    fd, tty = pty.openpty()
    cols, rows = TERMINAL
    fcntl.ioctl(tty, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))
    process = subprocess.Popen(
        argv, stdin=tty, stdout=tty, stderr=tty, env=env, start_new_session=True
    )
    os.close(tty)
    seen = b""
    found = None
    deadline = time.monotonic() + WAIT
    try:
        while marker.encode() not in seen and time.monotonic() < deadline:
            ready, _, _ = select.select([fd], [], [], 0.2)
            if ready:
                try:
                    seen += os.read(fd, 65536)
                except OSError:
                    break  # the command ended
        if marker.encode() in seen:
            found = during()
    finally:
        process.kill()
        process.wait()
        os.close(fd)
    return seen.decode(errors="replace"), found


def _settled(get: Callable[[], object], wanted: object) -> object:
    """`get()` once it gives `wanted`, else its last value after a few seconds."""
    deadline = time.monotonic() + 5
    while (found := get()) != wanted and time.monotonic() < deadline:
        time.sleep(0.1)
    return found


LABELS = ("@lado-contract-viewer", "@lado-contract-home", "@lado-contract-session")


def test_terminal_shows_the_window(c: Contract) -> None:
    marker = f"marker-{uuid.uuid4().hex[:8]}"
    session = started(c, ["sh", "-c", f"echo {marker}; exec sleep 600"])
    try:
        labels = dict(zip(LABELS, ("1", "home-a", session), strict=True))
        viewer = c.backend.open_terminal(session, "one", labels, {}, ignore_size=True)
        assert viewer.name != session
        cols, rows = viewer.size
        assert cols > 0 and rows > 0
        size = lambda: c.backend.terminal_size(viewer.name)  # noqa: E731
        shown, attached = _attached(
            viewer.argv, marker, lambda: _settled(size, (TERMINAL[0], TERMINAL[1] - 1))
        )
        assert marker in shown
        # The size follows the attached terminal, less the row of tmux's status line.
        assert attached == (TERMINAL[0], TERMINAL[1] - 1), attached
        other = c.backend.open_terminal(session, "one", labels, {}, ignore_size=True)
        assert c.backend.close_viewers(LABELS, "home-b", None) == []
        assert sorted(c.backend.close_viewers(LABELS, "home-a", session)) == sorted(
            [viewer.name, other.name]
        )
        assert c.backend.close_viewers(LABELS, "home-a", session) == []  # none left
        c.backend.close_terminal(viewer.name)  # gone already: fine
    finally:
        c.backend.kill_session(session)


def test_close_terminal_removes_the_viewer(c: Contract) -> None:
    session = started(c)
    try:
        labels = dict(zip(LABELS, ("1", "home-a", session), strict=True))
        viewer = c.backend.open_terminal(session, "one", labels, {}, ignore_size=False)
        c.backend.close_terminal(viewer.name)
        assert c.backend.close_viewers(LABELS, "home-a", session) == []  # it was removed
        assert c.backend.agents(session) == ["one"]  # the agent's window stays
    finally:
        c.backend.kill_session(session)


def test_attach_command_names_the_session(c: Contract) -> None:
    session = new_session()
    assert f"={session}" in c.backend.attach_command(session)


def test_kill_and_kill_session(c: Contract) -> None:
    session = started(c)
    c.backend.launch(session, "two", c.folder, SLEEP)
    c.backend.kill(session, "two")
    assert c.backend.agents(session) == ["one"]
    c.backend.kill(session, "two")  # gone already: fine
    c.backend.kill_session(session)
    assert not c.backend.alive(session)


def test_a_path_not_of_the_place_is_refused_by_name(c: Contract) -> None:
    session = new_session()
    with pytest.raises(TypeError, match="start_host"):
        c.backend.start_host(session, "one", str(c.folder.path), SLEEP)
    with pytest.raises(places.ForeignPlace, match="start_host"):
        c.backend.start_host(session, "one", c.other, SLEEP)
    with pytest.raises(places.ForeignPlace, match="add_worktree"):
        c.workspace.add_worktree(c.other, "HEAD", "lado/refused")
    assert not c.backend.alive(session)


def test_popup_or_its_refusal(c: Contract) -> None:
    session = started(c)
    try:
        if c.popup:
            assert c.backend.popup(session, "title", ["true"], {}) == 0  # no client attached
        else:
            with pytest.raises(execution.Unsupported) as refused:
                c.backend.popup(session, "title", ["true"], {})
            assert refused.value.verb == "popup"
    finally:
        c.backend.kill_session(session)


def test_workspace_reads(c: Contract) -> None:
    ws = c.workspace
    assert ws.has_commit()
    assert ws.current_branch() == "main"
    assert ws.head_name() == "main"
    assert ws.branches("") == ["main"]
    assert same(ws.top().root, ws.root)
    assert not ws.has_changes(ws.root)


def test_workspace_worktree_life(c: Contract) -> None:
    ws = c.workspace
    branch = f"lado/w-{uuid.uuid4().hex[:6]}"
    tree = ws.root / f".lado/worktrees/contract/{branch.rsplit('/', 1)[1]}"
    ws.add_worktree(tree, "HEAD", branch)
    assert [e.branch for e in ws.worktrees() if same(e.path, tree)] == [branch]
    assert ws.handle(git_workspace.ReportedPath(str(tree.path))) == tree
    assert ws.gone(tree, branch) == []
    assert ws.tip(tree, branch, []) == branch
    assert ws.work_state(tree, branch).uncommitted == 0
    c.write_file(tree / "new.txt", "new\n")
    assert ws.has_changes(tree)
    state = ws.work_state(tree, branch)
    assert (state.branch, state.ahead, state.behind, state.uncommitted) == (branch, 0, 0, 1)
    assert ws.merged(branch)
    ws.remove_worktree(tree, force=True)
    assert ws.gone(tree, branch) == [git_workspace.WORKTREE]
    ws.prune_worktrees()
    ws.delete_branch(branch)
    assert ws.gone(tree, branch) == [git_workspace.WORKTREE, git_workspace.BRANCH]
    assert ws.branches("lado/") == []


def test_workspace_excludes_and_includes_the_worktrees(c: Contract) -> None:
    """A worker's spawn and a run's start keep the worktrees folder out of git's view."""
    ws = c.workspace
    c.write_file(ws.root / ".lado/worktrees/other/file.txt", "x\n")
    assert ws.has_changes(ws.root)
    ws.exclude_worktrees()
    ws.exclude_worktrees()  # once is enough
    assert not ws.has_changes(ws.root)
    ws.include_worktrees()
    assert ws.has_changes(ws.root)


def test_workspace_leftover_and_its_removal(c: Contract) -> None:
    """A spawn that finds a cut start's branch checks it and removes it."""
    ws = c.workspace
    branch = f"lado/left-{uuid.uuid4().hex[:6]}"
    tree = ws.root / f".lado/worktrees/contract/{branch.rsplit('/', 1)[1]}"
    ws.add_worktree(tree, "HEAD", branch)
    left = ws.leftover(branch)
    assert (same(left.path, tree), left.there, left.holds_work) == (True, True, False)
    c.write_file(tree / "work.txt", "work\n")
    assert ws.leftover(branch).holds_work
    ws.remove_worktree(tree, force=True)
    gone = ws.leftover(branch)
    assert (gone.path, gone.there) == (None, False)
    ws.remove_leftover(gone)
    assert ws.gone(tree, branch) == [git_workspace.WORKTREE, git_workspace.BRANCH]
    assert ws.worktrees() and not [e for e in ws.worktrees() if e.branch == branch]


def test_workspace_remove_work(c: Contract) -> None:
    """A worker's finish removes its worktree and branch, also with changes (discard)."""
    ws = c.workspace
    branch = f"lado/done-{uuid.uuid4().hex[:6]}"
    tree = ws.root / f".lado/worktrees/contract/{branch.rsplit('/', 1)[1]}"
    ws.add_worktree(tree, "HEAD", branch)
    c.write_file(tree / "change.txt", "change\n")
    ws.remove_work(tree, branch, ws.gone(tree, branch), force=True)
    assert ws.gone(tree, branch) == [git_workspace.WORKTREE, git_workspace.BRANCH]


CASES = [
    test_start_alive_and_agents,
    test_type_text_reaches_the_program,
    test_terminal_shows_the_window,
    test_close_terminal_removes_the_viewer,
    test_attach_command_names_the_session,
    test_kill_and_kill_session,
    test_a_path_not_of_the_place_is_refused_by_name,
    test_popup_or_its_refusal,
    test_workspace_reads,
    test_workspace_worktree_life,
    test_workspace_excludes_and_includes_the_worktrees,
    test_workspace_leftover_and_its_removal,
    test_workspace_remove_work,
]


def case_id(case: Callable) -> str:
    return case.__name__.removeprefix("test_")
