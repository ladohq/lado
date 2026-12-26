"""What the tests with real agent CLIs share: the live tests (tests/live/, real models) and the
smoke tests (tests/smoke/, no model). Their isolation, a provider with a test model, the
dialogs a human answers once per folder, the agents' processes, the `lado server` of `server`
mode, and the evidence a failed test keeps."""

import dataclasses
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

import agent_helpers
import leftovers
import pytest
from agent_helpers import refuse_unless_isolated

from lado import agent_client, runtime, self_update, server_start, state, tmux
from lado.providers import base, codex
from lado.providers.claude import ClaudeProvider
from lado.providers.codex import CodexProvider
from lado.providers.kilo import KiloProvider
from lado.providers.opencode import OpenCodeProvider
from lado.server import agent_socket
from lado.server import run as server_run

CLASSES = {
    "claude": ClaudeProvider,
    "codex": CodexProvider,
    "kilo": KiloProvider,
    "opencode": OpenCodeProvider,
}

# What a variable's name says of it: a credential, or the namespace of an agent CLI or model
# provider. A real CLI's test removes all of them before its setup, then sets only what the
# setup names: a list of names to remove lags behind the providers each CLI reads (Kilo and
# OpenCode took OPENROUTER_API_KEY for a login).
CREDENTIAL_WORDS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "CREDENTIAL", "AUTH")
CLI_PREFIXES = ("ANTHROPIC_", "CLAUDE", "OPENAI_", "OPENROUTER_", "CODEX_", "OPENCODE", "KILO")
# The test's own folders for the CLIs (tests/conftest.py's claude_config and codex_home).
TEST_HOMES = ("CLAUDE_CONFIG_DIR", "CODEX_HOME")
# git's config from the environment, one whole: GIT_CONFIG_KEY_<n> alone is a credential's
# name by the rule, and a GIT_CONFIG_COUNT without its keys stops every git command.
GIT_CONFIG = re.compile(r"GIT_CONFIG_(COUNT|KEY_\d+|VALUE_\d+)")


def is_credential(name: str) -> bool:
    """Whether a real CLI's test removes the variable. Never LADO's own names (`LADO_*`): no
    CLI reads them, and LADO gives its agents some of them."""
    upper = name.upper()
    if upper in TEST_HOMES or upper.startswith("LADO_"):
        return False
    if GIT_CONFIG.fullmatch(upper):
        return True
    return any(w in upper for w in CREDENTIAL_WORDS) or upper.startswith(CLI_PREFIXES)


def clear_credentials(monkeypatch) -> None:
    """Remove from the test's environment every variable a CLI could take for a login or a
    setting of its own; the test then sets what its CLI gets."""
    for name in [n for n in os.environ if is_credential(n)]:
        monkeypatch.delenv(name)


def own_home(monkeypatch, home: Path) -> Path:
    """Give the test's CLIs `home` as HOME and its XDG folders, so none reads the user's login
    or config or writes its logs and databases beside them."""
    monkeypatch.setenv("HOME", str(home))
    for variable, folder in [
        ("XDG_CONFIG_HOME", ".config"),
        ("XDG_DATA_HOME", ".local/share"),
        ("XDG_CACHE_HOME", ".cache"),
        ("XDG_STATE_HOME", ".local/state"),
    ]:
        (home / folder).mkdir(parents=True, exist_ok=True)
        monkeypatch.setenv(variable, str(home / folder))
    return home


