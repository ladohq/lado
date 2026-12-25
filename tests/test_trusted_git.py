"""lado.trusted_git: LADO's own git in a session's repository, with real git in a temporary
folder; the planted programs only append to a marker file."""

import ast
import os
import subprocess
import threading
import time
from pathlib import Path

import pytest

from lado import trusted_git


def _git(cwd: Path, *args: str) -> str:
    """git as an agent or the human runs it: the repository's settings in force."""
    done = subprocess.run(
        ["git", "-c", "protocol.file.allow=always", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        check=True,
    )
    return done.stdout


def _git_version() -> tuple[int, ...]:
    words = subprocess.run(["git", "--version"], capture_output=True, text=True).stdout.split()
    return tuple(int(n) for n in words[2].split(".")[:2] if n.isdigit())


# GIT_CONFIG_GLOBAL, which the `git_config` fixture sets, came with git 2.32.
global_config = pytest.mark.skipif(
    _git_version() < (2, 32), reason="GIT_CONFIG_GLOBAL came with git 2.32"
)


class Lab:
    """A repository with a few files, a linked worktree `wt` on branch `agent` with a commit
    of its own, and the planted programs `hit` and `filter`."""

    def __init__(self, base: Path):
        self.base = base
        self.repo, self.wt, self.marker = base / "repo", base / "wt", base / "marker"
        bin_ = base / "bin"
        bin_.mkdir()
        self.hit = self._script(bin_ / "hit", f'echo "hit $*" >> "{self.marker}"\nexit 0\n')
        self.filter = self._script(bin_ / "filter", f'echo "filter $*" >> "{self.marker}"\ncat\n')
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        (self.repo / "a.txt").write_text("hello world\n")
        (self.repo / "dir").mkdir()
        (self.repo / "dir" / "c.txt").write_text("nested\n")
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "-m", "first")
        _git(self.repo, "worktree", "add", "-q", "-b", "agent", str(self.wt), "HEAD")
        (self.wt / "d.txt").write_text("agent work\n")
        _git(self.wt, "add", "d.txt")
        _git(self.wt, "commit", "-q", "-m", "agent work")

    @staticmethod
    def _script(path: Path, body: str) -> str:
        path.write_text("#!/bin/sh\n" + body)
        path.chmod(0o755)
        return str(path)

    @property
    def common(self) -> Path:
        return self.repo / ".git"

    def attributes(self, gitdir: Path, line: str) -> None:
        (gitdir / "info").mkdir(exist_ok=True)
        with open(gitdir / "info" / "attributes", "a") as file:
            file.write(line + "\n")

    def touch(self, path: Path) -> None:
        """New content of the same size and a new time: git must read the file."""
        path.write_text(path.read_text().swapcase())
        later = path.stat().st_mtime + 100
        os.utime(path, (later, later))

    def ran(self) -> str:
        return self.marker.read_text() if self.marker.exists() else ""


@pytest.fixture
def lab(tmp_path, git_config) -> Lab:
    return Lab(tmp_path)


@pytest.fixture
def temp(tmp_path, monkeypatch) -> Path:
    """The temporary folder the replaced common folders are made in, watched."""
    folder = tmp_path / "temp"
    folder.mkdir()
    monkeypatch.setattr(trusted_git.tempfile, "tempdir", str(folder))
    return folder


def test_argv_puts_the_overrides_before_the_folder():
    argv = trusted_git.argv("/r", "status", "--porcelain")
    assert argv[:2] == ["git", "--no-optional-locks"]
    assert argv[-4:] == ["-C", "/r", "status", "--porcelain"]
    pairs = argv[2:-4]
    assert pairs[::2] == ["-c"] * len(trusted_git.FIXED)
    assert pairs[1::2] == list(trusted_git.FIXED)
    assert "core.fsmonitor=" in trusted_git.FIXED
    assert "core.hooksPath=/dev/null" in trusted_git.FIXED


