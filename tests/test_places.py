"""A handle of a place (lado.places): a place and an absolute path in it, made from the
session's records; the local place gives the path the core used before handles."""

from pathlib import Path, PurePosixPath

import pytest

from lado import places, state
from lado.providers import base


def _session(name: str = "s", repo: str = "/work/My Repo") -> state.Session:
    state.add_session(state.Session(name, repo, None, provider="claude"))
    return state.get_session(name)


def test_a_local_handle_is_the_same_path():
    handle = places.local("/work/My Repo/.lado/worktrees/s/w1")
    assert handle.place == places.LOCAL
    assert handle.local_path() == Path("/work/My Repo/.lado/worktrees/s/w1")
    assert str(handle.path) == str(Path("/work/My Repo/.lado/worktrees/s/w1"))


def test_a_handle_joins_relative_parts():
    root = places.local("/work/r")
    assert (root / "a").path == PurePosixPath("/work/r/a")
    assert (root / ".lado" / "worktrees").path == PurePosixPath("/work/r/.lado/worktrees")
    assert (root / "x/y").path == PurePosixPath("/work/r/x/y")
    assert (root / "a").place == places.LOCAL


@pytest.mark.parametrize("part", ["..", "a/../b", "/etc", ""])
def test_a_join_out_of_the_folder_is_refused(part):
    with pytest.raises(ValueError):
        places.local("/work/r") / part


def test_a_relative_path_is_no_handle():
    with pytest.raises(ValueError):
        places.local("work/r")


def test_another_place_s_handle_has_no_local_path():
    handle = places.Handle(places.Place("test-box"), PurePosixPath("/srv/r"))
    with pytest.raises(places.ForeignPlace, match="test-box"):
        handle.local_path()


def test_every_session_is_local():
    assert places.of(_session()) == places.LOCAL


def test_the_record_handles_give_the_rows_strings(lado_home):
    sess = _session()
    worker = state.Agent(
        "s", "w1", "dev", "/work/My Repo/.lado/worktrees/s/w1", "b", None, "idle", "claude"
    )
    run = state.Run("s", "task/x", "task", "{}", {}, "x", "build", "/work/My Repo/r", "b")
    assert places.repo(sess) == places.local("/work/My Repo")
    assert places.worktree(worker) == places.local(worker.cwd)
    assert places.worktree(worker, sess) == places.local(worker.cwd)
    assert places.run_worktree(run) == places.local(run.worktree)
    assert places.run_worktree(run, sess) == places.local(run.worktree)
    assert places.agent_folder(worker) == places.local(str(base.config_path(worker)))
    assert places.agent_folder(worker, sess) == places.local(str(base.config_path(worker)))
