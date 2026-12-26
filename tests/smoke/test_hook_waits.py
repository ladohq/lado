"""What each real CLI does when LADO's hook, or the plugin's handler, outlasts its limit: the
facts of the table "Hook events by CLI" in docs/design/agents.md.

Each test runs the smoke's real LADO session (tests/smoke/conftest.py) with every hook
command wrapped by slow_hook.py, which marks its start and end in a log; the hook of the
event under test sleeps SLEEP seconds before it runs LADO's own, under a limit of LIMIT
seconds that the test gives Claude Code and Codex for that event alone. From the marks, the
time the hook's process ended and the time of the CLI's next step (its next request at the
endpoint, its next hook, its dialog, its exit) a test reads whether the CLI killed the hook,
waited for it or went on without it, and asserts what was seen, so that a new pin that
changes it turns the smoke red."""

import contextlib
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import agent_helpers
import fake_endpoint as endpoints
import pytest
import real_clis
from real_clis import answer_dialogs, status

from lado import runtime, state, tmux
from lado.providers import base, claude, codex, opencode_family

pytestmark = pytest.mark.smoke

SESSION = "smoke"
LIMIT = 3  # the limit of the hook under test, in seconds
SLEEP = 15  # how long its wrapper sleeps: well past LIMIT, so each outcome reads apart
SLOW_HOOK = Path(__file__).with_name("slow_hook.py")
FORM_MCP = Path(__file__).with_name("form_mcp.py")
# How long Claude Code waits for its SessionEnd hooks at its exit, /clear and /resume when
# none sets a `timeout`: 1.5 s, else the largest `timeout`, at most 60 s;
# CLAUDE_CODE_SESSIONEND_HOOKS_TIMEOUT_MS replaces it (read in the binary of 2.1.295). LADO
# writes its own a `timeout` (claude.SESSION_END_TIMEOUT).
SESSION_END_BOUND = claude.SESSION_END_TIMEOUT
DISPOSE_WAIT = 10  # how long after the CLI's end a test waits for the plugin's dispose


def alive(pid: int) -> bool:
    return bool(real_clis.alive({pid}))


class HookRun:
    """One run of a slow hook, from its start mark: `began` when it started; `gone()` how long
    after that its process ended, watched from its start, or None when it reached its end mark
    (nobody killed it) or still ran SLEEP + 3 s after its start."""

    def __init__(self, hooks: "SlowHooks", event: str, began: float, pid: int):
        self.hooks, self.event, self.began, self.pid = hooks, event, began, pid
        self._ended: float | None = None
        self._watch = threading.Thread(target=self._watch_pid, daemon=True)
        self._watch.start()

    def _watch_pid(self) -> None:
        while time.time() < self.began + SLEEP + 3:
            if not alive(self.pid):
                self._ended = time.time()
                return
            time.sleep(0.05)

    def gone(self) -> float | None:
        self._watch.join()
        if self._ended is None or self.pid in self.hooks.pids("end", self.event):
            return None
        return self._ended - self.began


@dataclass
class SlowHooks:
    """The wrapped hooks of a test: `slow` the events whose hook sleeps, and for how long."""

    log: Path
    slow: dict[str, float] = field(default_factory=dict)

    def _marks(self, what: str, event: str) -> list[tuple[float, int]]:
        if not self.log.exists():
            return []
        lines = [line.split() for line in self.log.read_text().splitlines()]
        whole = [line for line in lines if len(line) == 4]  # not one a hook is still writing
        return [(float(t), int(p)) for kind, name, t, p in whole if (kind, name) == (what, event)]

    def times(self, what: str, event: str) -> list[float]:
        """The times of the `what` marks (start, end) of `event`'s hook, oldest first."""
        return [t for t, _ in self._marks(what, event)]

    def pids(self, what: str, event: str) -> list[int]:
        return [p for _, p in self._marks(what, event)]

    def started(self, event: str, timeout: float = 30, nth: int = 0) -> HookRun:
        """The `nth` run of `event`'s hook, once it started."""
        enough = lambda: len(self._marks("start", event)) > nth  # noqa: E731
        wait_for(enough, f"the hook of {event} to start", timeout)
        return HookRun(self, event, *self._marks("start", event)[nth])


