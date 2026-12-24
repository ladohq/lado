"""LADO's own git runs no program an agent left in a session's repository: a worker plants a
setting, a hook or a filter in its worktree (and so in the repository's common git folder,
where git writes it), then each of LADO's git operations runs on it: the UI's agent details
and finish preview through the test's `lado server`, a second worker's spawn, a flow run
started and closed, the projects' unpushed scan and the workers' finish. The program only
appends to a marker file, which must never appear."""

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import httpx
import pytest
from test_agents import SESSION, wait_for

from lado import projects, runs, runtime, state
from lado.server import auth
from lado.server import run as server_run

pytestmark = pytest.mark.integration

GATED = """\
name: gated
description: the human says go
start: check
states:
  check: {gate: approval, ask: 'Go?', outcomes: {approved: end, rejected: end}}
  end: {end: true}
"""

# The hooks LADO's own git used to run: on a worktree's add, a branch's deletion, a status.
HOOKS = ("post-checkout", "reference-transaction", "post-index-change")


@dataclass
class Lab:
    repo: Path
    wt: Path  # worker w1's worktree, where the agent plants
    marker: Path
    hit: str  # a program that appends its name and arguments to the marker
    filter: str  # a filter that does so and passes its input on

    def git(self, cwd: Path, *args: str) -> str:
        """git as the agent runs it, with the repository's own settings in force."""
        done = subprocess.run(
            ["git", "-c", "protocol.file.allow=always", "-C", str(cwd), *args],
            capture_output=True,
            text=True,
            check=True,
        )
        return done.stdout

    def attributes(self, gitdir: Path, line: str) -> None:
        (gitdir / "info").mkdir(exist_ok=True)
        with open(gitdir / "info" / "attributes", "a") as file:
            file.write(line + "\n")

    def common(self) -> Path:
        return self.repo / ".git"

    def touch(self, path: Path) -> None:
        """New content of the same size and a new time: git must read the file."""
        text = path.read_text()
        path.write_text(text.swapcase())
        later = path.stat().st_mtime + 100
        os.utime(path, (later, later))


def _script(folder: Path, name: str, body: str) -> str:
    path = folder / name
    path.write_text("#!/bin/sh\n" + body)
    path.chmod(0o755)
    return str(path)


def _kit(tmp_path: Path) -> list[str]:
    from agent_helpers import install_kit

    kit = tmp_path / "kits" / "vectors"
    (kit / "flows").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: vectors\nversion: 1.0.0\n")
    (kit / "flows" / "gated.yaml").write_text(GATED)
    install_kit(kit)
    return ["default", "vectors"]


@pytest.fixture
def lab(repo, tmp_path, git_config) -> Lab:
    """A session whose repository has a few tracked files, and its worker w1, idle."""
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    marker = tmp_path / "marker"
    hit = _script(bin_, "hit", f'echo "$(basename "$0") $*" >> "{marker}"\nexit 0\n')
    filt = _script(bin_, "filter", f'echo "filter $*" >> "{marker}"\ncat\n')
    (repo / "a.txt").write_text("hello world\n")
    (repo / "dir").mkdir()
    (repo / "dir" / "c.txt").write_text("nested\n")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", "files"], check=True)
    runtime.start_session(str(repo), SESSION, None, "fake", _kit(tmp_path))
    wait_for(lambda: state.get_agent(SESSION, "supervisor").status == state.IDLE, "lead idle")
    worker = runtime.spawn_worker(SESSION, "wait", name="w1")
    wait_for(lambda: state.get_agent(SESSION, "w1").status == state.IDLE, "w1 idle")
    return Lab(repo, Path(worker.cwd), marker, hit, filt)


def _ui() -> httpx.Client:
    info = server_run.running()
    return httpx.Client(
        base_url=info["url"], headers={"Authorization": f"Bearer {auth.token()}"}, timeout=60
    )


def _lado_operations(lab: Lab) -> None:
    """Every git operation of LADO on the session's repository, then the marker checked."""
    if lab.marker.exists():  # what the planting itself ran, as the agent's git
        lab.marker.unlink()
    with _ui() as ui:
        for what in ("details", "finish-preview"):
            answer = ui.get(f"/api/sessions/{SESSION}/agents/w1/{what}")
            assert answer.status_code == 200, answer.text
    runtime.spawn_worker(SESSION, "wait", name="w2")
    wait_for(lambda: state.get_agent(SESSION, "w2").status == state.IDLE, "w2 idle")
    run = runs.start(SESSION, "gated", "check it")
    [gate] = state.open_gates(SESSION)
    runs.answer(SESSION, str(gate.id), "approve")
    assert state.get_run(SESSION, run.name).status == state.ENDED
    assert not Path(run.worktree).exists()
    projects.unpushed(lab.repo.parent)
    runtime.finish_worker(SESSION, "w2")
    runtime.finish_worker(SESSION, "w1", discard=True)
    assert not lab.wt.exists()
    ran = lab.marker.read_text() if lab.marker.exists() else ""
    assert ran == "", f"LADO's git ran the agent's program:\n{ran}"


