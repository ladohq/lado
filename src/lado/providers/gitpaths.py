"""Where a folder sits in its git repository, as the providers' CLIs look it up (each CLI's
own walk over these stays in its provider)."""

import contextvars
import subprocess
from collections.abc import Mapping
from pathlib import Path

from lado import trusted_git

# The environment of LADO's git in the current context, bound by a call in `lado server`
# (lado.runtime.git_environment) for LADO's git and the providers' look-ups here alike;
# unset, the process's. A thread starts unbound.
GIT_ENV: contextvars.ContextVar[Mapping[str, str] | None] = contextvars.ContextVar(
    "lado_git_env", default=None
)


def rev_parse(cwd: Path, *args: str) -> str | None:
    """`git rev-parse --path-format=absolute <args>` in `cwd`, on the bound environment
    (GIT_ENV), as LADO's own git runs (lado.trusted_git); None outside git, also when git
    cannot run (as for any failure of git)."""
    try:
        done = subprocess.run(
            trusted_git.argv(str(cwd), "rev-parse", "--path-format=absolute", *args),
            capture_output=True,
            text=True,
            check=False,
            env=GIT_ENV.get(),
        )
    except OSError:
        return None
    return done.stdout.strip() if done.returncode == 0 else None


def git_root(cwd: Path) -> Path:
    """The real path of `cwd`'s git work tree, or of the root folder outside git."""
    top = rev_parse(cwd, "--show-toplevel")
    return Path(top).resolve() if top else Path(cwd.resolve().anchor)


def main_root(cwd: Path) -> Path:
    """The real path of the main work tree of `cwd`'s repository (the main repo of a linked
    worktree); `cwd` itself outside git."""
    common = rev_parse(cwd, "--git-common-dir")
    return Path(common).resolve().parent if common else cwd.resolve()