@pytest.fixture(scope="session")
def opencode_plugin_package(tmp_path_factory) -> Path:
    """A folder holding `@opencode-ai/plugin` of the installed OpenCode's version as plain npm
    installs it (package.json, package-lock.json, node_modules), made once per pytest worker.
    Fails with npm's output when npm cannot install it."""
    root = tmp_path_factory.mktemp("opencode-plugin")
    package = root / "package"
    package.mkdir()
    with pytest.MonkeyPatch.context() as patch:
        # `opencode --version` makes its folders in this home, not the user's; npm's cache
        # stays in the temp folder too.
        own_home(patch, root / "home")
        patch.setenv("npm_config_cache", str(root / "npm-cache"))
        version = subprocess.run(
            ["opencode", "--version"], capture_output=True, text=True, timeout=60, check=True
        ).stdout.strip()
        command = ["npm", "install", "--no-audit", "--no-fund", f"@opencode-ai/plugin@{version}"]
        try:
            npm = subprocess.run(command, cwd=package, capture_output=True, text=True, timeout=300)
            failed = f"exited {npm.returncode}" if npm.returncode else ""
            output = f"{npm.stdout}\n{npm.stderr}"
        except subprocess.TimeoutExpired as exc:
            failed, output = "timed out after 300 s", f"{exc.stdout}\n{exc.stderr}"
    if failed:
        pytest.fail(f"{' '.join(command)} {failed}\n{output}", pytrace=False)
    return package


def give_plugin_package(package: Path, folder: Path) -> None:
    """Copy `package` (opencode_plugin_package) into OpenCode's config folder `folder`: all
    three parts, as OpenCode finds them after its own install."""
    for part in ["package.json", "package-lock.json"]:
        shutil.copy(package / part, folder / part)
    shutil.copytree(package / "node_modules", folder / "node_modules", symlinks=True)


def files_holding(folders, secrets) -> list[Path]:
    """Every file (no link) under `folders` whose bytes hold one of `secrets`."""
    wanted = [s.encode() for s in secrets if s]
    found = []
    for folder in folders if wanted else ():
        if not Path(folder).is_dir():
            continue
        for path in Path(folder).rglob("*"):
            if path.is_file() and not path.is_symlink():
                data = path.read_bytes()
                if any(s in data for s in wanted):
                    found.append(path)
    return found


def check_no_secret(folders, secrets) -> None:
    """Fail, naming the files, when one under `folders` (None: none) holds one of `secrets`;
    env.json, an agent's environment for its window, is removed once read."""
    holding = [p for p in files_holding(filter(None, folders), secrets) if p.name != "env.json"]
    if holding:
        pytest.fail(f"a secret is in: {sorted(map(str, holding))}")


CLAUDE_TRUST = "Yes, I trust this folder"
CODEX_TRUST = "Trust this folder?"

EVIDENCE = Path(tempfile.gettempdir(), "lado-live-evidence")


def with_model(provider_class: type[base.Provider], model: str) -> base.Provider:
    """The provider, with `--model` added to its agents' argv.

    The tests' own model for every session of the provider, apart from a session's model
    (`lado start --model`). Hooks run in their own processes and look up the real provider
    by name, which parses events the same way.
    """

    def with_argv(launch: base.Launch) -> base.Launch:
        argv = [launch.argv[0], "--model", model, *launch.argv[1:]]
        return base.Launch(argv, launch.env, launch.warnings)

    class WithModel(provider_class):
        def launch_command(self, *args, **kwargs) -> base.Launch:
            return with_argv(super().launch_command(*args, **kwargs))

    # A provider that renders its launch (base.renders) gets the model in its bundle.
    class RenderedWithModel(provider_class):
        def render(self, *args, **kwargs) -> base.Bundle:
            bundle = super().render(*args, **kwargs)
            return dataclasses.replace(bundle, launch=with_argv(bundle.launch))

    provider = (RenderedWithModel if base.renders(provider_class()) else WithModel)()
    provider.model = model  # also for checks that run the CLI themselves
    return provider


# The real CLIs' login status commands (lado.providers.base.run_status), taken before
# tests/conftest.py's cli_logins stands in for them in each test.
RUN_STATUS = base.run_status
# The real probe of Codex's sandbox, before tests/conftest.py's codex_sandbox stands in for it.
SANDBOX_ERROR = codex._sandbox_error


