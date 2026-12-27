"""The one interface of the core's git (lado.git_workspace, openspec git-workspace): the
interface itself, its results and the git commands its reads run. The callers' behaviour is
held by their own tests."""

import os
from pathlib import Path, PurePosixPath

import pytest
from agent_helpers import git, lado_git

from lado import git_workspace, places, state, trusted_git
from lado.git_workspace import BRANCH, WORKTREE, GitWorkspace, LocalGitWorkspace


@pytest.fixture
def ran(monkeypatch) -> list[tuple[list[str], object]]:
    """Each git command LADO's git runs from now on, with its environment (lado_git)."""
    seen = []
    real = trusted_git._git

    def recorded(command, env, timeout):
        seen.append(lado_git(command, env))
        return real(command, env, timeout)

    monkeypatch.setattr(trusted_git, "_git", recorded)
    return seen


def test_an_implementation_missing_an_operation_cannot_be_made():
    operations = {
        name
        for name, value in vars(GitWorkspace).items()
        if getattr(value, "__isabstractmethod__", False)
    }
    assert operations >= {"work_state", "add_worktree", "worktrees", "exclude_worktrees"}
    assert operations <= set(vars(LocalGitWorkspace))  # the local one implements them all
    but_one = {name: vars(LocalGitWorkspace)[name] for name in operations - {"work_state"}}
    partial = type("Partial", (GitWorkspace,), but_one)
    with pytest.raises(TypeError, match="work_state"):
        partial()


def test_getting_a_session_s_workspace_runs_no_git(repo, ran):
    workspace = git_workspace.for_session(state.Session("s", str(repo), None, provider="claude"))
    assert workspace.root == places.local(str(repo))
    assert workspace.place == places.LOCAL
    assert ran == []


FOLDER_VERBS = [
    ("add_worktree", ("HEAD", "feature")),
    ("remove_worktree", ()),
    ("gone", ("lado/s/w1",)),
    ("tip", ("lado/s/w1", [])),
    ("work_state", ("lado/s/w1",)),
    ("has_changes", ()),
    ("detached_commits", ()),
    ("remove_work", ("lado/s/w1", [])),
]


@pytest.mark.parametrize(("verb", "rest"), FOLDER_VERBS)
@pytest.mark.parametrize("plain", ["str", "Path"])
def test_a_folder_verb_refuses_a_plain_path_by_name(repo, ran, verb, rest, plain):
    folder = repo.parent / "linked"
    with pytest.raises(TypeError, match=verb):
        getattr(git_workspace.local(str(repo)), verb)(
            str(folder) if plain == "str" else folder, *rest
        )
    assert ran == [] and not folder.exists()


@pytest.mark.parametrize(("verb", "rest"), FOLDER_VERBS)
def test_a_folder_verb_refuses_a_handle_of_another_place_by_name(repo, ran, verb, rest):
    elsewhere = places.Handle(places.Place("test-box"), PurePosixPath(str(repo.parent / "x")))
    with pytest.raises(places.ForeignPlace, match=f"{verb}.*test-box"):
        getattr(git_workspace.local(str(repo)), verb)(elsewhere, *rest)
    assert ran == []


def test_a_workspace_at_another_place_s_handle_is_refused(repo):
    elsewhere = places.Handle(places.Place("test-box"), PurePosixPath(str(repo)))
    with pytest.raises(places.ForeignPlace, match="test-box"):
        git_workspace.at(elsewhere)
    with pytest.raises(TypeError):
        git_workspace.at(str(repo))


def test_a_reported_path_becomes_a_handle_of_the_workspace_s_place(repo):
    linked = repo.parent / "linked"
    git(repo, "worktree", "add", "-q", "-b", "feature", str(linked))
    workspace = git_workspace.local(str(repo))
    entry = workspace.worktrees()[1]
    handle = workspace.handle(entry.path)
    assert handle.place == workspace.place == places.LOCAL
    assert str(handle.path) == entry.path
    assert workspace.gone(handle, "feature") == []


def test_add_worktree_with_a_handle_runs_git_as_before(repo, monkeypatch):
    seen = []
    real = trusted_git.add_worktree

    def recorded(root, path, start, new_branch=None, env=None):
        seen.append((root, path, start, new_branch))
        return real(root, path, start, new_branch, env=env)

    monkeypatch.setattr(trusted_git, "add_worktree", recorded)
    linked = repo.parent / "linked"
    git_workspace.local(str(repo)).add_worktree(places.local(str(linked)), "HEAD", "feature")
    assert seen == [(str(repo), str(linked), "HEAD", "feature")]
    assert git_workspace.at(places.local(str(linked))).current_branch() == "feature"


def test_the_root_is_a_reported_path_and_outside_git_there_is_none(repo, tmp_path):
    sub = repo / "sub"
    sub.mkdir()
    top = git_workspace.local(str(sub)).top()
    assert top.root == git(repo, "rev-parse", "--show-toplevel") and not top.not_repo
    outside = tmp_path / "plain"
    outside.mkdir()
    none = git_workspace.local(str(outside)).top()
    assert none.root is None and none.not_repo