@pytest.fixture
def slow_hooks(monkeypatch, tmp_path):
    """Every hook command LADO writes goes through slow_hook.py; a test puts the event under
    test in `slow` before the session starts."""
    hooks = SlowHooks(tmp_path / "hooks.log")
    real = base.hook_argv

    def wrapped(agent: state.Agent, event: str, python: str = sys.executable) -> list[str]:
        # `python` leads (a rendered launch's placeholder, put in at materialize); the hook
        # it runs names this interpreter.
        seconds = f"{hooks.slow.get(event, 0):g}"
        return [python, "-I", str(SLOW_HOOK), str(hooks.log), event, seconds] + real(agent, event)

    monkeypatch.setattr(base, "hook_argv", wrapped)
    yield hooks
    # A later run of the slow event (Codex's PostToolUse after each tool) may still sleep, or
    # start: the CLI goes first. A CLI's end does not end its hooks, and one that has just
    # started has no start mark yet (CI, LAD-352): they are found by their log in their
    # command line until none has been seen for HOOKS_QUIET s.
    tmux.kill_server()
    deadline = time.monotonic() + HOOKS_QUIET
    while time.monotonic() < deadline:
        for pid in hook_processes(hooks.log):
            deadline = time.monotonic() + HOOKS_QUIET
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
        time.sleep(0.05)


HOOKS_QUIET = 1.0  # longer than a CLI takes to die once its tmux server is killed


def hook_processes(log: Path) -> list[int]:
    """The pids of the wrapped hooks that write to `log`."""
    ps = ["ps", "-ww", "-U", str(os.getuid()), "-o", "pid=,command="]
    lines = subprocess.run(ps, capture_output=True, text=True, check=True).stdout.splitlines()
    own = [line.split(None, 1) for line in lines if f"{SLOW_HOOK} {log} " in line]
    return [int(pid) for pid, _ in own]


def wait_for(check, what: str, timeout: float):
    return agent_helpers.wait_for(check, what, SESSION, timeout, interval=0.1)


def moment(check, what: str, timeout: float) -> float:
    """When `check` became true, to a tenth of a second."""
    wait_for(check, what, timeout)
    return time.time()


def model_requests(endpoint) -> int:
    return len([r for r in endpoint.requests if r[0] == "POST" and "count_tokens" not in r[1]])


def idle(provider: str, agent: str = "supervisor"):
    def check():
        answer_dialogs(provider, SESSION, agent)
        return status(SESSION, agent) == "idle"

    return check


def observed(run: HookRun, went_on: float) -> tuple[float, float | None]:
    """How long after the hook's start the CLI went on and the hook's process ended (None: it
    was not killed), with the evidence printed."""
    gone = run.gone()
    print(f"{run.event}: the CLI went on {went_on - run.began:.1f} s after the hook's start")
    print(f"{run.event}: the hook's process ended {gone and round(gone, 1)} s after its start")
    try:
        print(f"window of the supervisor:\n{tmux.capture(SESSION, 'supervisor')}")
    except tmux.TmuxError:
        print("window of the supervisor: gone")
    print(f"hook marks:\n{run.hooks.log.read_text()}")
    return went_on - run.began, gone


def at_the_limit(seconds: float | None, limit: float = LIMIT) -> bool:
    return seconds is not None and limit - 0.5 <= seconds <= limit + 3


def killed_at_the_limit(run: HookRun, went_on: float) -> None:
    """The CLI waited for the hook until its limit, killed it and went on."""
    waited, gone = observed(run, went_on)
    assert at_the_limit(gone), "the CLI did not kill the hook at its limit"
    assert at_the_limit(waited), "the CLI did not go on at the limit"


def claude_limit(monkeypatch, event: str) -> None:
    """Claude Code waits LIMIT seconds for the hook of `event`."""
    own = claude._timeout
    monkeypatch.setattr(claude, "_timeout", lambda e: LIMIT if e == event else own(e))


@pytest.fixture
def anthropic(fake_endpoint, tmp_path, monkeypatch):
    """Claude Code on the scripted server of Anthropic's API instead of the 401 endpoint."""
    server = endpoints.Anthropic("claude-smoke", tmp_path / "shell-ran")
    server.context = 1_000_000  # Claude Code's own model asks for a large output
    monkeypatch.setenv("ANTHROPIC_BASE_URL", server.url)
    yield server
    server.close()


def claude_session(repo: Path, event: str, monkeypatch, mode: str = "bypassPermissions", kits=None):
    claude_limit(monkeypatch, event)
    runtime.start_session(str(repo), SESSION, mode, "claude", kits)


@pytest.mark.parametrize("smoke_provider", ["claude"], indirect=True)
def test_claude_code_kills_a_session_start_hook_at_its_limit_and_takes_the_first_prompt(
    smoke_repo, smoke_provider, fake_endpoint, slow_hooks, monkeypatch
):
    """The first turn waits for SessionStart (providers/claude.py): a prompt typed while it
    runs starts its turn when Claude Code ends the hook."""
    slow_hooks.slow["SessionStart"] = SLEEP
    claude_session(smoke_repo, "SessionStart", monkeypatch)
    run = slow_hooks.started("SessionStart", 60)
    time.sleep(1)
    tmux.send_text(SESSION, "supervisor", "a prompt for the model")
    went_on = slow_hooks.started("UserPromptSubmit").began
    killed_at_the_limit(run, went_on)