@pytest.fixture
def held_locks() -> list:
    """The server locks a test holds until `isolated` has swept its processes: `server_mode`
    hands its lock over here, as it is torn down before `isolated`."""
    return []


@pytest.fixture
def evidence_secrets() -> tuple[str, ...]:
    """What `isolated` redacts in the evidence it keeps; a conftest whose tests have secrets
    gives its own."""
    return ()


@pytest.fixture(autouse=True)
def isolated(
    request,
    lado_home,
    monkeypatch,
    kill_tmux_server,
    cli_logins,
    codex_sandbox,
    held_locks,
    evidence_secrets,
):
    if shutil.which("tmux") is None:
        pytest.skip("tmux not installed")
    monkeypatch.setattr(base, "run_status", RUN_STATUS)  # the real CLIs answer
    monkeypatch.setattr(codex, "_sandbox_error", SANDBOX_ERROR)  # and the real Codex sandbox
    socket = f"lado-test-{uuid.uuid4().hex[:8]}"  # a tmux server of its own for each test
    monkeypatch.setenv("LADO_TMUX_SOCKET", socket)
    refuse_unless_isolated()
    yield
    down = []
    try:
        # The test's `lado start` brought up a server of its home:
        # stopped, and kept down as `lado update` keeps it (its lock and the update's),
        # so the dying agents' last hooks queue at once while the sweep runs (`server_mode`
        # hands over a server lock it holds already).
        if state.home_path().is_dir():
            down.append(self_update.take_lock())
            if not held_locks:
                down.append(agent_helpers.take_down())
        kill_tmux_server(socket)
        left = leftovers.sweep(lado_home)
    finally:
        for lock in down:
            if lock is not None:
                lock.close()
        while held_locks:
            held_locks.pop().close()
    fail_if_left(left, request.module, request.node.name, evidence_secrets)


def fail_if_left(left: list, module, name: str, secrets: tuple[str, ...] = ()) -> None:
    """Fail the test `name` of `module` when its sweep killed processes (`left`), keeping its
    evidence first (save_evidence) and naming the folder; nothing kept when `left` is empty."""
    if left:
        kept = save_evidence(module, name, secrets)
        leftovers.fail_if(left, f"the test (LADO evidence {kept})")


def save_evidence(module, name: str, secrets: tuple[str, ...] = ()) -> str:
    """Keep what shows why the test `name` failed (agent_helpers.keep_evidence) in a folder of
    its own under EVIDENCE, each of `secrets` redacted; what became of it, naming the folder.
    The test's module names its session as SESSION."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    folder = EVIDENCE / f"{stamp}-{re.sub(r'[^A-Za-z0-9_.-]', '_', name)}"
    try:
        agent_helpers.keep_evidence(module.SESSION, folder, secrets)
        return f"kept in {folder}"
    except Exception as exc:  # the test's own failure must still be reported
        return f"could not keep it in {folder}: {exc!r}"


def keep_evidence(item, report, secrets: tuple[str, ...] = ()) -> None:
    """When a test fails, keep its evidence (save_evidence) before teardown kills its tmux
    server and removes its LADO home, and name the folder in the failure report. A passing
    test keeps nothing; a teardown's failure is `isolated`'s to keep (fail_if_left). For a
    conftest's pytest_runtest_makereport."""
    if not report.failed or report.when == "teardown":
        return
    report.sections.append(("LADO evidence", save_evidence(item.module, item.name, secrets)))


