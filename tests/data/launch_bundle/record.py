"""The record of Claude Code's and the fake agent's launches, taken before their launch was split
into a render and a materialize (LAD-441), of Codex's and the fake Codex's, taken before
theirs was (LAD-446), and of OpenCode's and Kilo's, taken before theirs was (LAD-447): each
case's files under the agent's folder (bytes and mode), its folders, links, argv and
variables, with the test home, the interpreter and the folder of the OpenCode family's plugins
as `<HOME>`, `<PYTHON>` and `<PLUGINS>`; an OpenCode or Kilo case's agent state folder too
(`state`, None when not made), LADO's own entries in it left out.
tests/test_launch_bundle.py launches the same cases and compares them with it.

Run from the repository's root: `uv run python tests/data/launch_bundle/record.py` writes
`<case>.json` beside this file (the tests' folder as `<TESTS>`). `cases`, `setup`, `pinned`
and `snapshot` are imported by the test; the commands of a spec come from the `run_module` and
`wrap` it is given, so that the test can name the interpreter as a rendering provider's spec
does.

A Codex case pins what its launch asks of the machine: the platform (Linux, where Codex's
sandbox is probed), LADO_CONTAINER and the agent's environment, whose PATH finds a fake `codex`
(FAKE_CODEX) that prints a bundled list of models and answers the sandbox's probe; the
variables FAKE_CODEX_MODELS and FAKE_CODEX_SANDBOX make either fail. LADO's own file of the
launch, the token's key record, is not part of a snapshot.
"""

import contextlib
import dataclasses
import functools
import json
import os
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterator
from pathlib import Path

