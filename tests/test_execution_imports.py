"""Every action on an agent's process goes through lado.execution (openspec
execution-backend): no module of the core but execution.py, tmux.py and gui_session.py
imports lado.tmux, except the names a module's entry below allows, with its reason."""

import ast
from pathlib import Path

import lado

SRC = Path(lado.__file__).parent

# Allowed whole: the interface's implementation, tmux itself, and the graphical session's
# start, which runs tmux on a socket it is given.
WHOLE = {"execution.py", "tmux.py", "gui_session.py"}

# A module's path under src/lado: the tmux names it may use, and why they are no agent verb.
ALLOWED: dict[str, tuple[set[str], str]] = {
    "doctor.py": (
        {"parse_version", "POPUP_VERSION", "POPUP_BORDER_VERSION"},
        "the doctor checks the installed tmux program itself, no agent verb",
    ),
}


def tmux_names_used(source: str) -> set[str] | None:
    """The names of lado.tmux a module's source uses (`tmux.<name>`, under any alias, or
    imported from it); None when it does not import lado.tmux."""
    aliases: set[str] = set()
    names: set[str] = set()
    found = False
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "lado.tmux":
                    found = True
                    aliases.add(alias.asname or "lado.tmux")
        elif isinstance(node, ast.ImportFrom):
            if node.module == "lado.tmux":
                found = True
                names.update(alias.name for alias in node.names)
            elif node.module == "lado":
                for alias in node.names:
                    if alias.name == "tmux":
                        found = True
                        aliases.add(alias.asname or "tmux")
    if not found:
        return None
    qualifiers = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and ast.unparse(node.value) in aliases:
            names.add(node.attr)
            qualifiers.add(id(node.value))
    for node in ast.walk(tree):
        loaded = isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load)
        if loaded and node.id in aliases and id(node) not in qualifiers:
            names.add("<the module itself>")  # passed on, where any name may be used
    return names


def test_only_the_execution_module_reaches_tmux():
    wrong = []
    for path in sorted(SRC.rglob("*.py")):
        relative = path.relative_to(SRC).as_posix()
        if relative in WHOLE:
            continue
        names = tmux_names_used(path.read_text())
        if names is None:
            continue
        allowed = ALLOWED.get(relative, (set(), ""))[0]
        if extra := names - allowed:
            wrong.append(f"{relative}: {sorted(extra)}")
    assert not wrong, "use lado.execution instead of lado.tmux:\n" + "\n".join(wrong)


def test_every_allowed_module_still_uses_tmux():
    """An entry whose module no longer imports lado.tmux is a stale allowance."""
    for relative in ALLOWED:
        assert tmux_names_used((SRC / relative).read_text()), relative


def test_each_form_of_the_import_is_caught():
    assert tmux_names_used("import os\nos.path") is None
    assert tmux_names_used("from lado import tmux\ntmux.send_text()") == {"send_text"}
    assert tmux_names_used("from lado import (\n  state,\n  tmux,\n)\ntmux.socket()") == {"socket"}
    assert tmux_names_used("def f():\n    from lado import tmux as t\n    t.run()") == {"run"}
    assert tmux_names_used("import lado.tmux\nlado.tmux.has_session()") == {"has_session"}
    assert tmux_names_used("from lado.tmux import TmuxError, socket") == {"TmuxError", "socket"}
    assert tmux_names_used("from lado import tmux\nf(tmux)") == {"<the module itself>"}
    assert tmux_names_used("from lado import tmux\nclass A:\n    tmux: str") == set()