@pytest.fixture
def server_mode(lado_home, monkeypatch, held_locks):
    """The session's agents reach LADO through a `lado server` of the test's LADO_HOME, its
    address in the test's environment. At the teardown it is stopped and
    kept down to the end of `isolated`'s sweep (down_to_the_sweep), so that a dying agent's
    late hook starts no other."""
    address = agent_socket.socket_path(state.home(), os.getuid())
    monkeypatch.setenv(agent_client.ADDRESS_VARIABLE, str(address))
    process = subprocess.Popen(
        server_start.command("server", "--port", "0"),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        server_run.wait_ready()
        yield
    finally:
        lock = down_to_the_sweep(process)
        if lock is not None:
            held_locks.append(lock)


def down_to_the_sweep(process: subprocess.Popen):
    """Stop the test's `lado server` (`process`) and any a hook started meanwhile, and reap
    `process`: the server's lock, held (agent_helpers.take_down) until the caller closes it
    after the leftover sweep; None for a home the test deleted, where no server starts. A
    hook that finds no server starts one (lado.server_start), and a dying
    agent's hook may come after the session's stop."""
    try:
        return agent_helpers.take_down() if state.home_path().is_dir() else None
    finally:
        if process.poll() is None:
            process.terminate()  # a home the test deleted: no server.json to stop it by
        process.wait(timeout=30)


def status(session: str, agent: str) -> str:
    current = state.get_agent(session, agent)
    if current is None:
        pytest.fail(f"agent {agent} is gone\n{agent_helpers.diagnostics(session)}")
    return current.status


def codex_turn_closed(session: str, agent: str) -> bool:
    """Whether Codex itself closed the agent's last turn: in its newest journal the last
    `task_started` or `task_complete` is a `task_complete`. LADO's idle is not enough before
    typing: Codex runs its Stop hook, which tells LADO idle, before it closes the turn, and a
    line typed in between goes into the ending turn and never reaches the model (LAD-430)."""
    journal = codex._newest_journal(base.config_path(state.get_agent(session, agent)))
    if journal is None:
        return False
    closed = False
    for line in codex._whole_lines(journal, 0).splitlines():
        entry = json.loads(line)
        if entry.get("type") == "event_msg":
            kind = entry["payload"].get("type")
            if kind in ("task_started", "task_complete"):
                closed = kind == "task_complete"
    return closed


def answer_dialogs(provider: str, session: str, window: str) -> None:
    """Fail when the agent (named as its window) shows a dialog a human would answer once per
    repo before it can start: none shows, as LADO settles them before the agent starts
    (Provider.first_hook_blocker; Claude Code's trust in its config, Codex's in the agent's
    own config.toml)."""
    for cli, trust in (("claude", CLAUDE_TRUST), ("codex", CODEX_TRUST)):
        if provider == cli and trust in tmux.capture(session, window):
            reason = runtime.status_reason(session, window)
            pytest.fail(f"{cli} asks whether to trust the repo after all; LADO: {reason}")


def agent_processes(target: str = "") -> set[int]:
    """The test tmux server and every process below it: agents, hooks, MCP servers. With
    `target`, that window's process and every process below it."""
    if target:
        root = tmux.run("display-message", "-p", "-t", target, "#{pane_pid}").strip()
    else:
        root = tmux.run("display-message", "-p", "#{pid}").strip()
    table = subprocess.run(["ps", "-A", "-o", "pid=,ppid="], capture_output=True, text=True)
    children: dict[int, list[int]] = {}
    for line in table.stdout.splitlines():
        pid, ppid = map(int, line.split())
        children.setdefault(ppid, []).append(pid)
    found, todo = set(), [int(root)]
    while todo:
        pid = todo.pop()
        found.add(pid)
        todo += children.get(pid, [])
    return found


def alive(pids: set[int]) -> set[int]:
    living = set()
    for pid in pids:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            continue
        except PermissionError:
            pass
        living.add(pid)
    return living


def check_gone(processes: set[int], after: str) -> None:
    deadline = time.monotonic() + 30
    while (left := alive(processes)) and time.monotonic() < deadline:
        time.sleep(0.5)
    if left:
        ps = subprocess.run(
            ["ps", "-o", "pid,ppid,command", "-p", ",".join(map(str, left))],
            capture_output=True,
            text=True,
        )
        pytest.fail(f"processes left after {after}:\n{ps.stdout}")