def test_core_fsmonitor_in_the_common_config_never_runs(lab):
    lab.git(lab.wt, "config", "core.fsmonitor", lab.hit)
    lab.touch(lab.wt / "a.txt")
    _lado_operations(lab)


def test_hooks_in_the_common_hooks_folder_never_run(lab):
    for name in HOOKS:
        shutil.copy(lab.hit, lab.common() / "hooks" / name)
    lab.touch(lab.wt / "a.txt")
    _lado_operations(lab)


def _git_version() -> tuple[int, ...]:
    words = subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.split()
    return tuple(int(n) for n in words[2].split(".")[:2] if n.isdigit())


@pytest.mark.skipif(_git_version() < (2, 54), reason="hooks set in git's config came with 2.54")
def test_hooks_set_in_the_common_config_never_run(lab):
    for event in HOOKS:
        lab.git(lab.wt, "config", "--add", "hook.planted.event", event)
    lab.git(lab.wt, "config", "hook.planted.command", lab.hit)
    lab.touch(lab.wt / "a.txt")
    _lado_operations(lab)


def test_a_hooks_folder_of_core_hookspath_never_runs(lab):
    hooks = lab.wt / ".hooks"
    hooks.mkdir()
    for name in HOOKS:
        shutil.copy(lab.hit, hooks / name)
    lab.git(lab.wt, "config", "core.hooksPath", str(hooks))
    lab.touch(lab.wt / "a.txt")
    _lado_operations(lab)


@pytest.mark.parametrize("kind", ["clean", "smudge"])
def test_a_filter_named_by_the_common_attributes_never_runs(lab, kind):
    lab.git(lab.wt, "config", f"filter.x.{kind}", lab.filter)
    lab.attributes(lab.common(), "* filter=x")
    lab.touch(lab.wt / "a.txt")
    _lado_operations(lab)


def test_a_process_filter_never_runs(lab):
    lab.git(lab.wt, "config", "filter.x.process", lab.hit)
    lab.attributes(lab.common(), "* filter=x")
    lab.touch(lab.wt / "a.txt")
    _lado_operations(lab)


def test_core_fsmonitor_from_an_included_file_never_runs(lab):
    included = lab.wt / ".settings"
    included.write_text(f"[core]\n\tfsmonitor = {lab.hit}\n")
    lab.git(lab.wt, "config", "include.path", str(included))
    lab.touch(lab.wt / "a.txt")
    _lado_operations(lab)


def test_core_fsmonitor_from_a_file_included_on_the_worker_s_branch_never_runs(lab):
    included = lab.wt / ".settings"
    included.write_text(f"[core]\n\tfsmonitor = {lab.hit}\n")
    lab.git(lab.wt, "config", f"includeIf.onbranch:lado/{SESSION}/w1.path", str(included))
    lab.touch(lab.wt / "a.txt")
    _lado_operations(lab)


def test_a_worktree_s_own_config_never_runs(lab):
    lab.git(lab.wt, "config", "extensions.worktreeConfig", "true")
    lab.git(lab.wt, "config", "--worktree", "core.fsmonitor", lab.hit)
    lab.git(lab.wt, "config", "--worktree", "filter.x.clean", lab.filter)
    lab.attributes(lab.common(), "* filter=x")
    lab.touch(lab.wt / "a.txt")
    _lado_operations(lab)


def _submodule(lab: Lab, tmp_path: Path) -> Path:
    """A submodule `sub` committed in w1's worktree, checked out there; its git folder."""
    source = tmp_path / "subsource"
    subprocess.run(["git", "init", "-q", "-b", "main", str(source)], check=True)
    (source / "x.txt").write_text("sub file\n")
    subprocess.run(["git", "-C", str(source), "add", "x.txt"], check=True)
    subprocess.run(["git", "-C", str(source), "commit", "-q", "-m", "sub"], check=True)
    lab.git(lab.wt, "submodule", "add", "-q", str(source), "sub")
    lab.git(lab.wt, "commit", "-q", "-m", "add sub")
    gitdir = Path(lab.git(lab.wt / "sub", "rev-parse", "--absolute-git-dir").strip())
    return gitdir


def test_core_fsmonitor_in_a_submodule_s_config_never_runs(lab, tmp_path):
    _submodule(lab, tmp_path)
    lab.git(lab.wt / "sub", "config", "core.fsmonitor", lab.hit)
    lab.touch(lab.wt / "sub" / "x.txt")
    _lado_operations(lab)


def test_a_filter_of_a_submodule_s_config_never_runs(lab, tmp_path):
    gitdir = _submodule(lab, tmp_path)
    lab.git(lab.wt / "sub", "config", "filter.x.clean", lab.filter)
    lab.attributes(gitdir, "* filter=x")
    lab.touch(lab.wt / "sub" / "x.txt")
    _lado_operations(lab)