@pytest.mark.parametrize("smoke_provider", ["claude"], indirect=True)
def test_claude_code_kills_a_prompt_submit_hook_at_its_limit_and_sends_the_prompt(
    smoke_repo, smoke_provider, fake_endpoint, slow_hooks, monkeypatch
):
    slow_hooks.slow["UserPromptSubmit"] = SLEEP
    claude_session(smoke_repo, "UserPromptSubmit", monkeypatch)
    wait_for(idle("claude"), "the supervisor to be idle after its start", 60)
    asked = model_requests(fake_endpoint)
    tmux.send_text(SESSION, "supervisor", "a prompt for the model")
    run = slow_hooks.started("UserPromptSubmit")
    went_on = moment(lambda: model_requests(fake_endpoint) > asked, "the turn's request", 30)
    killed_at_the_limit(run, went_on)


@pytest.mark.parametrize("smoke_provider", ["claude"], indirect=True)
def test_claude_code_does_not_wait_for_a_stop_failure_hook_and_kills_it_at_its_limit(
    smoke_repo, smoke_provider, fake_endpoint, slow_hooks, monkeypatch
):
    """The turn ends on the endpoint's 401; a prompt typed while its StopFailure hook runs
    starts the next turn at once."""
    slow_hooks.slow["StopFailure"] = SLEEP
    claude_session(smoke_repo, "StopFailure", monkeypatch)
    wait_for(idle("claude"), "the supervisor to be idle after its start", 60)
    tmux.send_text(SESSION, "supervisor", "a prompt for the model")
    run = slow_hooks.started("StopFailure")
    time.sleep(1)
    prompts = len(slow_hooks.times("start", "UserPromptSubmit"))  # the next prompt's is past them
    tmux.send_text(SESSION, "supervisor", "the next prompt")
    went_on = slow_hooks.started("UserPromptSubmit", nth=prompts).began
    waited, gone = observed(run, went_on)
    assert waited < LIMIT - 0.5, "Claude Code waited for StopFailure"
    assert at_the_limit(gone), "Claude Code did not kill StopFailure at its limit"


@pytest.mark.parametrize("smoke_provider", ["claude"], indirect=True)
def test_claude_code_waits_for_a_session_end_hook_to_its_timeout_at_its_exit(
    smoke_repo, smoke_provider, fake_endpoint, slow_hooks, monkeypatch
):
    """LADO's own SessionEnd, with its `timeout`: Claude Code waits for it to that bound at
    its exit, not the 1.5 s of a hook without one."""
    slow_hooks.slow["SessionEnd"] = SLEEP
    runtime.start_session(str(smoke_repo), SESSION, "bypassPermissions", "claude")
    wait_for(idle("claude"), "the supervisor to be idle after its start", 60)
    target = f"={SESSION}:=supervisor"
    cli = int(tmux.run("display-message", "-p", "-t", target, "#{pane_pid}").strip())
    tmux.send_text(SESSION, "supervisor", "/exit")
    run = slow_hooks.started("SessionEnd")
    went_on = moment(lambda: not alive(cli), "Claude Code's exit", 30)
    waited, gone = observed(run, went_on)
    # The bound leaves a notification's attempt of 2 s its time (agents.md, Notes, finding
    # 1). A wide window: a slow runner starts and kills the hook late.
    assert gone is not None and 3.0 <= gone <= 5.5, "Claude Code did not end the hook at its bound"
    assert at_the_limit(waited, SESSION_END_BOUND), "Claude Code did not exit at the bound"


@pytest.mark.parametrize("smoke_provider", ["claude"], indirect=True)
def test_claude_code_shows_its_dialog_during_a_permission_request_hook_and_kills_it_at_its_limit(
    smoke_repo, smoke_provider, anthropic, slow_hooks, monkeypatch
):
    slow_hooks.slow["PermissionRequest"] = SLEEP
    claude_session(smoke_repo, "PermissionRequest", monkeypatch, mode="default")
    wait_for(idle("claude"), "the supervisor to be idle after its start", 60)
    tmux.send_text(SESSION, "supervisor", endpoints.RUN_TOOLS)
    run = slow_hooks.started("PermissionRequest")
    shown = lambda: "Do you want to proceed" in tmux.capture(SESSION, "supervisor")  # noqa: E731
    went_on = moment(shown, "the permission dialog", 30)
    waited, gone = observed(run, went_on)
    assert waited < LIMIT - 0.5, "Claude Code waited for PermissionRequest before its dialog"
    assert at_the_limit(gone), "Claude Code did not kill PermissionRequest at its limit"