def test_git_s_refusal_of_a_folder_is_its_first_line(tmp_path):
    folder = tmp_path / "broken"
    folder.mkdir()
    (folder / ".git").write_text("nonsense\n")
    top = git_workspace.local(str(folder)).top()
    assert top.root is None and not top.not_repo
    assert top.line.startswith("fatal: ")


def test_the_worktrees_git_lists_with_their_branches(repo):
    linked, detached = repo.parent / "linked", repo.parent / "detached"
    git(repo, "worktree", "add", "-q", "-b", "feature", str(linked))
    git(repo, "worktree", "add", "-q", "--detach", str(detached))
    entries = git_workspace.local(str(repo)).worktrees()
    real = [os.path.realpath(p) for p in (repo, linked, detached)]
    found = [(os.path.realpath(e.path), e.branch) for e in entries]
    assert found[0] == (real[0], "main")  # the main one first, the others in git's order
    assert sorted(found[1:], key=str) == sorted([(real[1], "feature"), (real[2], None)], key=str)


def test_the_environment_is_the_given_one_else_the_bound_one_else_the_process_s(repo, ran):
    given, bound = {**os.environ, "WHICH": "given"}, {**os.environ, "WHICH": "bound"}
    git_workspace.local(str(repo)).current_branch()
    git_workspace.local(str(repo), env=given).current_branch()
    token = git_workspace.GIT_ENV.set(bound)
    try:
        git_workspace.local(str(repo)).current_branch()
        git_workspace.local(str(repo), env=given).current_branch()
    finally:
        git_workspace.GIT_ENV.reset(token)
    assert [env for _, env in ran] == [None, given, bound, given]


def test_a_workspace_s_worktree_commands_run_on_its_environment_and_timeout(repo, monkeypatch):
    seen = []
    real = trusted_git._git

    def recorded(command, env, timeout):
        env = {k: v for k, v in env.items() if k != "GIT_COMMON_DIR"} if env else env
        seen.append((command[command.index("-C") + 2 :], env, timeout))
        return real(command, env, timeout)

    monkeypatch.setattr(trusted_git, "_git", recorded)
    given = {**os.environ, "WHICH": "given"}
    workspace = git_workspace.local(str(repo), env=given, timeout=20)
    linked = places.local(str(repo.parent / "linked"))
    workspace.add_worktree(linked, "HEAD", "feature")
    assert seen and all(env == given for _, env, _ in seen)  # trusted_git's add: no timeout
    seen.clear()
    workspace.worktrees()
    workspace.remove_worktree(linked)
    workspace.prune_worktrees()
    assert ["rev-parse", "--git-common-dir"] in [command for command, _, _ in seen]
    assert all((env, timeout) == (given, 20) for _, env, timeout in seen), seen


def test_listing_the_worktrees_unlocked_takes_no_lock(repo, ran):
    git_workspace.local(str(repo)).worktrees(locked=False)
    assert [command for command, _ in ran] == [["worktree", "list", "--porcelain"]]
    assert not (state.home() / "locks" / "worktrees").exists()


def test_a_work_state_read_runs_the_same_git_commands_as_before(repo, ran):
    worktree = repo / ".lado" / "worktrees" / "s" / "w1"
    git(repo, "worktree", "add", "-q", "-b", "lado/s/w1", str(worktree))
    (worktree / "f").write_text("x\n")
    git(worktree, "add", "f")
    git(worktree, "commit", "-qm", "two")
    (worktree / "g").write_text("y\n")
    work = git_workspace.local(str(repo)).work_state(places.local(str(worktree)), "lado/s/w1")
    assert (work.ahead, work.behind, work.changes, work.gone) == (1, 0, ["?? g"], [])
    assert work.last_commit.subject == "two" and work.base == "main"
    assert [command for command, _ in ran] == [
        ["rev-parse", "--verify", "--quiet", "refs/heads/lado/s/w1"],
        ["rev-list", "--left-right", "--count", "HEAD...lado/s/w1"],
        ["log", "-1", "--format=%H%x00%ct%x00%s", "lado/s/w1"],
        ["status", "--ignore-submodules=dirty", "--porcelain"],
        ["rev-parse", "--abbrev-ref", "HEAD"],
    ]
    assert all(env is None for _, env in ran)  # no binding: the process's own


def test_a_work_with_both_gone_reads_no_commit(repo, tmp_path):
    work = git_workspace.local(str(repo)).work_state(
        places.local(str(tmp_path / "none")), "lado/s/none"
    )
    assert work.gone == [WORKTREE, BRANCH] and work.last_commit is None
    assert (work.ahead, work.behind, work.changes) == (0, 0, [])


def test_the_worktrees_folder_is_excluded_in_the_common_folder_of_a_linked_worktree(repo):
    linked = repo.parent / "linked"
    git(repo, "worktree", "add", "-q", "-b", "feature", str(linked))
    git_workspace.local(str(linked)).exclude_worktrees()
    exclude = Path(repo, ".git", "info", "exclude")
    assert git_workspace.WORKTREES_EXCLUDE in exclude.read_text().splitlines()
    git_workspace.local(str(linked)).include_worktrees()
    assert git_workspace.WORKTREES_EXCLUDE not in exclude.read_text().splitlines()
