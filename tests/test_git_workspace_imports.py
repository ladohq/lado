"""The core's git goes through lado.git_workspace (openspec git-workspace): no module of the
package but git_workspace.py imports lado.trusted_git, and no module but git_workspace.py and
trusted_git.py starts a git process (`git --version` aside), except those of ALLOWED, each
with its reason."""

import ast
from pathlib import Path

from test_trusted_git import _git_processes

import lado

SRC = Path(lado.__file__).parent

ONE_PLACE = {"git_workspace.py", "trusted_git.py"}  # the interface and the rule behind it

# A module's path under src/lado that starts git itself, and why that git is not the core's
# in a folder a session's agent writes.
ALLOWED: dict[str, str] = {
    "gitcache.py": "the kits' and packs' git cache, folders no session's agent writes",
    "clone.py": "a clone, before any session or agent exists in its folder",
    "setup.py": "a folder made a repository, before any session exists there",
    "scratch.py": "a new folder made a repository, before any session exists there",
    "fingerprint.py": "the read-only agent's fingerprint, run on the agent's side",
}


def imports_trusted_git(source: str) -> bool:
    """Whether a module's source imports lado.trusted_git, in any form."""
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            if any(alias.name == "lado.trusted_git" for alias in node.names):
                return True
        elif isinstance(node, ast.ImportFrom):
            if node.module in ("lado.trusted_git", "trusted_git") and node.level in (0, 1):
                return True
            package = node.module == "lado" or (node.level == 1 and not node.module)
            if package and any(alias.name == "trusted_git" for alias in node.names):
                return True
    return False


def git_processes(path: Path) -> list[int]:
    """The lines of `path` that start git (test_trusted_git's detector), also with an
    argument list joined by `+` (`["git", ...] + more`)."""
    found = set(_git_processes(path))
    for node in ast.walk(ast.parse(path.read_text(), str(path))):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        first = node.args[0]
        if name not in ("run", "Popen", "check_output", "check_call", "call"):
            continue
        while isinstance(first, ast.BinOp):
            first = first.left
        if isinstance(first, ast.List) and first.elts and node.args[0] is not first:
            head = first.elts[0]
            if isinstance(head, ast.Constant) and head.value == "git":
                found.add(node.lineno)
    return sorted(found)


def _modules() -> list[tuple[str, Path]]:
    return [(path.relative_to(SRC).as_posix(), path) for path in sorted(SRC.rglob("*.py"))]


def test_only_the_git_workspace_imports_trusted_git():
    wrong = [
        relative
        for relative, path in _modules()
        if relative != "git_workspace.py" and imports_trusted_git(path.read_text())
    ]
    assert not wrong, "ask lado.git_workspace instead of lado.trusted_git: " + ", ".join(wrong)


def test_only_the_git_workspace_starts_git():
    wrong = [
        f"{relative}:{line}"
        for relative, path in _modules()
        if relative not in ONE_PLACE | set(ALLOWED)
        for line in git_processes(path)
    ]
    assert not wrong, "ask lado.git_workspace instead of starting git: " + ", ".join(wrong)


def test_every_allowed_module_still_starts_git():
    """An entry whose module no longer starts git is a stale allowance."""
    stale = [relative for relative in ALLOWED if not git_processes(SRC / relative)]
    assert not stale, f"remove from ALLOWED: {stale}"


def test_each_form_of_the_import_is_caught():
    assert not imports_trusted_git("import os\nfrom lado import state")
    assert imports_trusted_git("from lado import trusted_git")
    assert imports_trusted_git("from lado import (\n  state,\n  trusted_git,\n)")
    assert imports_trusted_git("def f():\n    from lado import trusted_git as t")
    assert imports_trusted_git("import lado.trusted_git")
    assert imports_trusted_git("from lado.trusted_git import argv")
    assert imports_trusted_git("from . import trusted_git")
    assert imports_trusted_git("from .trusted_git import run")


def test_a_git_process_with_a_joined_argument_list_is_seen(tmp_path):
    module = tmp_path / "m.py"
    module.write_text(
        "import subprocess\n"
        "subprocess.Popen(['git', 'ls-files'] + more)\n"
        "subprocess.run(['ls'] + more)\n"
        "subprocess.run(['git', '-C', x, 'status'])\n"
    )
    assert git_processes(module) == [2, 4]