@pytest.mark.parametrize("smoke_provider", ["claude"], indirect=True)
def test_claude_code_kills_an_elicitation_hook_at_its_limit_and_shows_the_form(
    smoke_repo, smoke_provider, anthropic, slow_hooks, monkeypatch, tmp_path
):
    """The lead of a kit gives the agent form_mcp.py as the kit's MCP server, whose tool asks
    for a form. The fake model calls the tool only when the request offers it, so this also
    proves that a kit's tool reaches the model from the first turn, not only by name behind
    ToolSearch as Claude Code 2.1.346+ defers a server without alwaysLoad (LAD-402)."""
    kit = tmp_path / "kits" / "probe"
    (kit / "agents").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: probe\nversion: 1.0.0\nsupervisor: lead\n")
    server = {"command": [sys.executable, "-I", str(FORM_MCP)]}
    front = {"name": "lead", "description": "leads", "mcp": {"probe": server}}
    (kit / "agents" / "lead.md").write_text(
        f"---\n{json.dumps(front)}\n---\nYou lead.\n"  # JSON is YAML
    )
    agent_helpers.install_kit(kit)
    slow_hooks.slow["Elicitation"] = SLEEP
    claude_session(smoke_repo, "Elicitation", monkeypatch, kits=["probe"])
    wait_for(idle("claude"), "the supervisor to be idle after its start", 60)
    tmux.send_text(SESSION, "supervisor", endpoints.ASK_FORM)
    run = slow_hooks.started("Elicitation")
    shown = lambda: "SMOKE-FORM" in tmux.capture(SESSION, "supervisor")  # noqa: E731
    went_on = moment(shown, "the MCP server's form", 30)
    killed_at_the_limit(run, went_on)


@pytest.fixture
def responses(smoke_provider, fake_endpoint, codex_home, tmp_path):
    """Codex on the scripted server of the Responses API instead of the 401 endpoint."""
    server = endpoints.Responses("smoke-model", tmp_path / "shell-ran")
    config = codex_home / "config.toml"
    config.write_text(config.read_text().replace(fake_endpoint.url, server.url))
    yield server
    server.close()


def codex_session(repo: Path, event: str, monkeypatch, mode: str = "bypassPermissions") -> None:
    """Codex waits LIMIT seconds for the hook of `event`."""
    monkeypatch.setitem(codex.HOOK_TIMEOUTS, event, LIMIT)
    runtime.start_session(str(repo), SESSION, mode, "codex")


def codex_tools_turn() -> None:
    """Once LADO's first input started Codex's session and its turn ended, a turn with the
    scripted tools."""
    wait_for(idle("codex"), "the first turn's end", 60)
    # Codex's Stop hook tells LADO idle before Codex closes the turn; a prompt typed in
    # between goes into the ending turn, and no model request follows.
    closed = lambda: real_clis.codex_turn_closed(SESSION, "supervisor")  # noqa: E731
    wait_for(closed, "Codex to close the first turn", 30)
    tmux.send_text(SESSION, "supervisor", endpoints.RUN_TOOLS)


@pytest.mark.parametrize("smoke_provider", ["codex"], indirect=True)
def test_codex_kills_a_session_start_hook_at_its_limit_and_takes_the_first_input(
    smoke_repo, smoke_provider, fake_endpoint, slow_hooks, monkeypatch
):
    """Codex runs SessionStart when its first input is submitted, before UserPromptSubmit."""
    slow_hooks.slow["SessionStart"] = SLEEP
    codex_session(smoke_repo, "SessionStart", monkeypatch)
    run = slow_hooks.started("SessionStart", 60)
    went_on = slow_hooks.started("UserPromptSubmit").began
    killed_at_the_limit(run, went_on)


@pytest.mark.parametrize("smoke_provider", ["codex"], indirect=True)
def test_codex_kills_a_prompt_submit_hook_at_its_limit_and_sends_the_prompt(
    smoke_repo, smoke_provider, fake_endpoint, slow_hooks, monkeypatch
):
    slow_hooks.slow["UserPromptSubmit"] = SLEEP
    codex_session(smoke_repo, "UserPromptSubmit", monkeypatch)
    run = slow_hooks.started("UserPromptSubmit", 60)
    asked = lambda: [r for r in fake_endpoint.requests if r[1].endswith("/responses")]  # noqa: E731
    went_on = moment(asked, "the turn's request", 30)
    killed_at_the_limit(run, went_on)