@pytest.mark.parametrize(
    "args",
    [
        ("diff",),
        ("checkout", "x"),
        ("merge", "x"),
        ("commit", "-m", "x"),
        ("worktree", "add", "p", "HEAD"),
        ("worktree", "move", "a", "b"),
        ("stash", "pop"),
        ("config", "user.name", "x"),
        ("remote", "add", "o", "u"),
        ("branch", "-m", "a", "b"),
        ("branch", "--set-upstream-to", "main"),
        ("branch", "x"),
        (),
    ],
)
def test_a_command_the_module_does_not_know_is_refused(lab, args):
    with pytest.raises(ValueError, match="not one LADO runs"):
        trusted_git.run(str(lab.repo), *args)


def test_known_commands_run(lab):
    assert trusted_git.run(str(lab.repo), "rev-parse", "--abbrev-ref", "HEAD").stdout == "main\n"
    listed = trusted_git.run(str(lab.repo), "config", "--get", "user.name")
    assert listed.returncode == 0 and listed.stdout.strip()
    assert trusted_git.run(str(lab.repo), "worktree", "list", "--porcelain").returncode == 0
    assert trusted_git.run(str(lab.repo), "stash", "list").returncode == 0
    assert trusted_git.run(str(lab.repo), "branch", "--list", "agent").stdout.strip() == "+ agent"


def test_commands_that_change_refs_run_on_a_replaced_folder(lab, monkeypatch):
    """They run hooks; git 2.54 also runs those its config names, past core.hooksPath."""
    real, seen = subprocess.run, []

    def run(cmd, **kwargs):
        if cmd[0] == "git":
            args = cmd[cmd.index("-C") + 2 :]
            seen.append((args[:2], "GIT_COMMON_DIR" in (kwargs.get("env") or {})))
        return real(cmd, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "run", run)
        trusted_git.add_worktree(str(lab.repo), str(lab.base / "new"), "HEAD", "fresh")
        trusted_git.run(str(lab.repo), "worktree", "remove", str(lab.base / "new"))
        trusted_git.run(str(lab.repo), "branch", "-D", "fresh")
    assert seen == [
        (["worktree", "add"], True),
        (["reset", "--hard"], True),
        (["worktree", "remove"], True),
        (["branch", "-D"], True),
    ]


def test_the_replaced_folder_links_all_but_the_config_hooks_and_info(lab, temp, monkeypatch):
    (lab.common / "info" / "attributes").write_text("* filter=x\n")
    seen = {}

    def look(cmd, **kwargs):
        shadow = Path(kwargs["env"]["GIT_COMMON_DIR"])
        seen["entries"] = {e.name: e.is_symlink() for e in shadow.iterdir()}
        seen["hooks"] = list((shadow / "hooks").iterdir())
        seen["info"] = {e.name: os.readlink(e) for e in (shadow / "info").iterdir()}
        seen["config"] = (shadow / "config").read_text()
        seen["mode"] = shadow.stat().st_mode & 0o777
        return subprocess.CompletedProcess(cmd, 0, "", "")

    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "run", look)
        trusted_git.run(str(lab.wt), "status", "--porcelain")
    real = {e.name for e in lab.common.iterdir()}
    assert {n for n, link in seen["entries"].items() if link} == real - {
        "config",
        "hooks",
        "info",
    }
    assert {n for n, link in seen["entries"].items() if not link} == {"config", "hooks", "info"}
    assert seen["hooks"] == []
    assert seen["info"] == {"exclude": str(lab.common / "info" / "exclude")}
    assert seen["mode"] == 0o700
    assert list(temp.iterdir()) == []  # gone after the call


