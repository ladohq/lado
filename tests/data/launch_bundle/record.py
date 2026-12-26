"""The record of Claude Code's and the fake agent's launches, taken before their launch was split
into a render and a materialize (LAD-441): each case's files under the agent's folder (bytes and
mode), links, argv and variables, with the test home and the interpreter as `<HOME>` and
`<PYTHON>`. tests/test_launch_bundle.py launches the same cases and compares them with it.

Run from the repository's root: `uv run python tests/data/launch_bundle/record.py` writes
`<case>.json` beside this file (the tests' folder as `<TESTS>`). `cases`, `setup` and
`snapshot` are imported by the test; the commands of a spec come from the `run_module` and
`wrap` it is given, so that the test can name the interpreter as a rendering provider's spec
does.
"""

import json
import os
import stat
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

HERE = Path(__file__).resolve().parent
TESTS = HERE.parent.parent
for path in (TESTS, TESTS / "integration"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from lado import providers, state  # noqa: E402
from lado.providers import base  # noqa: E402

PROVIDERS = {"claude": "claude", "fake": "fake"}
REPO = "<HOME>/My Repo"


def _server() -> base.ServerEntry:
    return base.ServerEntry(
        "local",
        "Local",
        "http://127.0.0.1:1234/v1",
        "http://127.0.0.1:1234",
        "LADO_MODEL_KEY_LOCAL",
        "the-key",
        (("m1", "Model one"),),
        {"m1": base.Limit(65536, 4096)},
    )


def cases(run_module: Callable[..., list[str]], wrap: Callable[..., list[str]]) -> dict:
    """Each case: its provider, the session's permission mode, whether the agent is read-only,
    and the spec's arguments, its paths under `<HOME>`."""
    lado = base.McpServer(
        run_module("lado.mcp_stdio"),
        {"LADO_HOME": "<HOME>/lado-home", "LADO_SESSION": "s", "LADO_INSTANCE": "i1"},
    )
    kit = base.McpServer(
        wrap("notes", ["node", "<HOME>/kit/server.js"], {"TOKEN": "${NOTES_TOKEN}"}),
        {"MODE": "fast"},
        ["NOTES_TOKEN"],
    )
    skills = {"alpha": "<HOME>/kit/skills/alpha", "beta": "<HOME>/kit/skills/beta"}
    read = ["<HOME>/read/one", "<HOME>/read/two words"]
    found = {}
    for provider in PROVIDERS:
        found[f"{provider}-plain"] = (provider, None, False, {"mcp": {"lado": lado}})
        found[f"{provider}-skills"] = (
            provider,
            "default",
            False,
            {"skills": skills, "read": read, "mcp": {"lado": lado, "notes": kit}},
        )
        found[f"{provider}-read-only"] = (
            provider,
            None,
            True,
            {"mcp": {"lado": lado}, "read_only": True},
        )
        found[f"{provider}-model"] = (
            provider,
            None,
            False,
            {"mcp": {"lado": lado}, "model": "m1", "temp_dir": "<HOME>/tmp/lado-1/s/w1"},
        )
    found["claude-bypass"] = ("claude", "bypassPermissions", False, {"mcp": {"lado": lado}})
    found["claude-server"] = (
        "claude",
        None,
        False,
        {"mcp": {"lado": lado}, "model": "m1", "servers": (_server(),)},
    )
    return found


def _paths(value, home: Path):
    """`value` with `<HOME>` put back as `home`, in strings, lists, tuples and dicts."""
    if isinstance(value, str):
        return value.replace("<HOME>", str(home))
    if isinstance(value, list):
        return [_paths(v, home) for v in value]
    if isinstance(value, tuple):
        return tuple(_paths(v, home) for v in value)
    if isinstance(value, dict):
        return {k: _paths(v, home) for k, v in value.items()}
    if isinstance(value, base.McpServer):
        return base.McpServer(_paths(value.command, home), _paths(value.env, home), value.env_vars)
    return value


def setup(case: tuple, home: Path) -> tuple[state.Agent, state.Session, base.AgentSpec]:
    """The agent, its session (stored, for a read-only agent's hooks) and its spec on `home`."""
    provider, mode, read_only, spec = case
    repo = str(home / "My Repo")
    sess = state.Session("s", repo, mode, provider)
    if state.get_session("s") is None:
        state.add_session(sess)
    agent = state.Agent(
        "s", "w1", "worker", repo, None, None, state.STARTING, provider, "i1", read_only=read_only
    )
    spec = _paths(spec, home)
    if "skills" in spec:
        spec["skills"] = {k: Path(v) for k, v in spec["skills"].items()}
    if "read" in spec:
        spec["read"] = [Path(p) for p in spec["read"]]
    if "temp_dir" in spec:
        spec["temp_dir"] = Path(spec["temp_dir"])
    return agent, sess, base.AgentSpec("the role\nof the agent", **spec)


def _norm(value, home: Path):
    if isinstance(value, str):
        value = value.replace(str(home), "<HOME>").replace(sys.executable, "<PYTHON>")
        return value.replace(str(TESTS), "<TESTS>")
    if isinstance(value, (list, tuple)):
        return [_norm(v, home) for v in value]
    if isinstance(value, dict):
        return {k: _norm(v, home) for k, v in value.items()}
    return value


def snapshot(folder: Path, launch: base.Launch, home: Path) -> dict:
    """What a launch left in the agent's `folder` and how it starts, normalised."""
    files, links = {}, {}
    for root, dirs, names in os.walk(folder):
        for name in sorted(dirs + names):
            path = Path(root) / name
            rel = str(path.relative_to(folder))
            if path.is_symlink():
                links[rel] = _norm(os.readlink(path), home)
            elif path.is_file():
                mode = stat.S_IMODE(path.stat().st_mode)
                files[rel] = {"mode": oct(mode), "text": _norm(path.read_text(), home)}
    model = launch.model
    return {
        "files": dict(sorted(files.items())),
        "links": dict(sorted(links.items())),
        "argv": _norm(launch.argv, home),
        "env": _norm(launch.env, home),
        "warnings": _norm(launch.warnings, home),
        "model": [model.name, model.source, model.detail] if model else None,
        "cli_env": list(launch.cli_env),
    }


def _home(root: Path) -> Path:
    for name in ("lado-home", "user", "claude-config", "My Repo"):
        (root / name).mkdir()
    os.environ.update(
        LADO_HOME=str(root / "lado-home"),
        HOME=str(root / "user"),
        CLAUDE_CONFIG_DIR=str(root / "claude-config"),
        LADO_TMUX_SOCKET="lado-record",
    )
    return root


def main() -> None:
    import fake_provider

    from lado import interpreter, mcp_exec

    fake_provider.register(providers._PROVIDERS)
    os.umask(0o022)
    for name, case in cases(interpreter.run_module, mcp_exec.wrap).items():
        with tempfile.TemporaryDirectory() as tmp:
            home = _home(Path(tmp).resolve())
            agent, sess, spec = setup(case, home)
            launch = providers.get(case[0]).launch_command(agent, sess, spec)
            record = snapshot(base.config_path(agent), launch, home)
        (HERE / f"{name}.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
        print(name)


if __name__ == "__main__":
    main()