HERE = Path(__file__).resolve().parent
TESTS = HERE.parent.parent
for path in (TESTS, TESTS / "integration"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from lado import agent_token, providers, state  # noqa: E402
from lado.providers import base, codex, gitpaths, opencode_family  # noqa: E402

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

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
    found.update(_codex_cases(lado, kit, skills, read))
    for provider in FAMILY:
        found.update(_family_cases(provider, lado, kit, skills, read))
    return found


# The OpenCode family's providers, whose snapshot holds the agent's state folder too.
FAMILY = ("kilo", "opencode")
NOTICE = "LADO: 2 messages for you (from supervisor): your task; a note"


def _memory(provider: str) -> str:
    """A user's model memory of `provider` that names a model of LADO's server lado-local."""
    return json.dumps(
        {
            "recent": [
                {"providerID": "lado-local", "modelID": "m1"},
                {"providerID": "openrouter", "modelID": "x/y"},
            ],
            "favorite": [{"providerID": "lado-old", "modelID": "z"}],
            "variant": {"lado-local/m1": "high", f"{provider}/own": "low"},
        }
    )


def _family_cases(provider, lado, kit, skills, read) -> dict:
    """OpenCode's and Kilo's cases; the fifth part of each: the files made under `<HOME>` (the
    user's state root and config folder, the agent's state folder) and the `notice` its launch
    gets."""
    environ = {"HOME": "<HOME>/user"}
    plain = {"mcp": {"lado": lado}, "environ": environ}
    users = f"user/.local/state/{provider}"
    own = f"lado-home/agent-state/s/w1/{provider}"
    user_state = {f"{users}/model.json": _memory(provider), f"{users}/kv.json": '{"theme":"x"}'}
    server = {**plain, "model": "lado-local/m1", "servers": (_server(),)}
    p = provider
    found = {
        f"{p}-plain": (p, None, False, plain, {}),
        f"{p}-skills": (
            p,
            "default",
            False,
            {**plain, "skills": skills, "read": read, "mcp": {"lado": lado, "notes": kit}},
            {},
        ),
        f"{p}-read-only": (p, None, True, {**plain, "read_only": True}, {}),
        f"{p}-plan": (p, "plan", False, plain, {}),
        f"{p}-bypass": (p, "bypassPermissions", False, plain, {}),
        f"{p}-model": (p, None, False, {**plain, "model": "openrouter/x/y", "temp_dir": TEMP}, {}),
        f"{p}-server": (p, "default", False, server, {}),
        f"{p}-user-state": (p, None, False, plain, {"files": user_state}),
        f"{p}-xdg-state": (
            p,
            None,
            False,
            {**plain, "environ": {**environ, "XDG_STATE_HOME": "<HOME>/xdg"}},
            {"files": {f"xdg/{p}/model.json": _memory(p), f"xdg/{p}/kv.json": "{}"}},
        ),
        f"{p}-state-unreadable": (
            p,
            None,
            False,
            plain,
            {"files": {**user_state, f"{users}/model.json": "{not json"}},
        ),
        f"{p}-state-there": (
            p,
            None,
            False,
            plain,
            {
                "files": {
                    **user_state,
                    f"{own}/model.json": '{"recent": []}',
                    f"{own}/kv.json": '{"theme":"mine"}',
                }
            },
        ),
        f"{p}-notice": (p, None, False, plain, {"notice": NOTICE}),
    }
    if p == "opencode":
        # npm's switches are left out once the plugin's package is in the user's config folder.
        package = "user/.config/opencode/node_modules/@opencode-ai/plugin/package.json"
        found["opencode-server-package"] = (p, "default", False, server, {"files": {package: "{}"}})
    return found


TEMP = "<HOME>/tmp/lado-1/s/w1"


def notice(case: tuple) -> str | None:
    """The notice a case's launch gets (its first messages' lines on the argv)."""
    return (case[4] if len(case) > 4 else {}).get("notice")


# The fake `codex` of a Codex case, on the PATH of its agent's environment (Codex runs it for its
# list of models and its sandbox's probe; record.py's cases are of Codex CLI 0.162.0's words).
FAKE_CODEX = """#!/bin/sh
if [ "$1 $2 $3" = "debug models --bundled" ]; then
  if [ -n "$FAKE_CODEX_MODELS" ]; then echo "no bundled models here" >&2; exit 1; fi
  echo '{"models": [{"slug": "gpt-old", "display_name": "Old", "shell_type": "local"},'
  echo ' {"slug": "gpt-new", "display_name": "New", "shell_type": "shell_command",'
  echo '  "truncation_policy": {"mode": "tokens", "limit": 10000}},'
  echo ' {"slug": "gpt-tools", "tool_mode": "code"}]}'
  exit 0
fi
if [ "$1" = "sandbox" ]; then
  if [ -n "$FAKE_CODEX_SANDBOX" ]; then
    echo "WARNING: proceeding, even though we could not update PATH" >&2
    echo "bwrap: No permissions to create a new namespace" >&2
    exit 1
  fi
  exit 0
fi
exit 2
"""
# A repository's own hooks and model (.codex/ in it), and the user's Codex config: what of them
# Codex's launch carries, trusts or leaves out.
REPO_HOOKS = json.dumps(
    {
        "hooks": {
            "Stop": [{"hooks": [{"type": "command", "command": "echo stopped"}]}],
            "PreToolUse": [
                {"matcher": "shell", "hooks": [{"type": "command", "command": "echo tool"}]}
            ],
        }
    }
)
REPO_CONFIG = 'model = "repo-model"\n'
USER_CONFIG = """model = "gpt-top"
model_reasoning_effort = "high"
profile = "work"
approval_policy = "never"

[profiles.work]
model = "gpt-work"
since = 1979-05-27

[projects."<HOME>/My Repo"]
trust_level = "trusted"

[hooks.state."<HOME>/My Repo/.codex/hooks.json:stop:0:0"]
enabled = false
"""


def _codex_cases(lado, kit, skills, read) -> dict:
    """Codex's and the fake Codex's cases; the fifth part of each: the files made under
    `<HOME>` (`bin/codex` executable), whether the agent runs in a linked worktree of a
    repository made at `<HOME>/My Repo` (`worktree`), and LADO_CONTAINER (`container`)."""
    environ = {"HOME": "<HOME>/user", "PATH": "<HOME>/bin:/usr/bin:/bin"}
    fake = {"files": {"bin/codex": FAKE_CODEX}}
    plain = {"mcp": {"lado": lado}, "environ": environ}

    def failing(variable: str) -> dict:
        return {**plain, "environ": {**environ, variable: "1"}}

    server = {**plain, "model": "m1", "servers": (_server(),)}
    found = {
        "codex-plain": ("codex", None, False, plain, fake),
        "codex-skills": (
            "codex",
            "default",
            False,
            {**plain, "skills": skills, "read": read, "mcp": {"lado": lado, "notes": kit}},
            fake,
        ),
        "codex-read-only": ("codex", None, True, {**plain, "read_only": True}, fake),
        "codex-model": ("codex", None, False, {**plain, "model": "gpt-chosen"}, fake),
        "codex-bypass": ("codex", "bypassPermissions", False, plain, fake),
        "codex-server": ("codex", "default", False, server, fake),
        "codex-catalogue-fails": (
            "codex",
            None,
            False,
            {**failing("FAKE_CODEX_MODELS"), "model": "m1", "servers": (_server(),)},
            fake,
        ),
        "codex-worktree": (
            "codex",
            "default",
            False,
            plain,
            {**fake, "worktree": True},
        ),
        "codex-user-config": (
            "codex",
            None,
            False,
            plain,
            {
                "files": {
                    **fake["files"],
                    "user/.codex/config.toml": USER_CONFIG,
                    "My Repo/.codex/hooks.json": REPO_HOOKS,
                },
            },
        ),
        "codex-sandbox-in-container": (
            "codex",
            "default",
            False,
            failing("FAKE_CODEX_SANDBOX"),
            {**fake, "container": True},
        ),
        "codex-sandbox-on-a-host": (
            "codex",
            "default",
            False,
            failing("FAKE_CODEX_SANDBOX"),
            fake,
        ),
        "fake-codex-plain": ("fake-codex", None, False, plain, fake),
        "fake-codex-server": ("fake-codex", None, False, server, fake),
    }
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


def _worktree(repo: Path) -> Path:
    """`repo` made a repository with .codex/ committed, and its linked worktree of agent w1."""
    git = ["git", "-C", str(repo), "-c", "user.name=LADO", "-c", "user.email=lado@lado.invalid"]
    (repo / ".codex").mkdir()
    (repo / ".codex" / "hooks.json").write_text(REPO_HOOKS)
    (repo / ".codex" / "config.toml").write_text(REPO_CONFIG)
    for args in (["init", "-q", "-b", "main"], ["add", "."], ["commit", "-q", "-m", "init"]):
        subprocess.run([*git, *args], check=True)
    worktree = repo / ".lado" / "worktrees" / "s" / "w1"
    subprocess.run([*git, "worktree", "add", "-q", "-b", "lado/s/w1", str(worktree)], check=True)
    return worktree


def setup(case: tuple, home: Path) -> tuple[state.Agent, state.Session, base.AgentSpec]:
    """The agent, its session (stored, for a read-only agent's hooks) and its spec on `home`,
    with the case's files and repository made."""
    provider, mode, read_only, spec = case[:4]
    extra = case[4] if len(case) > 4 else {}
    for relative, text in extra.get("files", {}).items():
        path = home / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text.replace("<HOME>", str(home)))
        if relative.startswith("bin/"):
            path.chmod(0o755)
    repo = str(home / "My Repo")
    cwd = str(_worktree(home / "My Repo")) if extra.get("worktree") else repo
    sess = state.Session("s", repo, mode, provider)
    if state.get_session("s") is None:
        state.add_session(sess)
    agent = state.Agent(
        "s", "w1", "worker", cwd, None, None, state.STARTING, provider, "i1", read_only=read_only
    )
    spec = _paths(spec, home)
    if "skills" in spec:
        spec["skills"] = {k: Path(v) for k, v in spec["skills"].items()}
    if "read" in spec:
        spec["read"] = [Path(p) for p in spec["read"]]
    if "temp_dir" in spec:
        spec["temp_dir"] = Path(spec["temp_dir"])
    return agent, sess, base.AgentSpec("the role\nof the agent", **spec)


