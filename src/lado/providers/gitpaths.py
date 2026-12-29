"""Where a folder sits in its git repository, as the providers' CLIs look it up (each CLI's
own walk over these stays in its provider), asked of lado.git_workspace."""

from pathlib import Path

from lado import git_workspace
from lado.providers import base

FOLDERS = ("--show-toplevel", "--git-dir", "--git-common-dir")  # base.GitFolders' order


def rev_parse(cwd: Path, *args: str) -> git_workspace.ReportedPath | None:
    """`git rev-parse --path-format=absolute <args>` in `cwd`, on the bound environment
    (git_workspace.GIT_ENV), as LADO's own git runs; None outside git, also when git
    cannot run (as for any failure of git)."""
    return git_workspace.local(str(cwd)).rev_parse_path(*args)


def folders(cwd: Path) -> base.GitFolders:
    """`cwd`'s git folders by one rev-parse; where it fails (no work tree in a git folder,
    outside git), each asked alone, so each is what rev_parse gives it."""
    found = rev_parse(cwd, *FOLDERS)
    lines = found.split("\n") if found else []
    if len(lines) == len(FOLDERS):
        return base.GitFolders(*map(git_workspace.ReportedPath, lines))
    return base.GitFolders(*(rev_parse(cwd, one) for one in FOLDERS))


def main_root_of(git: base.GitFolders | None, cwd: Path) -> Path:
    """main_root from `cwd`'s git folders, read before (None: outside git)."""
    common = git.common_dir if git else None
    return Path(common).resolve().parent if common else cwd.resolve()


def git_root(cwd: Path) -> Path:
    """The real path of `cwd`'s git work tree, or of the root folder outside git."""
    top = rev_parse(cwd, "--show-toplevel")
    return Path(top).resolve() if top else Path(cwd.resolve().anchor)


def main_root(cwd: Path) -> Path:
    """The real path of the main work tree of `cwd`'s repository (the main repo of a linked
    worktree); `cwd` itself outside git."""
    common = rev_parse(cwd, "--git-common-dir")
    return Path(common).resolve().parent if common else cwd.resolve()