@pytest.mark.parametrize("smoke_provider", ["codex"], indirect=True)
def test_codex_kills_a_post_tool_use_hook_at_its_limit_and_holds_the_next_tool_for_it(
    smoke_repo, smoke_provider, responses, slow_hooks, monkeypatch
):
    """The scripted turn: the shell, then LADO's list_agents, each with its PostToolUse. The
    next hook starts once the shell's is killed, and list_agents' result goes only once its own
    hook is killed."""
    slow_hooks.slow["PostToolUse"] = SLEEP
    codex_session(smoke_repo, "PostToolUse", monkeypatch)
    codex_tools_turn()
    run = slow_hooks.started("PostToolUse")
    sent = lambda: responses.result_at(endpoints.SHELL_CALL)  # noqa: E731
    wait_for(sent, "the shell's result at the server", 30)
    next_hook = slow_hooks.started("PostToolUse", nth=1).began
    listed = lambda: responses.result_at(endpoints.MCP_CALL)  # noqa: E731
    wait_for(listed, "list_agents' result at the server", 30)
    print(f"the next tool's PostToolUse {next_hook - run.began:.1f} s after the first's start")
    print(f"list_agents' result at the server {listed() - run.began:.1f} s after it")
    # The shell's result went at once in most runs and at the hook's end in one (macOS, CI):
    # printed, not asserted.
    waited, gone = observed(run, sent())
    assert at_the_limit(gone), "Codex did not kill PostToolUse at its limit"
    assert at_the_limit(next_hook - run.began), "the next PostToolUse ran before the first's end"
    assert at_the_limit(listed() - next_hook), "Codex did not hold list_agents' result to the limit"


def codex_asks(responses) -> None:
    """A turn whose shell call asks to leave the sandbox, so Codex in mode default asks."""
    responses.escalate = True
    codex_tools_turn()


@pytest.mark.parametrize("smoke_provider", ["codex"], indirect=True)
def test_codex_kills_a_permission_request_hook_at_its_limit_and_shows_its_dialog(
    smoke_repo, smoke_provider, responses, slow_hooks, monkeypatch
):
    slow_hooks.slow["PermissionRequest"] = SLEEP
    codex_session(smoke_repo, "PermissionRequest", monkeypatch, mode="default")
    codex_asks(responses)
    run = slow_hooks.started("PermissionRequest")
    shown = lambda: "Would you like to run" in tmux.capture(SESSION, "supervisor")  # noqa: E731
    went_on = moment(shown, "the approval dialog", 30)
    killed_at_the_limit(run, went_on)


@pytest.mark.parametrize("smoke_provider", ["codex"], indirect=True)
def test_codex_kills_an_interrupt_hook_at_its_limit_before_the_next_prompt(
    smoke_repo, smoke_provider, responses, slow_hooks, monkeypatch
):
    """The human's Esc at the approval dialog ends the turn: Codex runs Interrupt under LADO's
    own limit, its most (codex._timeout)."""
    slow_hooks.slow["Interrupt"] = SLEEP
    runtime.start_session(str(smoke_repo), SESSION, "default", "codex")
    codex_asks(responses)
    shown = lambda: "Would you like to run" in tmux.capture(SESSION, "supervisor")  # noqa: E731
    wait_for(shown, "the approval dialog", 30)
    tmux.run("send-keys", "-t", f"={SESSION}:=supervisor", "Escape")
    run = slow_hooks.started("Interrupt")
    time.sleep(0.3)
    prompts = len(slow_hooks.times("start", "UserPromptSubmit"))  # the next prompt's is past them
    tmux.send_text(SESSION, "supervisor", "the next prompt")
    went_on = slow_hooks.started("UserPromptSubmit", nth=prompts).began
    limit = codex.HOOK_TIMEOUTS["Interrupt"]
    waited, gone = observed(run, went_on)
    assert at_the_limit(gone, limit), "Codex did not kill Interrupt at its limit"
    assert at_the_limit(waited, limit), "Codex did not take the prompt at the limit"


# Kilo CLI and OpenCode: LADO's plugin awaits `lado hook` with no limit of its own
# (providers/opencode_plugin.js), so the question is whether the CLI awaits the plugin. Their
# tests name neither CLI: CI's cell of one picks its tests by `-k`, and the other's would skip.


def family_session(repo: Path, provider: str) -> None:
    runtime.start_session(str(repo), SESSION, "bypassPermissions", provider)
    wait_for(idle(provider), "the supervisor to be idle after its start", 60)