# The folder of the OpenCode family's plugins, LADO's package's, as their URIs name it.
PLUGINS = Path(opencode_family.PLUGIN).parent.as_uri().removeprefix("file://")


def _norm(value, home: Path):
    if isinstance(value, str):
        value = value.replace(str(home), "<HOME>").replace(sys.executable, "<PYTHON>")
        return value.replace(str(TESTS), "<TESTS>").replace(PLUGINS, "<PLUGINS>")
    if isinstance(value, (list, tuple)):
        return [_norm(v, home) for v in value]
    if isinstance(value, dict):
        return {k: _norm(v, home) for k, v in value.items()}
    return value


# LADO's own files of a launch in the agent's folder (lado.agent_token), not the provider's.
OWN_FILES = (agent_token.KEY_RECORD, agent_token.MISSING_MARKER)
LADO_HOOK_HASH = "<LADO-HOOK-HASH>"


def _hook_hashes(folder: Path, text: str) -> str:
    """Codex's config.toml `text` with each of LADO's hooks' trusted_hash that is the hash of its
    written command (codex.hook_hash) as LADO_HOOK_HASH: the command holds the interpreter's
    path, which differs from machine to machine. A wrong hash stays, and differs from the
    record."""
    config = tomllib.loads(text)
    hooks = config.get("hooks", {})
    source = Path(os.path.realpath(folder)) / "config.toml"
    for event in codex.EVENTS:
        if event not in hooks:
            continue
        group = hooks[event][0]
        trusted = hooks["state"].get(f"{source}:{codex.LABELS[event]}:0:0", {})
        digest = codex.hook_hash(event, group, group["hooks"][0])
        if trusted.get("trusted_hash") == digest:
            text = text.replace(f'"{digest}"', f'"{LADO_HOOK_HASH}"')
    return text


