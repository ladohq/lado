"""Handles of a place are made and resolved only where allowed (lado.places, openspec
place-handles): an AST walk over src/lado/.

- `Handle(...)` is called only in places.py, which makes handles from the records;
- `.local_path()` is called only in the seams' local implementations;
- `places.local(...)` is called only by the modules of LOCAL_ALLOWED, each with its reason;
- a seam verb is never given a stored path (a `.repo`, `.cwd` or `.worktree` attribute) or a
  `str(...)`/`Path(...)` call.

What it cannot catch: a path rebuilt from a handle's text and opened outside a seam
(`Path(agent.cwd)` for something other than a seam verb); an argument passed under another
name (a local variable holding a string: the seams' run-time refusal fails it when a test
reaches it); a call through another spelling (`getattr`, a stored bound method); and a wrong
join (`/ "worktree"` for `/ "worktrees"`: the behaviour tests catch that)."""

import ast
from pathlib import Path

import lado

SRC = Path(lado.__file__).parent

MAKES = {"places.py"}
RESOLVES = {"execution.py", "git_workspace.py", "providers/base.py"}  # the local implementations

# A module that makes a handle of this machine with places.local, and why its folder is of
# no session (or of this machine by definition).
LOCAL_ALLOWED: dict[str, str] = {
    "git_workspace.py": "local(): a folder of no session; handle(): a path the local git printed",
    "projects.py": "the unpushed scan: a project's worktrees, folders of this machine",
}

SEAM_VERBS = {
    "start_host",
    "launch",
    "add_worktree",
    "remove_worktree",
    "gone",
    "tip",
    "work_state",
    "has_changes",
    "detached_commits",
    "remove_work",
    "materialize",
    "render",
}
STORED = {"repo", "cwd", "worktree"}  # the rows' path fields
PLAIN = {"str", "Path"}


def _modules() -> list[tuple[str, ast.AST]]:
    return [
        (path.relative_to(SRC).as_posix(), ast.parse(path.read_text(), str(path)))
        for path in sorted(SRC.rglob("*.py"))
    ]


def _name(node: ast.AST) -> str:
    """The called name: `f` of `f(...)` and of `x.f(...)`."""
    return node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")


def _calls(tree: ast.AST):
    return (node for node in ast.walk(tree) if isinstance(node, ast.Call))


def wrong_handles(modules: list[tuple[str, ast.AST]]) -> list[str]:
    """`<module>:<line> <what>` for each call that breaks a rule."""
    wrong = []
    for relative, tree in modules:
        for call in _calls(tree):
            func, where = call.func, f"{relative}:{call.lineno}"
            name = _name(func)
            if name == "Handle" and relative not in MAKES:
                wrong.append(f"{where} makes a Handle outside places.py")
            if name == "local_path" and relative not in RESOLVES | MAKES:
                wrong.append(f"{where} resolves a handle outside a seam's local implementation")
            on_places = isinstance(func, ast.Attribute) and _name(func.value) == "places"
            if on_places and name == "local" and relative not in LOCAL_ALLOWED:
                wrong.append(f"{where} calls places.local outside its allow-list")
            if name in SEAM_VERBS and isinstance(func, ast.Attribute):
                for arg in [*call.args, *(k.value for k in call.keywords)]:
                    if isinstance(arg, ast.Attribute) and arg.attr in STORED:
                        wrong.append(f"{where} passes a stored .{arg.attr} to {name}")
                    elif isinstance(arg, ast.Call) and _name(arg.func) in PLAIN:
                        wrong.append(f"{where} passes a {_name(arg.func)}(...) to {name}")
    return wrong


def test_handles_are_made_and_resolved_only_where_allowed():
    wrong = wrong_handles(_modules())
    assert not wrong, "pass a handle of lado.places to the seams:\n" + "\n".join(wrong)


def test_each_rule_catches_its_case():
    source = """
places.Handle(LOCAL, p)
h.local_path()
places.local("/r")
workspace.work_state(worker.cwd, worker.branch)
backend.launch(s, a, str(worktree), cmd)
provider.materialize(bundle, Path(f), cwd=agent.cwd, env=env)
"""
    found = wrong_handles([("runtime.py", ast.parse(source))])
    assert [line.split(" ", 1)[1] for line in found] == [
        "makes a Handle outside places.py",
        "resolves a handle outside a seam's local implementation",
        "calls places.local outside its allow-list",
        "passes a stored .cwd to work_state",
        "passes a str(...) to launch",
        "passes a Path(...) to materialize",
        "passes a stored .cwd to materialize",
    ]
    assert wrong_handles([("places.py", ast.parse("Handle(LOCAL, p).local_path()"))]) == []