def chat_requests(endpoint) -> list[tuple[str, str]]:
    """The endpoint's requests (method, path) of a turn of Kilo or OpenCode."""
    return [r for r in endpoint.requests if r[1].endswith("/chat/completions")]


@pytest.mark.parametrize("smoke_provider", ["kilo", "opencode"], indirect=True)
def test_a_cli_of_lado_s_plugin_sends_no_prompt_before_its_chat_message_ends(
    smoke_repo, smoke_provider, fake_endpoint, slow_hooks
):
    slow_hooks.slow["chat.message"] = SLEEP
    family_session(smoke_repo, smoke_provider)
    before = len(chat_requests(fake_endpoint))
    tmux.send_text(SESSION, "supervisor", "a prompt for the model")
    run = slow_hooks.started("chat.message")
    asked = lambda: len(chat_requests(fake_endpoint)) > before  # noqa: E731
    went_on = moment(asked, "the turn's request", SLEEP + 15)
    ended = slow_hooks.times("end", "chat.message")
    print(f"{smoke_provider}: chat.message ended at {ended and round(ended[0] - run.began, 1)} s")
    waited, gone = observed(run, went_on)
    assert ended and waited >= ended[0] - run.began, "the CLI sent the prompt before the handler"


@pytest.mark.parametrize("smoke_provider", ["kilo", "opencode"], indirect=True)
def test_a_cli_of_lado_s_plugin_takes_the_next_prompt_while_its_session_idle_runs(
    smoke_repo, smoke_provider, fake_endpoint, slow_hooks
):
    """The turn ends on the endpoint's 401; a prompt typed while the plugin's handler of its
    session.idle sleeps starts the next turn, which ends on the 401 too, and its session.idle
    reaches the plugin while the first handler still sleeps."""
    slow_hooks.slow["session.idle"] = SLEEP
    family_session(smoke_repo, smoke_provider)
    tmux.send_text(SESSION, "supervisor", "a prompt for the model")
    run = slow_hooks.started("session.idle")
    asked = len(chat_requests(fake_endpoint))
    time.sleep(1)
    tmux.send_text(SESSION, "supervisor", "the next prompt")
    went_on = moment(lambda: len(chat_requests(fake_endpoint)) > asked, "the next turn", 30)
    second = slow_hooks.started("session.idle", nth=1).began
    print(f"{smoke_provider}: the next session.idle {second - run.began:.1f} s after the first")
    waited, gone = observed(run, went_on)
    # Before the handler's end, with room for a slow runner (3.3 s on CI's macOS).
    assert waited < SLEEP - 5, "the CLI waited for the plugin's session.idle"
    assert second - run.began < SLEEP - 5, "the CLI held its next event for the plugin's handler"


# The dispose tests record each step of the agent's end, so that a failure names the step that
# did not come (LAD-382): the CLI's process, the plugin's own dispose (marked by a wrapper
# around LADO's plugin, which stays as the product ships it), the dispose hook's start and end
# marks, and LADO's record. Each step's time goes into the JUnit report of a CI cell as the
# property `dispose_timings` (scripts/smoke_ci.py), green or red.

LATE_WAIT = 20  # how long a test past DISPOSE_WAIT goes on watching, only to time a late step
RESEND_AFTER = 3  # seconds after /exit's Enter: still unsent in the window, it gets one more
STEPS = {
    "cli_ended": "the CLI's process ended",
    "dispose_called": "the plugin's dispose was called",
    "hook_started": "the dispose hook started",
    "hook_ended": "the dispose hook ended",
    "lado_told": "LADO recorded the agent's end",
}
NEVER = {  # a step of STEPS but the first, not seen
    "dispose_called": "the plugin's dispose was never called",
    "hook_started": "its hook never started",
    "hook_ended": "the hook never ended",
    "lado_told": "LADO was not told",
}
# Written beside the test's marks: LADO's plugin with its dispose marked. appendFileSync is
# synchronous, so a mark written before the CLI dies is on disk. One export: the CLIs call
# each function a plugin module exports as a plugin.
TRACED_PLUGIN = """\
import { appendFileSync } from "node:fs"
import { LadoPlugin } from %(plugin)s

const mark = (what) => appendFileSync(%(marks)s, `${what} ${Date.now() / 1000}\\n`)

export const TracedLadoPlugin = async (input, options) => {
  mark("plugin-init")
  const handlers = await LadoPlugin(input, options)
  return {
    ...handlers,
    dispose: async () => {
      mark("dispose-called")
      try {
        await handlers.dispose()
      } finally {
        mark("dispose-returned")
      }
    },
  }
}
"""