def _walk(folder: Path, home: Path, skip: tuple[str, ...] = ()) -> tuple[dict, list, dict]:
    """The files (mode and text), folders and links under `folder`, normalised; the top
    entries named in `skip` left out."""
    files, links, folders = {}, {}, []
    for root, dirs, names in os.walk(folder):
        if Path(root) == folder:
            dirs[:] = [d for d in dirs if d not in skip]
        for name in sorted(dirs + names):
            path = Path(root) / name
            rel = str(path.relative_to(folder))
            if rel in skip:
                continue
            if path.is_symlink():
                links[rel] = _norm(os.readlink(path), home)
            elif path.is_dir():
                folders.append(rel)
            elif path.is_file() and rel not in OWN_FILES:
                mode = stat.S_IMODE(path.stat().st_mode)
                text = path.read_text()
                if rel == "config.toml" and "hooks" in text:
                    text = _hook_hashes(folder, text)
                files[rel] = {"mode": oct(mode), "text": _norm(text, home)}
    return dict(sorted(files.items())), sorted(folders), dict(sorted(links.items()))


# LADO's own entries of an agent's state folder (lado.providers.base), not the CLI's.
OWN_STATE = (base.TEMP_RECORD, base.QUEUES)


def snapshot(folder: Path, launch: base.Launch, home: Path, own: Path | None = None) -> dict:
    """What a launch left in the agent's `folder` (and, for the OpenCode family, in its
    state folder `own`) and how it starts, normalised."""
    files, folders, links = _walk(folder, home)
    model, effort = launch.model, launch.effort
    found = {
        "files": files,
        "folders": folders,
        "links": links,
        "argv": _norm(launch.argv, home),
        "env": _norm(launch.env, home),
        "warnings": _norm(launch.warnings, home),
        "model": [model.name, model.source, model.detail] if model else None,
        "cli_env": list(launch.cli_env),
    }
    if effort is not None:
        found["effort"] = [effort.name, effort.source, effort.detail]
    if own is not None:
        found["state"] = None
        if own.exists():
            files, folders, links = _walk(own, home, OWN_STATE)
            found["state"] = {"files": files, "folders": folders, "links": links}
    return found


def state_folder(case: tuple, agent: state.Agent) -> Path | None:
    """The agent's state folder for a case whose snapshot holds it (FAMILY), else None."""
    return base.state_path(agent) if case[0] in FAMILY else None


@contextlib.contextmanager
def pinned(case: tuple) -> Iterator[None]:
    """The machine as the case's launch sees it: a Codex case on Linux, in LADO's container
    or not as it says."""
    if not case[0].endswith("codex"):
        yield
        return
    extra = case[4] if len(case) > 4 else {}
    platform, container = sys.platform, os.environ.pop("LADO_CONTAINER", None)
    sys.platform = "linux"
    if extra.get("container"):
        os.environ["LADO_CONTAINER"] = "1"
    try:
        yield
    finally:
        sys.platform = platform
        os.environ.pop("LADO_CONTAINER", None)
        if container is not None:
            os.environ["LADO_CONTAINER"] = container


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
    for variable in [v for v in os.environ if v.startswith("LADO_")]:
        del os.environ[variable]  # the user's LADO_REPOS, LADO_CONTAINER, ...
    # The commands of a spec as the runtime names them for the provider (lado.runtime._spec).
    rendered = cases(
        functools.partial(interpreter.run_module, python=base.LADO),
        functools.partial(mcp_exec.wrap, python=base.LADO),
    )
    for name, case in cases(interpreter.run_module, mcp_exec.wrap).items():
        provider = providers.get(case[0])
        with tempfile.TemporaryDirectory() as tmp:
            home = _home(Path(tmp).resolve())
            agent, sess, spec = setup(rendered[name] if base.renders(provider) else case, home)
            spec = dataclasses.replace(spec, git=gitpaths.folders(Path(agent.cwd)))
            folder = base.config_path(agent)
            with pinned(case):
                bundle = base.prepare(provider, agent, sess, spec, notice(case))
                env = {**spec.environ, **bundle.launch.env}
                launch = provider.write_launch(bundle, folder, Path(agent.cwd), env)
            record = snapshot(folder, launch, home, state_folder(case, agent))
        (HERE / f"{name}.json").write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")
        print(name)


if __name__ == "__main__":
    main()