def test_the_replaced_config_holds_only_allowed_keys_and_follows_no_include(lab, temp, monkeypatch):
    included = lab.base / "included"
    included.write_text("[core]\n\tignorecase = true\n")
    (lab.common / "config").write_text(
        "[core]\n"
        "\trepositoryformatversion = 0\n"
        "\tFileMode = false\n"
        "\tfsmonitor = /x/hit\n"
        "\tattributesFile = /x/attrs\n"
        "\thooksPath = /x\n"
        '[core "sub"]\n\tautocrlf = true\n'
        "[core.old]\n\tautocrlf = true\n"
        f"[include]\n\tpath = {included}\n"
        '[filter "x"]\n\tclean = /x/hit\n'
        "[extensions]\n\tworktreeConfig = true\n\tobjectFormat = sha1\n"
        '[Core]\n\tquotePath = "fa\\\\l\\"se" ; a comment\n'
    )
    seen = {}

    def look(cmd, **kwargs):
        seen["config"] = Path(kwargs["env"]["GIT_COMMON_DIR"], "config").read_text()
        return subprocess.CompletedProcess(cmd, 0, "", "")

    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "run", look)
        trusted_git.run(str(lab.wt), "status", "--porcelain")
    shadow = lab.base / "shadow.cfg"
    shadow.write_text(seen["config"])
    listed = _git(lab.base, "config", "--file", str(shadow), "--list").splitlines()
    assert listed == [
        "core.repositoryformatversion=0",
        "core.filemode=false",
        'core.quotepath=fa\\l"se',
        "extensions.objectformat=sha1",
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("[core]\n\tbare\n", [("core", "bare", "true")]),
        ("[CORE]\n\tIgnoreCase = TRUE # yes\n", [("core", "ignorecase", "TRUE")]),
        ('[core]\n\tautocrlf = "in;put"\n', [("core", "autocrlf", "in;put")]),
        ("[core]\n\teol = a\\tb\n", [("core", "eol", "a\tb")]),
        ("[core] eol = lf\n", [("core", "eol", "lf")]),
        ("[core]\n\teol = l\\\nf\n", [("core", "eol", "lf")]),
        ("[core]\r\n\teol = lf\r\n", [("core", "eol", "lf")]),
        ('[core]\n\teol = "lf\n\tbare = true\n', [("core", "bare", "true")]),
        ("[core]\n\teol = l\\qf\n\tbare\n", [("core", "bare", "true")]),
        ("[core]\n\t%eol = lf\n\tbare\n", [("core", "bare", "true")]),
        ("[core]\n\teol lf\n", []),
        ('[core "x"]\n\teol = lf\n', []),
        ("\teol = lf\n", []),
        ("[core\n\teol = lf\n", []),
    ],
)
def test_the_config_reader(text, expected):
    assert trusted_git.read_config(text) == expected