@dataclass
class PluginMarks:
    """The marks of the traced plugin: `plugin-init`, `dispose-called`, `dispose-returned`."""

    log: Path

    def times(self, what: str) -> list[float]:
        if not self.log.exists():
            return []
        whole = self.log.read_text().split("\n")[:-1]  # not a line still being written
        return [float(t) for kind, t in (line.split() for line in whole) if kind == what]


@pytest.fixture
def traced_plugin(monkeypatch, tmp_path) -> PluginMarks:
    """Kilo and OpenCode load the traced plugin instead of LADO's, with the options LADO gives."""
    marks = PluginMarks(tmp_path / "plugin.log")
    wrapper = tmp_path / "traced_plugin.js"
    plugin = json.dumps(opencode_family.PLUGIN.as_uri())
    wrapper.write_text(TRACED_PLUGIN % {"plugin": plugin, "marks": json.dumps(str(marks.log))})
    monkeypatch.setattr(opencode_family.OpenCodeFamily, "plugin", wrapper)
    return marks


def process_tree(root: int) -> set[int]:
    """`root` and its descendants: the CLI, its workers, its MCP server."""
    ps = ["ps", "-U", str(os.getuid()), "-o", "pid=,ppid="]
    lines = subprocess.run(ps, capture_output=True, text=True, check=True).stdout.splitlines()
    children: dict[int, list[int]] = {}
    for pid, parent in (map(int, line.split()) for line in lines):
        children.setdefault(parent, []).append(pid)
    tree, todo = set(), [root]
    while todo:
        pid = todo.pop()
        tree.add(pid)
        todo += children.get(pid, [])
    return tree


def unsent(command: str) -> bool:
    """Whether the window shows `command` alone on a line, its input's: typed, not submitted.
    The CLI's list of commands shows it with its description."""
    try:
        screen = tmux.capture(SESSION, "supervisor")
    except tmux.TmuxError:
        return False
    return any(re.sub(r"[^!-~]", "", line) == command for line in screen.splitlines())


def epoch(created_at: str) -> float:
    """A time of lado.db (UTC) as time.time() gives it."""
    moment = datetime.strptime(created_at, "%Y-%m-%d %H:%M:%S.%f")
    return moment.replace(tzinfo=timezone.utc).timestamp()


class EndWatch:
    """The steps of an agent's end, each one's time once seen (STEPS and the extras: the last
    of the CLI's processes, the dispose's return), counted from `ended`."""

    def __init__(self, slow_hooks: SlowHooks, marks: PluginMarks):
        self.slow_hooks, self.marks = slow_hooks, marks
        target = f"={SESSION}:=supervisor"
        self.pane = int(tmux.run("display-message", "-p", "-t", target, "#{pane_pid}").strip())
        self.tree = process_tree(self.pane)
        self.ended = time.time()
        self.seen: dict[str, float] = {}
        self.second_enter = False

    def look(self) -> None:
        now = time.time()
        if not alive(self.pane):
            self.seen.setdefault("cli_ended", now)
        if not real_clis.alive(self.tree):
            self.seen.setdefault("cli_tree_ended", now)
        marked = {
            "dispose_called": self.marks.times("dispose-called"),
            "dispose_returned": self.marks.times("dispose-returned"),
            "hook_started": self.slow_hooks.times("start", "dispose"),
            "hook_ended": self.slow_hooks.times("end", "dispose"),
            "lado_told": [epoch(e.created_at) for e in told()],
        }
        for step, times in marked.items():
            if times:
                self.seen.setdefault(step, times[0])

    def after(self, step: str) -> float | None:
        """How long after the end `step` came, or None: not seen."""
        return round(self.seen[step] - self.ended, 2) if step in self.seen else None

    def timings(self) -> dict:
        steps = [*STEPS, "cli_tree_ended", "dispose_returned"]
        loaded = [round(t - self.ended, 2) for t in self.marks.times("plugin-init")]
        return {
            **{step: self.after(step) for step in steps},
            "plugin_init": loaded,
            "second_enter": self.second_enter,
        }

    def verdict(self, chain: list[str], command: str | None) -> str:
        """'' when the last step of `chain` came within DISPOSE_WAIT; else the first step that
        never came after the last that did, or that all came, late."""
        awaited = chain[-1]
        at = self.after(awaited)
        if at is not None and at <= DISPOSE_WAIT:
            return ""
        if at is not None:
            return f"slow: {STEPS[awaited]} {at:.1f} s after the end, past {DISPOSE_WAIT} s"
        within = f"within {DISPOSE_WAIT + LATE_WAIT} s of the end"
        came = [step for step in chain if step in self.seen]
        if not came:
            said = f"the CLI still runs {within}"
            if command:
                shown = "still shows" if unsent(command) else "does not show"
                said += f"; its window {shown} {command} unsent in its input"
            return said
        before, missing = came[-1], chain[chain.index(came[-1]) + 1]
        said = f"{STEPS[before]} at {self.after(before):.1f} s, and {NEVER[missing]} {within}"
        if before == "cli_ended":
            return said
        if "cli_ended" in self.seen:
            return f"{said}; the CLI's process ended at {self.after('cli_ended'):.1f} s"
        return f"{said}; the CLI's process still runs"