def test_a_partial_clone_s_upload_pack_never_runs(lab):
    """The UI's look at the work reads the branch's commit: a promisor remote would fetch
    it, missing, by its upload-pack, a program of the agent's choosing."""
    for key, value in (
        ("core.repositoryformatversion", "1"),
        ("extensions.partialClone", "origin"),
        ("remote.origin.promisor", "true"),
        ("remote.origin.url", str(lab.repo.parent / "nowhere")),
        ("remote.origin.uploadpack", lab.hit),
        ("protocol.file.allow", "always"),
    ):
        lab.git(lab.wt, "config", key, value)
    (lab.common() / "refs" / "heads" / "lado" / SESSION / "w1").write_text("1" * 40 + "\n")
    lab.marker.unlink(missing_ok=True)
    with _ui() as ui:
        for what in ("details", "finish-preview"):
            assert ui.get(f"/api/sessions/{SESSION}/agents/w1/{what}").status_code == 200
    ran = lab.marker.read_text() if lab.marker.exists() else ""
    assert ran == "", f"LADO's git ran the agent's program:\n{ran}"


def test_gpg_program_on_a_signed_commit_never_runs(lab):
    (lab.wt / "d.txt").write_text("agent work\n")
    lab.git(lab.wt, "add", "d.txt")
    lab.git(lab.wt, "commit", "-q", "-m", "agent work")
    # A signature git's log shows only through gpg.program: a gpgsig header of its own.
    head, _, message = lab.git(lab.wt, "cat-file", "commit", "HEAD").partition("\n\n")
    signature = "gpgsig -----BEGIN PGP SIGNATURE-----\n \n fake\n -----END PGP SIGNATURE-----"
    signed = subprocess.run(
        ["git", "-C", str(lab.wt), "hash-object", "-t", "commit", "-w", "--stdin"],
        input=f"{head}\n{signature}\n\n{message}",
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    lab.git(lab.wt, "update-ref", "HEAD", signed)
    lab.git(lab.wt, "config", "gpg.program", lab.hit)
    lab.git(lab.wt, "config", "log.showSignature", "true")
    _lado_operations(lab)


@pytest.mark.skipif(_git_version() < (2, 32), reason="GIT_CONFIG_GLOBAL came with git 2.32")
def test_ordinary_settings_keep_their_effect(lab, git_config, tmp_path):
    """An alias, core.autocrlf and a filter of the user's global config (as `git lfs
    install` writes it), a local author: the same work state, finish preview and run close
    as before, and the global filter runs on a new worker's checkout."""
    mark = tmp_path / "global-mark"
    script = _script(tmp_path / "bin", "global", f'echo "$*" >> "{mark}"\ncat\n')
    git_config.write_text(
        git_config.read_text() + "[alias]\n\tst = status\n[core]\n\tautocrlf = input\n"
        f'[filter "glob"]\n\tclean = {script} clean\n\tsmudge = {script} smudge\n'
    )
    (lab.repo / ".gitattributes").write_text("*.dat filter=glob\n")
    (lab.repo / "b.dat").write_text("data\n")
    subprocess.run(["git", "-C", str(lab.repo), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(lab.repo), "commit", "-q", "-m", "data"], check=True)
    (lab.wt / "d.txt").write_text("agent work\n")
    lab.git(lab.wt, "add", "d.txt")
    lab.git(lab.wt, "commit", "-q", "-m", "agent work")
    (lab.wt / "a.txt").write_text("changed\r\n")
    (lab.wt / "new.txt").write_text("untracked\n")
    work = runtime.work_state(SESSION, "w1")
    assert (work.base, work.ahead, work.behind) == ("main", 1, 1)
    assert work.changes == ["M a.txt", "?? new.txt"]  # git() strips the first space
    assert work.last_commit.subject == "agent work"
    with _ui() as ui:
        preview = ui.get(f"/api/sessions/{SESSION}/agents/w1/finish-preview").json()
    assert preview["refused"].startswith(f"branch lado/{SESSION}/w1 is not merged into main ")
    assert (preview["work"]["ahead"], preview["work"]["uncommitted"]) == (1, 2)
    mark.unlink(missing_ok=True)
    w2 = runtime.spawn_worker(SESSION, "wait", name="w2")
    assert (Path(w2.cwd) / "b.dat").read_text() == "data\n"
    assert "smudge" in mark.read_text()
    assert runtime.work_state(SESSION, "w2").changes == []
    run = runs.start(SESSION, "gated", "check it")
    [gate] = state.open_gates(SESSION)
    runs.answer(SESSION, str(gate.id), "approve")
    assert not Path(run.worktree).exists()
    wait_for(lambda: state.get_agent(SESSION, "w2").status == state.IDLE, "w2 idle")
    runtime.finish_worker(SESSION, "w2")
    assert not Path(w2.cwd).exists()