def test_the_common_folder_is_found_from_files_without_a_git_process(lab, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError(f"a process started: {args}")

    monkeypatch.setattr(trusted_git.subprocess, "run", refuse)
    assert trusted_git.git_dirs(str(lab.wt), None)[1] == lab.common.resolve()
    assert trusted_git.git_dirs(str(lab.repo), None) == (lab.common.resolve(),) * 2


def test_a_subfolder_s_common_folder_is_asked_of_git(lab):
    assert trusted_git.git_dirs(str(lab.wt / "dir"), None)[1] == lab.common.resolve()


def test_no_folder_is_left_after_a_failing_command(lab, temp, monkeypatch):
    def fail(cmd, **kwargs):
        raise subprocess.TimeoutExpired(cmd, 1)

    monkeypatch.setattr(subprocess, "run", fail)
    with pytest.raises(subprocess.TimeoutExpired):
        trusted_git.run(str(lab.wt), "status", "--porcelain")
    assert list(temp.iterdir()) == []


def test_a_folder_outside_git_gives_git_s_own_refusal(tmp_path):
    done = trusted_git.run(str(tmp_path), "status", "--porcelain")
    assert done.returncode != 0 and "not a git repository" in done.stderr
    (tmp_path / ".git").write_text("gitdir: /nowhere\n")
    done = trusted_git.run(str(tmp_path), "status", "--porcelain")
    assert done.returncode != 0 and done.stderr.startswith("fatal: ")


def test_planted_programs_never_run(lab):
    _git(lab.wt, "config", "core.fsmonitor", lab.hit)
    _git(lab.wt, "config", "filter.x.clean", lab.filter)
    _git(lab.wt, "config", "filter.x.smudge", lab.filter)
    lab.attributes(lab.common, "* filter=x")
    for name in ("post-checkout", "reference-transaction", "post-index-change"):
        hook = lab.common / "hooks" / name
        hook.write_text(f"#!/bin/sh\necho {name} >> {lab.marker}\n")
        hook.chmod(0o755)
    lab.touch(lab.wt / "a.txt")
    lab.marker.unlink(missing_ok=True)
    assert trusted_git.status(str(lab.wt), "--porcelain").stdout == " M a.txt\n"
    assert trusted_git.run(str(lab.repo), "status", "--porcelain").returncode == 0
    new = lab.base / "new"
    assert trusted_git.add_worktree(str(lab.repo), str(new), "HEAD", "fresh").returncode == 0
    assert (new / "a.txt").read_text() == "hello world\n"
    assert trusted_git.run(str(lab.repo), "worktree", "remove", str(new)).returncode == 0
    assert trusted_git.run(str(lab.repo), "branch", "-D", "fresh").returncode == 0
    assert lab.ran() == ""


def test_status_stores_the_refreshed_index(lab):
    """As the agent's own `git status` does: a file whose time changed but not its content
    is read once, not on every request (the work view asks often)."""
    later = int((lab.wt / "a.txt").stat().st_mtime) + 100
    os.utime(lab.wt / "a.txt", (later, later))
    assert trusted_git.status(str(lab.wt), "--porcelain").stdout == ""
    assert f"mtime: {later}:" in _git(lab.wt, "ls-files", "--debug", "a.txt")


# git 2.54 runs hooks its config names (`hook.<name>.event`, `hook.<name>.command`), which
# core.hooksPath does not switch off.
config_hooks = pytest.mark.skipif(
    _git_version() < (2, 54), reason="hooks set in git's config came with git 2.54"
)


@config_hooks
@pytest.mark.parametrize("where", ["common config", "config.worktree"])
def test_hooks_set_in_the_config_never_run(lab, where):
    scope = []
    if where == "config.worktree":
        _git(lab.repo, "config", "extensions.worktreeConfig", "true")
        scope = ["--worktree"]
    for event in ("reference-transaction", "post-checkout", "post-index-change"):
        _git(lab.repo, "config", *scope, "--add", "hook.planted.event", event)
    _git(lab.repo, "config", *scope, "hook.planted.command", f"{lab.hit} config-hook")
    lab.touch(lab.repo / "a.txt")
    new = lab.base / "new"
    assert trusted_git.add_worktree(str(lab.repo), str(new), "HEAD", "fresh").returncode == 0
    assert trusted_git.status(str(lab.repo), "--porcelain").returncode == 0
    assert trusted_git.run(str(lab.repo), "worktree", "remove", str(new)).returncode == 0
    assert trusted_git.run(str(lab.repo), "worktree", "prune").returncode == 0
    assert trusted_git.run(str(lab.repo), "branch", "-D", "fresh").returncode == 0
    assert lab.ran() == ""


def test_a_partial_clone_s_fetch_never_runs_a_program(lab):
    """A promisor remote's upload-pack is a program; git fetches a missing object from it
    on any command that reads one, so LADO's git allows no transport at all."""
    for key, value in (
        ("core.repositoryformatversion", "1"),
        ("extensions.partialClone", "origin"),
        ("remote.origin.promisor", "true"),
        ("remote.origin.url", str(lab.base / "nowhere")),
        ("remote.origin.uploadpack", lab.hit),
        ("protocol.file.allow", "always"),
    ):
        _git(lab.repo, "config", key, value)
    (lab.common / "refs" / "heads" / "agent").write_text("1" * 40 + "\n")
    for args in (
        ("rev-list", "--left-right", "--count", "HEAD...agent"),
        ("rev-list", "--count", "HEAD..agent"),
        ("log", "-1", "--format=%H%x00%ct%x00%s", "agent"),
    ):
        assert trusted_git.run(str(lab.repo), *args).returncode != 0, args
    assert lab.ran() == ""


def test_a_filter_flipped_on_and_off_never_runs(lab):
    lab.attributes(lab.common, "* filter=x")
    config = lab.common / "config"
    clean = config.read_text()
    evil = clean + f'[filter "x"]\n\tclean = {lab.filter}\n'
    stop = threading.Event()

    def flip():
        spare = lab.base / "config.new"
        while not stop.is_set():
            for text in (clean, evil):
                spare.write_text(text)
                os.replace(spare, config)
                time.sleep(0.0005)

    flipper = threading.Thread(target=flip, daemon=True)
    flipper.start()
    try:
        for _ in range(100):
            lab.touch(lab.wt / "a.txt")
            trusted_git.status(str(lab.wt), "--porcelain")
    finally:
        stop.set()
        flipper.join()
    assert lab.ran() == ""


def test_allowed_keys_keep_their_effect_and_others_do_not(lab):
    (lab.wt / "A.TXT").write_text("x")  # a name only case tells from a.txt
    _git(lab.repo, "config", "core.ignorecase", "true")
    own = _git(lab.wt, "status", "--porcelain")
    assert trusted_git.status(str(lab.wt), "--porcelain").stdout == own
    _git(lab.repo, "config", "core.ignorecase", "false")
    assert trusted_git.status(str(lab.wt), "--porcelain").stdout == "?? A.TXT\n"


@global_config
def test_ordinary_settings_give_the_same_outputs(lab, git_config):
    git_config.write_text(
        git_config.read_text() + "[alias]\n\tst = status\n[core]\n\tautocrlf = input\n"
    )
    (lab.wt / "b.txt").write_text("line\r\n")
    lab.touch(lab.wt / "a.txt")
    for args in (
        ("status", "--porcelain"),
        ("status", "--porcelain", "--ignored"),
        ("rev-list", "--left-right", "--count", "main...agent"),
        ("log", "-1", "--format=%H%x00%s", "agent"),
    ):
        assert trusted_git.run(str(lab.wt), *args).stdout == _git(lab.wt, *args), args


@global_config
def test_a_global_filter_still_runs_on_a_new_worktree(lab, git_config):
    mark = lab.base / "global-mark"
    script = Lab._script(lab.base / "bin" / "global", f'echo run >> "{mark}"\ncat\n')
    git_config.write_text(
        git_config.read_text() + f'[filter "glob"]\n\tsmudge = {script}\n\tclean = {script}\n'
    )
    (lab.repo / ".gitattributes").write_text("*.txt filter=glob\n")
    _git(lab.repo, "add", ".gitattributes")
    _git(lab.repo, "commit", "-q", "-m", "attributes")
    mark.unlink(missing_ok=True)
    new = lab.base / "new"
    assert trusted_git.add_worktree(str(lab.repo), str(new), "main", "fresh").returncode == 0
    assert mark.exists()
    assert trusted_git.status(str(new), "--porcelain").stdout == ""


def test_a_new_worktree_is_the_same_as_git_s_own(lab):
    ours, theirs = lab.base / "ours", lab.base / "theirs"
    assert trusted_git.add_worktree(str(lab.repo), str(ours), "agent", "b1").returncode == 0
    _git(lab.repo, "worktree", "add", "-q", "-b", "b2", str(theirs), "agent")
    for folder in (ours, theirs):
        assert _git(folder, "status", "--porcelain") == ""
    assert sorted(p.name for p in ours.iterdir()) == sorted(p.name for p in theirs.iterdir())
    assert _git(ours, "rev-parse", "HEAD") == _git(theirs, "rev-parse", "HEAD")
    assert _git(ours, "symbolic-ref", "HEAD") == "refs/heads/b1\n"
    own = lab.common.resolve() / "worktrees" / "ours"
    assert (ours / ".git").read_text() == f"gitdir: {own}\n"  # never the replaced folder
    assert (own / "gitdir").read_text() == f"{ours.resolve()}/.git\n"
    assert _git(lab.repo, "worktree", "list", "--porcelain").count(f"worktree {ours}") == 1
    assert _git(ours, "reflog", "-1", "b1").strip()
    again = lab.base / "again"  # an existing branch, as a run's worktree made again
    _git(lab.repo, "branch", "b3", "agent")
    assert trusted_git.add_worktree(str(lab.repo), str(again), "b3").returncode == 0
    assert _git(again, "symbolic-ref", "HEAD") == "refs/heads/b3\n"
    assert (again / "d.txt").exists()


def _failing_reset(patch) -> None:
    real = subprocess.run

    def run(cmd, **kwargs):
        if cmd[0] == "git" and "reset" in cmd:
            return subprocess.CompletedProcess(cmd, 128, "", "fatal: no room\n")
        return real(cmd, **kwargs)

    patch.setattr(subprocess, "run", run)


@pytest.mark.skipif(
    _git_version() < (2, 36), reason="git's worktree add copies sparse checkout since 2.36"
)
def test_a_new_worktree_of_a_sparse_checkout_is_sparse_as_git_s_own(lab):
    """Sparse checkout keeps its keys in the worktree's own config.worktree
    (extensions.worktreeConfig), which `worktree add` copies to the new worktree: their
    allowed keys count, any other key of that file does not."""
    _git(lab.repo, "sparse-checkout", "set", "other")  # cone mode: top-level files stay
    gitdir = lab.repo / ".git"
    with open(gitdir / "config.worktree", "a") as file:
        file.write(f"\tfsmonitor = {lab.hit}\n")
    ours, theirs = lab.base / "ours", lab.base / "theirs"
    assert trusted_git.add_worktree(str(lab.repo), str(ours), "main", "b1").returncode == 0
    _git(lab.repo, "-c", "core.fsmonitor=", "worktree", "add", "-q", "-b", "b2", str(theirs))
    assert sorted(p.name for p in ours.iterdir()) == sorted(p.name for p in theirs.iterdir())
    assert (ours / "a.txt").exists() and not (ours / "dir").exists()
    assert trusted_git.status(str(ours), "--porcelain").stdout == ""
    assert lab.ran() == ""


def test_a_deleted_branch_takes_its_config_section_with_it(lab):
    """As git's own `branch -D`: a branch made again later of the same name (a worker's
    name used again) gets no upstream of the old one."""
    _git(lab.repo, "branch", "fresh")
    _git(lab.repo, "config", "branch.fresh.remote", "origin")
    _git(lab.repo, "config", "branch.fresh.merge", "refs/heads/feature/x")
    _git(lab.repo, "config", "branch.kept.merge", "refs/heads/main")
    assert trusted_git.run(str(lab.repo), "branch", "-D", "fresh").returncode == 0
    assert _git(lab.repo, "config", "--get-regexp", r"^branch\.").splitlines() == [
        "branch.kept.merge refs/heads/main"
    ]


@global_config
def test_a_new_branch_keeps_the_upstream_git_sets_for_it(lab, git_config):
    git_config.write_text(git_config.read_text() + "[branch]\n\tautoSetupMerge = always\n")
    new = lab.base / "new"
    assert trusted_git.add_worktree(str(lab.repo), str(new), "main", "fresh-one").returncode == 0
    assert _git(lab.repo, "config", "--get-regexp", r"^branch\.").splitlines() == [
        "branch.autosetupmerge always",
        "branch.fresh-one.remote .",
        "branch.fresh-one.merge refs/heads/main",
    ]


def test_the_repository_s_own_autosetupmerge_counts(lab):
    _git(lab.repo, "config", "branch.autoSetupMerge", "always")
    new = lab.base / "new"
    assert trusted_git.add_worktree(str(lab.repo), str(new), "main", "fresh").returncode == 0
    assert _git(lab.repo, "config", "--get", "branch.fresh.merge") == "refs/heads/main\n"


@global_config
def test_a_new_branch_s_keys_replace_a_section_left_behind(lab, git_config):
    git_config.write_text(git_config.read_text() + "[branch]\n\tautoSetupMerge = always\n")
    _git(lab.repo, "config", "branch.fresh.merge", "refs/heads/old")  # left by hand
    new = lab.base / "new"
    assert trusted_git.add_worktree(str(lab.repo), str(new), "main", "fresh").returncode == 0
    assert _git(lab.repo, "config", "--get-all", "branch.fresh.merge") == "refs/heads/main\n"


def test_a_failure_after_the_add_leaves_no_worktree_and_no_branch(lab, monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("no room")

    new = lab.base / "new"
    with monkeypatch.context() as patch:
        patch.setattr(trusted_git, "_branch_config", fail)
        done = trusted_git.add_worktree(str(lab.repo), str(new), "HEAD", "fresh")
    assert (done.returncode, done.stderr) == (128, "fatal: no room\n")
    assert not new.exists()
    assert _git(lab.repo, "branch", "--list", "fresh") == ""
    assert str(new) not in _git(lab.repo, "worktree", "list")


def test_a_failed_checkout_leaves_no_worktree_and_no_branch(lab, temp, monkeypatch):
    new = lab.base / "new"
    with monkeypatch.context() as patch:
        _failing_reset(patch)
        done = trusted_git.add_worktree(str(lab.repo), str(new), "HEAD", "fresh")
    assert (done.returncode, done.stderr) == (128, "fatal: no room\n")
    assert not new.exists()
    assert _git(lab.repo, "branch", "--list", "fresh") == ""
    assert str(new) not in _git(lab.repo, "worktree", "list")
    assert list(temp.iterdir()) == []


def test_a_failed_checkout_keeps_a_branch_it_did_not_make(lab, monkeypatch):
    new = lab.base / "new"
    _git(lab.repo, "branch", "kept")
    with monkeypatch.context() as patch:
        _failing_reset(patch)
        assert trusted_git.add_worktree(str(lab.repo), str(new), "kept").returncode
    assert _git(lab.repo, "branch", "--list", "kept").strip() == "kept"
    assert not new.exists()


def test_a_worktree_with_changes_is_still_refused(lab):
    lab.touch(lab.wt / "a.txt")
    done = trusted_git.run(str(lab.repo), "worktree", "remove", str(lab.wt))
    assert done.returncode != 0 and "modified or untracked" in done.stderr
    assert lab.wt.exists()


def _submodule(lab: Lab, folder: Path, name: str = "sub") -> Path:
    source = lab.base / f"{name}-source"
    subprocess.run(["git", "init", "-q", "-b", "main", str(source)], check=True)
    (source / "x.txt").write_text("sub file\n")
    _git(source, "add", "x.txt")
    _git(source, "commit", "-q", "-m", "sub")
    _git(folder, "submodule", "add", "-q", str(source), name)
    _git(folder, "commit", "-q", "-m", f"add {name}")
    return folder / name


def test_a_submodule_with_changes_counts_as_one(lab):
    sub = _submodule(lab, lab.wt)
    assert trusted_git.status(str(lab.wt), "--porcelain").stdout == ""
    (sub / "x.txt").write_text("changed\n")
    assert trusted_git.status(str(lab.wt), "--porcelain").stdout == " M sub\n"
    assert trusted_git.status(str(lab.wt), "--porcelain", "--ignored").stdout == " M sub\n"
    assert _git(lab.wt, "status", "--porcelain") == " M sub\n"
    (sub / "x.txt").write_text("sub file\n")
    (sub / "new.txt").write_text("untracked\n")
    assert trusted_git.status(str(lab.wt), "--porcelain").stdout == " M sub\n"
    picked = ("--porcelain", "--untracked-files=normal", "--", ".")
    assert trusted_git.status(str(lab.wt), *picked).stdout == " M sub\n"
    left_out = (*picked, ":(exclude,literal)sub")
    assert trusted_git.status(str(lab.wt), *left_out).stdout == ""


def test_a_submodule_s_new_commit_is_one_line(lab):
    sub = _submodule(lab, lab.wt)
    (sub / "x.txt").write_text("changed\n")
    _git(sub, "commit", "-q", "-am", "in sub")
    (sub / "y.txt").write_text("untracked\n")
    assert trusted_git.status(str(lab.wt), "--porcelain").stdout == " M sub\n"


def test_a_nested_submodule_with_changes_counts(lab):
    inner_source = lab.base / "inner-source"
    subprocess.run(["git", "init", "-q", "-b", "main", str(inner_source)], check=True)
    (inner_source / "y.txt").write_text("inner\n")
    _git(inner_source, "add", "y.txt")
    _git(inner_source, "commit", "-q", "-m", "inner")
    outer_source = lab.base / "outer-source"
    subprocess.run(["git", "init", "-q", "-b", "main", str(outer_source)], check=True)
    _git(outer_source, "submodule", "add", "-q", str(inner_source), "inner")
    _git(outer_source, "commit", "-q", "-m", "inner")
    _git(lab.wt, "submodule", "add", "-q", str(outer_source), "outer")
    _git(lab.wt, "submodule", "update", "--init", "--recursive", "-q")
    _git(lab.wt, "commit", "-q", "-m", "outer")
    assert trusted_git.status(str(lab.wt), "--porcelain").stdout == ""
    (lab.wt / "outer" / "inner" / "y.txt").write_text("changed\n")
    assert trusted_git.status(str(lab.wt), "--porcelain").stdout == " M outer\n"


def test_a_submodule_s_planted_programs_never_run(lab):
    sub = _submodule(lab, lab.wt)
    _git(sub, "config", "core.fsmonitor", lab.hit)
    _git(sub, "config", "filter.x.clean", lab.filter)
    lab.attributes(Path(_git(sub, "rev-parse", "--absolute-git-dir").strip()), "* filter=x")
    lab.touch(sub / "x.txt")
    lab.marker.unlink(missing_ok=True)
    assert trusted_git.status(str(lab.wt), "--porcelain").stdout == " M sub\n"
    assert lab.ran() == ""


# Modules that run git in folders no session's agent wrote: the git cache of kits and
# packs, a clone, a folder's setup before any session, the agent side's fingerprint.
OWN_GIT = {"trusted_git.py", "gitcache.py", "clone.py", "setup.py", "scratch.py", "fingerprint.py"}


def _git_processes(path: Path) -> list[int]:
    """The lines of `path` that start a process whose argument list begins with "git", but
    `git --version`."""
    found = []
    for node in ast.walk(ast.parse(path.read_text(), str(path))):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name not in ("run", "Popen", "check_output", "check_call", "call"):
            continue
        first = node.args[0]
        if not isinstance(first, ast.List) or not first.elts:
            continue
        head = first.elts[0]
        if not (isinstance(head, ast.Constant) and head.value == "git"):
            continue
        rest = [e.value for e in first.elts[1:] if isinstance(e, ast.Constant)]
        if rest == ["--version"]:
            continue
        found.append(node.lineno)
    return found


def test_lado_s_git_in_a_session_s_repository_goes_through_one_place():
    package = Path(trusted_git.__file__).parent
    found = [
        f"{path.relative_to(package)}:{line}"
        for path in sorted(package.rglob("*.py"))
        if path.name not in OWN_GIT
        for line in _git_processes(path)
    ]
    assert found == []


def test_the_one_place_test_sees_a_git_process(tmp_path):
    module = tmp_path / "m.py"
    module.write_text(
        "import subprocess\n"
        "subprocess.run(['git', '-C', x, 'status'])\n"
        "subprocess.run(['git', '--version'])\n"
        "subprocess.Popen(['ls'])\n"
    )
    assert _git_processes(module) == [2]