def told() -> list[state.Event]:
    return [e for e in state.list_events(SESSION) if e.kind == state.ENDED]


def ended_by(
    repo: Path,
    provider: str,
    slow_hooks: SlowHooks,
    marks: PluginMarks,
    record_property,
    chain: list[str],
    command: str | None = None,
) -> list[state.Event]:
    """The agent ended by typing `command`, or by killing its tmux server without one, and
    watched until the last step of `chain` and the CLI's end came, or DISPOSE_WAIT + LATE_WAIT
    s: LADO's `ended` events. Fails when the last step of `chain` did not come within
    DISPOSE_WAIT, with the verdict; the timings are printed and recorded."""
    family_session(repo, provider)
    watch = EndWatch(slow_hooks, marks)
    if command:
        tmux.send_text(SESSION, "supervisor", command)
    else:
        tmux.kill_server()
    verdict = "unfinished"
    try:
        checked = False
        # Past the awaited step, until the CLI's end too: its time is the data a deadline needs.
        awaited, deadline = {chain[-1], "cli_ended"}, watch.ended + DISPOSE_WAIT + LATE_WAIT
        while not awaited <= watch.seen.keys() and time.time() < deadline:
            watch.look()
            if command and not checked and time.time() >= watch.ended + RESEND_AFTER:
                # The Enter that tmux.send_text sends after the text can be lost: OpenCode's
                # window kept /exit in its input (CI, 2026-12-08). Once, on that sight only.
                checked = True
                if "cli_ended" not in watch.seen and unsent(command):
                    print(f"second Enter: {command} was still unsent after {RESEND_AFTER} s")
                    tmux.run("send-keys", "-t", f"={SESSION}:=supervisor", "Enter")
                    watch.second_enter = True
            time.sleep(0.05)
        watch.look()
        verdict = watch.verdict(chain, command)
    finally:
        timings = {"provider": provider, **watch.timings(), "verdict": verdict or "ok"}
        record_property("dispose_timings", json.dumps(timings))
        print(f"{provider}: seconds after the end: {json.dumps(timings)}")
        print(f"LADO: {[(e.kind, e.detail) for e in state.list_events(SESSION)]}")
        print(f"hook marks:\n{slow_hooks.log.read_text() if slow_hooks.log.exists() else ''}")
        print(f"plugin marks:\n{marks.log.read_text() if marks.log.exists() else ''}")
    if verdict:
        pytest.fail(f"{provider}: {verdict}\n{agent_helpers.diagnostics(SESSION)}")
    return told()


@pytest.mark.parametrize("smoke_provider", ["kilo", "opencode"], indirect=True)
def test_a_cli_of_lado_s_plugin_runs_its_dispose_at_its_own_exit(
    smoke_repo, smoke_provider, fake_endpoint, slow_hooks, traced_plugin, record_property
):
    """Its dispose runs, and LADO's hook in it tells LADO that the agent ended."""
    chain = list(STEPS)
    args = (smoke_repo, smoke_provider, slow_hooks, traced_plugin, record_property, chain)
    told = ended_by(*args, command="/exit")
    assert slow_hooks.times("end", "dispose")
    assert [e.detail for e in told] == ["its CLI exited"]


@pytest.mark.parametrize("smoke_provider", ["kilo", "opencode"], indirect=True)
def test_a_cli_of_lado_s_plugin_starts_its_dispose_when_its_tmux_server_is_killed(
    smoke_repo, smoke_provider, fake_endpoint, slow_hooks, traced_plugin, record_property
):
    """As `lado stop` ends an agent: its dispose starts, but LADO's hook in it may die with the
    CLI before it reaches LADO (Kilo 7.8.8 on CI's Linux runner, 2026-12-02), so the test does
    not ask for LADO's record."""
    chain = ["cli_ended", "dispose_called", "hook_started"]
    ended_by(smoke_repo, smoke_provider, slow_hooks, traced_plugin, record_property, chain)
