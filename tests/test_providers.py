import dataclasses
import importlib
import inspect
import json
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import agent_helpers
import pytest
from agent_helpers import OLD_MODE, OLD_MODE_VARIABLE

from lado import (
    agent_client,
    agent_env,
    agent_queue,
    agent_token,
    hooks,
    interpreter,
    providers,
    runtime,
    state,
    tmux,
)
from lado.providers import Event, base, opencode_family
from lado.providers import claude as claude_provider
from lado.server import agent_socket

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

# The OpenCode family (lado.providers.opencode_family) and the variable its config goes in.
FAMILY = {"kilo": "KILO_CONFIG_CONTENT", "opencode": "OPENCODE_CONFIG_CONTENT"}


def test_the_cli_takes_the_turn_end_hook_output_once_printed_for_claude_and_codex_only():
    taken = {n: providers.get(n).capabilities.output_taken_when_printed for n in providers.names()}
    assert taken == {"claude": True, "codex": True, "kilo": False, "opencode": False}


@pytest.mark.parametrize("name", providers.names())
def test_every_hook_event_of_every_provider_has_a_class(name):
    provider = providers.get(name)
    classes = {providers.NEEDS_ANSWER, providers.NOTIFICATION}
    assert all(providers.event_class(provider, n) in classes for n in provider.events)
    # A refinement names only a native event of its own provider.
    assert set(provider.event_classes) <= set(provider.events)
    assert set(provider.event_classes.values()) <= classes


def test_every_neutral_event_has_a_default_class():
    mapped = {n for name in providers.names() for n in providers.get(name).events.values()}
    # Only a payload gives these two (Claude Code's /clear and /resume), never an EVENTS entry;
    # the integration tests' fake agent reports them as native events and takes their default.
    neutral = mapped | {providers.CONVERSATION_START, providers.CONVERSATION_END}
    assert neutral <= set(base.EVENT_CLASSES)
    assert set(base.EVENT_CLASSES.values()) <= {providers.NEEDS_ANSWER, providers.NOTIFICATION}


@pytest.mark.parametrize(
    ("name", "native", "expected"),
    [
        ("claude", "Stop", providers.NEEDS_ANSWER),
        ("claude", "StopFailure", providers.NOTIFICATION),
        ("claude", "PostToolUse", providers.NOTIFICATION),
        ("claude", "SessionStart", providers.NEEDS_ANSWER),
        # A read-only agent's turn start: the CLI waits while LADO takes the git snapshot.
        ("claude", "UserPromptSubmit", providers.NEEDS_ANSWER),
        ("codex", "Stop", providers.NEEDS_ANSWER),
        ("codex", "Interrupt", providers.NOTIFICATION),
        # LADO prints nothing and holds nothing there: Codex waits for its MCP server itself.
        ("codex", "SessionStart", providers.NOTIFICATION),
        ("codex", "UserPromptSubmit", providers.NEEDS_ANSWER),
        *(
            (family, native, expected)
            for family in FAMILY
            for native, expected in [
                ("session.idle", providers.NEEDS_ANSWER),
                ("tui.ready", providers.NOTIFICATION),
                ("tui.silent", providers.NOTIFICATION),
                ("chat.message", providers.NEEDS_ANSWER),
                ("permission.asked", providers.NOTIFICATION),
            ]
        ),
    ],
)
def test_event_class_of_a_native_event(name, native, expected):
    assert providers.event_class(providers.get(name), native) == expected


def hook_event_table(title: str) -> dict[str, tuple[str, str]]:
    """The rows of the table of docs/design/agents.md's "Hook events by CLI" whose heading
    holds `title`: {native event: (neutral event, class)}, the backticks stripped."""
    text = (Path(__file__).parents[1] / "docs/design/agents.md").read_text()
    section = text.split("\n## Hook events by CLI\n", 1)[1].split("\n## ", 1)[0]
    table = next(part for part in section.split("\n### ") if title in part.split("\n", 1)[0])
    rows = [line for line in table.splitlines() if line.startswith("|")][2:]
    cells = [[cell.strip().strip("`") for cell in row.strip("|").split("|")] for row in rows]
    return {native: (neutral, kind) for native, neutral, kind, *_ in cells}


@pytest.mark.parametrize("name", providers.names())
def test_the_hook_event_table_of_each_cli_matches_the_code(name):
    provider = providers.get(name)
    code = {n: (e, providers.event_class(provider, n)) for n, e in provider.events.items()}
    assert hook_event_table(provider.title) == code, provider.title


def test_event_class_refuses_an_event_the_provider_does_not_have():
    with pytest.raises(ValueError, match="claude.*NoSuchEvent"):
        providers.event_class(providers.get("claude"), "NoSuchEvent")


@pytest.mark.parametrize(
    ("native", "payload", "expected"),
    [
        ("SessionStart", {"source": "startup"}, Event(providers.SESSION_START)),
        ("UserPromptSubmit", {"prompt": "hi"}, Event(providers.PROMPT_SUBMIT, "hi")),
        ("Stop", {}, Event(providers.TURN_END)),
        ("Stop", {"stop_hook_active": False}, Event(providers.TURN_END)),
        # The turn went on from what the previous Stop hook printed.
        ("Stop", {"stop_hook_active": True}, Event(providers.TURN_END, continued=True)),
        ("SessionEnd", {}, Event(providers.SESSION_END)),
        ("SessionEnd", {"reason": "prompt_input_exit"}, Event(providers.SESSION_END)),
        ("SessionEnd", {"reason": "other"}, Event(providers.SESSION_END)),
        # /clear and /resume end the conversation, and the process goes on with another one
        ("SessionEnd", {"reason": "clear"}, Event(providers.CONVERSATION_END)),
        ("SessionEnd", {"reason": "resume"}, Event(providers.CONVERSATION_END)),
        ("SessionStart", {"source": "clear"}, Event(providers.CONVERSATION_START)),
        ("SessionStart", {"source": "resume"}, Event(providers.CONVERSATION_START)),
        ("SessionStart", {"source": "compact"}, Event(providers.SESSION_START)),
        # The keyed hooks below say it, sooner: a notification about a dialog is none.
        ("Notification", {"notification_type": "permission_prompt"}, None),
        ("Notification", {"message": "Claude needs your permission"}, None),
        ("Notification", {"notification_type": "elicitation_dialog"}, None),
        ("Notification", {"notification_type": "idle_prompt"}, None),
        ("PreToolUse", {"tool_name": "AskUserQuestion", "tool_use_id": "t1"}, None),
    ],
)
def test_claude_maps_native_events(native, payload, expected):
    assert (
        providers.get("claude").parse_event(
            native, json.dumps(payload), base.HookLaunch.environment()
        )
        == expected
    )


@pytest.mark.parametrize(
    ("chosen", "reported", "same"),
    [
        ("opus", "claude-opus-5-5", True),
        ("opus", "claude-opus-5-5[1m]", True),
        ("opus[1m]", "claude-opus-5-5[1m]", True),
        ("sonnet", "claude-sonnet-5-5", True),
        ("opus", "claude-sonnet-5-5", False),
        ("best", "claude-fable-5-1", True),  # names no family: any of Claude's models
        ("opusplan", "claude-sonnet-5-5", True),
        ("best", "gpt-5.5", False),
        ("claude-opus-5-5", "claude-opus-5-6", False),  # a full name is no alias
        ("claude-opus-5-5", "claude-opus-5-5", True),
    ],
)
def test_claude_knows_its_aliases_full_names(chosen, reported, same):
    assert providers.get("claude").same_model(chosen, reported) is same


def test_a_provider_s_same_model_is_equality_by_default():
    codex = providers.get("codex")
    assert codex.same_model("gpt-5.5", "gpt-5.5")
    assert not codex.same_model("gpt-5.5", "gpt-5.5-mini")


def test_a_claude_session_start_keeps_the_alias_s_source(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    state.set_model("s", "supervisor", state.Choice("opus", state.SESSION), None)
    claude = providers.get("claude")
    event = claude.parse_event(
        "SessionStart", json.dumps({"model": "claude-opus-5-5"}), base.HookLaunch.environment()
    )
    hooks.handle(claude, event, "s", "supervisor")
    agent = state.get_agent("s", "supervisor")
    assert (agent.model, agent.model_source) == ("claude-opus-5-5", "session")


@pytest.mark.parametrize(
    ("payload", "error"),
    [
        ({"error": "server_error"}, "server_error"),
        (
            {"error": "rate_limit", "error_details": "429 Too Many Requests\nretry later"},
            "rate_limit: 429 Too Many Requests",
        ),
        ({"error": "unknown", "error_details": "x" * 300}, "unknown: " + "x" * 150 + "…"),
        ({}, "unknown"),
    ],
)
def test_claude_stop_failure_is_a_turn_end_on_an_error_whose_output_goes_nowhere(payload, error):
    """Claude Code runs StopFailure instead of Stop when an API error ended the turn, and
    ignores what the hook prints (2.1.291, read in its binary)."""
    event = providers.get("claude").parse_event(
        "StopFailure", json.dumps(payload), base.HookLaunch.environment()
    )
    assert event.kind == providers.TURN_END
    assert (event.error, event.output_ignored) == (error, True)


QUOTA = "API Error: Request rejected (429) · You exceeded your current quota"


def _stop_failure(error, message):
    payload = {"error": error, "last_assistant_message": message}
    return providers.get("claude").parse_event(
        "StopFailure", json.dumps(payload), base.HookLaunch.environment()
    )


@pytest.mark.parametrize(
    ("error", "message", "line", "details"),
    [
        (
            "rate_limit",
            QUOTA,
            "the model provider limits requests, or the quota is spent (429): "
            "You exceeded your current quota",
            "You exceeded your current quota",
        ),
        (
            "unknown",
            "API Error: 402 Insufficient credits",
            "the model provider asks for payment (402): Insufficient credits",
            "Insufficient credits",
        ),
        (
            "authentication_failed",
            "Failed to authenticate. API Error: 401 Invalid token\nsee the console",
            "the model provider refused the key (401): Invalid token",
            "Invalid token\nsee the console",
        ),
        (
            "authentication_failed",
            "API Error: 403 forbidden",
            "the model provider refused access (403): forbidden",
            "forbidden",
        ),
    ],
)
def test_a_claude_agent_on_a_server_reads_a_refusal_in_lado_s_words(
    monkeypatch, error, message, line, details
):
    monkeypatch.setenv(base.MODEL_SERVER, "aaaa1111")
    event = _stop_failure(error, message)
    assert (event.error, event.details, event.transient) == (line, details, False)
    assert event.output_ignored


@pytest.mark.parametrize(
    ("error", "message", "line", "details"),
    [
        (
            "unknown",
            "API Error: 400 invalid api key secret",
            "the model provider refused the key (400): invalid api key secret",
            "invalid api key secret",
        ),
        (
            "unknown",
            "API Error: 400 Invalid request",
            "the model provider refused the request (400): Invalid request",
            "Invalid request",
        ),
        (
            "unknown",
            "API Error: 422 Bad field",
            "the model provider refused the request (422): Bad field",
            "Bad field",
        ),
        (
            "unknown",
            'API Error: 400 {"type": "exceed_context_size_error"}',
            "ContextOverflowError: the model's context is too small for the agent's request",
            '{"type": "exceed_context_size_error"}',
        ),
    ],
)
def test_any_other_4xx_on_a_server_is_no_temporary_error_of_claude(
    monkeypatch, error, message, line, details
):
    monkeypatch.setenv(base.MODEL_SERVER, "aaaa1111")
    event = _stop_failure(error, message)
    assert (event.error, event.details, event.transient) == (line, details, False)


NO_SUCH_MODEL = (
    "There's an issue with the selected model (qwen). It may not exist or you may not have access "
    "to it. Run --model to pick a different model."
)
TOO_LARGE = (
    'request_too_large: 413 {"type":"error","error":{"type":"some_error","message":"Too much"}}'
)


def test_a_404_on_a_server_has_its_status_and_the_cli_s_words(monkeypatch):
    """Claude Code 2.1.295 hands the hook no text of the server here: its own stands instead."""
    monkeypatch.setenv(base.MODEL_SERVER, "aaaa1111")
    event = _stop_failure("model_not_found", NO_SUCH_MODEL)
    assert event.error.startswith(
        "the model provider refused the request (404): There's an issue with the selected model "
        "(qwen)."
    )
    assert (event.details, event.transient) == (NO_SUCH_MODEL, False)


def test_a_413_on_a_server_is_read_from_the_error_s_details(monkeypatch):
    monkeypatch.setenv(base.MODEL_SERVER, "aaaa1111")
    monkeypatch.setenv(f"{base.KEY_VARIABLE}AAAA1111", "Too much")
    payload = {
        "error": "invalid_request",
        "error_details": TOO_LARGE,
        "last_assistant_message": "Request too large (max 32MB). Accumulated images.",
    }
    event = providers.get("claude").parse_event(
        "StopFailure", json.dumps(payload), base.HookLaunch.environment()
    )
    assert event.error.startswith("the model provider refused the request (413): {")
    assert "***" in event.details and "Too much" not in event.error + event.details
    assert not event.transient


def test_a_408_on_a_server_stays_temporary(monkeypatch):
    monkeypatch.setenv(base.MODEL_SERVER, "aaaa1111")
    event = _stop_failure("unknown", "API Error: 408 Request Timeout")
    assert (event.error, event.transient) == ("unknown", True)


@pytest.mark.parametrize(
    "message", ["The stream broke", "API Error: 500 Internal Server Error", "", None]
)
def test_a_claude_agent_s_other_failure_on_a_server_stays_temporary(monkeypatch, message):
    monkeypatch.setenv(base.MODEL_SERVER, "aaaa1111")
    event = _stop_failure("server_error", message)
    assert (event.error, event.details, event.transient) == ("server_error", "", True)


def test_a_claude_agent_s_refusal_holds_no_key(monkeypatch):
    monkeypatch.setenv(base.MODEL_SERVER, "aaaa1111")
    monkeypatch.setenv(f"{base.KEY_VARIABLE}AAAA1111", "sk-canary-0123456789")
    event = _stop_failure("authentication_failed", "API Error: 401 bad key sk-canary-0123456789")
    assert event.error == "the model provider refused the key (401): bad key ***"
    assert event.details == "bad key ***"


def test_a_claude_agent_s_error_details_hold_no_key(monkeypatch):
    monkeypatch.setenv(f"{base.KEY_VARIABLE}AAAA1111", "sk-canary-0123456789")
    payload = {"error": "unknown", "error_details": "sent sk-canary-0123456789"}
    event = providers.get("claude").parse_event(
        "StopFailure", json.dumps(payload), base.HookLaunch.environment()
    )
    assert event.error == "unknown: sent ***"


def test_without_keys_takes_every_server_s_key_out_the_longest_first(monkeypatch):
    monkeypatch.setenv(f"{base.KEY_VARIABLE}A", "abc")
    monkeypatch.setenv(f"{base.KEY_VARIABLE}B", "abcdef")
    monkeypatch.setenv(f"{base.KEY_VARIABLE}C", "")
    monkeypatch.setenv("SOME_OTHER", "plain")
    keys = base.HookLaunch.environment().keys()
    assert base.without_keys("abcdef abc plain", keys) == "*** *** plain"


def test_without_keys_reads_no_environment(monkeypatch):
    monkeypatch.setenv(f"{base.KEY_VARIABLE}A", "abc")
    assert base.without_keys("abc xyz", ["xyz"]) == "abc ***"


# The launch's data of a hook event (base.HookLaunch): in `lado server` the process has neither
# LADO_MODEL_SERVER nor a LADO_MODEL_KEY_*, and the server half reads them from LADO's records.

CANARY = "sk-canary-launch-0123456789"


def _no_launch_environment(monkeypatch):
    for name in list(os.environ):
        if name == base.MODEL_SERVER or name.startswith(base.KEY_VARIABLE):
            monkeypatch.delenv(name)


def test_a_402_of_claude_on_the_launch_s_server_is_a_refusal_without_the_variable(monkeypatch):
    _no_launch_environment(monkeypatch)
    payload = {"error": "unknown", "last_assistant_message": "API Error: 402 Insufficient credits"}
    launch = base.HookLaunch("aaaa1111", lambda: ())
    event = providers.get("claude").parse_event("StopFailure", json.dumps(payload), launch)
    assert (event.error, event.transient) == (
        "the model provider asks for payment (402): Insufficient credits",
        False,
    )


def test_claude_on_no_server_of_its_launch_keeps_the_kind(monkeypatch):
    monkeypatch.setenv(base.MODEL_SERVER, "aaaa1111")  # the process's, not the launch's
    payload = {"error": "unknown", "last_assistant_message": "API Error: 402 Insufficient credits"}
    launch = base.HookLaunch(None, lambda: ())
    event = providers.get("claude").parse_event("StopFailure", json.dumps(payload), launch)
    assert (event.error, event.transient) == ("unknown", True)  # temporary, as on a login


def test_claude_takes_the_launch_s_keys_out_of_its_refusal_and_details(monkeypatch):
    _no_launch_environment(monkeypatch)
    launch = base.HookLaunch("aaaa1111", lambda: (CANARY,))
    payload = {
        "error": "authentication_failed",
        "last_assistant_message": f"API Error: 401 bad key {CANARY}",
    }
    event = providers.get("claude").parse_event("StopFailure", json.dumps(payload), launch)
    assert (event.error, event.details) == (
        "the model provider refused the key (401): bad key ***",
        "bad key ***",
    )
    payload = {"error": "unknown", "error_details": f"sent {CANARY}"}
    off_server = base.HookLaunch(None, lambda: (CANARY,))
    event = providers.get("claude").parse_event("StopFailure", json.dumps(payload), off_server)
    assert event.error == "unknown: sent ***"


@pytest.mark.parametrize("provider", list(FAMILY))
def test_the_family_takes_the_launch_s_keys_out_of_an_error(provider, monkeypatch):
    _no_launch_environment(monkeypatch)
    launch = base.HookLaunch(None, lambda: (CANARY,))
    error = {"name": "APIError", "status": 401, "message": f"Incorrect API key {CANARY}"}
    payload = json.dumps({"error": error})
    event = providers.get(provider).parse_event("session.idle", payload, launch)
    assert CANARY not in event.error + event.details
    assert event.details == "Incorrect API key ***"


def test_the_launch_s_keys_are_read_only_for_an_error(monkeypatch):
    def keys():
        raise AssertionError("a key read for an event with no error")

    launch = base.HookLaunch("aaaa1111", keys)
    assert providers.get("claude").parse_event("Stop", "{}", launch) is not None
    assert providers.get("kilo").parse_event("session.idle", "{}", launch) is not None


def test_in_the_agent_s_process_the_launch_is_its_environment(monkeypatch):
    _no_launch_environment(monkeypatch)
    monkeypatch.setenv(base.MODEL_SERVER, "aaaa1111")
    monkeypatch.setenv(f"{base.KEY_VARIABLE}AAAA1111", "abc")
    launch = base.HookLaunch.environment()
    assert launch.server == "aaaa1111"
    # A key changed under the running agent: read at the call, as before.
    monkeypatch.setenv(f"{base.KEY_VARIABLE}AAAA1111", "abcdef")
    assert list(launch.keys()) == ["abcdef"]


SUBAGENT = {"id": "a1", "type": "subagent", "status": "running", "agent_type": "general-purpose"}
SHELL = {"id": "b1", "type": "shell", "status": "running", "command": "sleep 60"}


@pytest.mark.parametrize("native", ["Stop", "StopFailure"])
@pytest.mark.parametrize(
    ("tasks", "background"),
    [
        ([SUBAGENT], True),
        ([SHELL], True),
        ([{**SHELL, "status": "completed"}, {**SUBAGENT, "status": "pending"}], True),
        ([{**SHELL, "status": "completed"}, {**SUBAGENT, "status": "failed"}], False),
        ([], False),
        (None, False),  # no list at all
    ],
)
def test_claude_says_whether_background_work_runs_after_the_turn(native, tasks, background):
    """Every Stop lists the session's background tasks (2.1.295): a running or pending one
    is work that goes on after the turn."""
    payload = {} if tasks is None else {"background_tasks": tasks}
    event = providers.get("claude").parse_event(
        native, json.dumps(payload), base.HookLaunch.environment()
    )
    assert event.kind == providers.TURN_END
    assert event.background is background


# What Claude Code 2.1.289 gives its hooks (checked by hand, trimmed): PermissionRequest comes
# before a dialog, for a question too, and has no tool_use_id; a question's answer adds to
# its input; an elicitation and its result name only the MCP server.
BASH = {"tool_name": "Bash", "tool_input": {"command": "touch b.txt", "description": "Create b"}}
QUESTIONS = [{"question": "Red or blue?", "header": "Color", "options": [], "multiSelect": False}]
ASK = {"tool_name": "AskUserQuestion", "tool_input": {"questions": QUESTIONS}}
ANSWERED = {**ASK, "tool_input": {"questions": QUESTIONS, "answers": {"Red or blue?": "Blue"}}}


def _claude_event(native, payload):
    return providers.get("claude").parse_event(
        native, json.dumps(payload), base.HookLaunch.environment()
    )


def _paired(asked, answered):
    waiting, resumed = _claude_event(*asked), _claude_event(*answered)
    assert (waiting.kind, resumed.kind) == (providers.WAITING, providers.RESUMED)
    assert waiting.key
    return waiting.key == resumed.key


def test_claude_pairs_a_dialog_with_its_answer():
    used = {**BASH, "tool_use_id": "toolu_1", "tool_response": {"stdout": ""}}
    assert _paired(("PermissionRequest", BASH), ("PostToolUse", used))
    assert _paired(("PermissionRequest", BASH), ("PostToolUseFailure", {**used, "error": "x"}))
    assert _paired(("PermissionRequest", ASK), ("PostToolUse", {**ANSWERED, "tool_use_id": "t"}))
    elicitation = {"mcp_server_name": "probe", "message": "Which color?", "mode": "form"}
    result = {"mcp_server_name": "probe", "mode": "form", "action": "accept"}
    assert _paired(("Elicitation", elicitation), ("ElicitationResult", result))


def test_claude_tells_another_tool_call_from_the_one_asked_about():
    # A subagent's tool, or the next tool after a refusal, while the dialog is open.
    other = {"tool_name": "Bash", "tool_input": {"command": "echo skipped"}, "agent_id": "a1"}
    assert not _paired(("PermissionRequest", BASH), ("PostToolUse", other))
    read = {"tool_name": "Read", "tool_input": BASH["tool_input"]}
    assert not _paired(("PermissionRequest", BASH), ("PostToolUse", read))
    assert not _paired(("PermissionRequest", ASK), ("PostToolUse", BASH))
    elicitation = {"mcp_server_name": "probe"}
    assert not _paired(
        ("Elicitation", elicitation), ("ElicitationResult", {"mcp_server_name": "x"})
    )


def test_claude_hooks_leave_the_human_s_answer_to_the_human(repo, fake_tmux):
    """The hooks that see a dialog print nothing: any output could decide it."""
    runtime.start_session(str(repo), "s", None, provider="claude")
    claude = providers.get("claude")
    for native, payload in [
        ("PermissionRequest", BASH),
        ("Elicitation", {"mcp_server_name": "probe"}),
        ("ElicitationResult", {"mcp_server_name": "probe", "action": "accept"}),
        ("PostToolUse", BASH),
    ]:
        neutral = claude.parse_event(native, json.dumps(payload), base.HookLaunch.environment())
        assert hooks.handle(claude, neutral, "s", "supervisor") is None


def _claude_settings_file(repo, mode=None):
    sess = state.Session("s", str(repo), mode, provider="claude")
    agent = state.Agent(
        "s", "w1", "worker", str(repo), None, None, state.STARTING, provider="claude"
    )
    spec = providers.AgentSpec("the role", mcp={"lado": base.mcp_server(agent)})
    cmd = agent_helpers.provider_launch(providers.get("claude"), agent, sess, spec).argv
    return json.loads(open(cmd[cmd.index("--settings") + 1]).read())


def _claude_settings(repo, mode=None):
    return _claude_settings_file(repo, mode)["hooks"]


@pytest.mark.parametrize("mode", [None, *providers.get("claude").permission_modes])
def test_claude_settings_skip_the_bypass_warning_only_in_bypass(repo, mode):
    """Two screens Claude Code shows before the first hook (LAD-163), answered by the
    agent's own settings: a repository's .mcp.json servers, always; bypass mode's
    warning, only in that mode."""
    settings = _claude_settings_file(repo, mode)
    assert settings["enableAllProjectMcpServers"] is True
    assert settings.get("skipDangerousModePermissionPrompt") is (
        True if mode == "bypassPermissions" else None
    )


@pytest.mark.parametrize("mode", [None, *providers.get("claude").permission_modes])
def test_claude_reports_dialogs_at_once_and_their_answers_without_holding_tools(repo, mode):
    hooks_ = _claude_settings(repo, mode)
    # A dialog is reported before it shows, in every mode: Claude Code asks this hook only
    # when it shows one (also for a question with bypassPermissions, never for a refusal
    # with dontAsk).
    for native in ("PermissionRequest", "Elicitation"):
        [asked] = hooks_[native]
        assert "matcher" not in asked and "async" not in asked["hooks"][0]
    # Every tool call ends with one of these: they must not hold up the next.
    for native in ("PostToolUse", "PostToolUseFailure", "ElicitationResult"):
        [answered] = hooks_[native]
        assert "matcher" not in answered
        assert answered["hooks"][0]["async"] is True
        assert shlex.split(answered["hooks"][0]["command"])[4] == native
    assert "Notification" not in hooks_ and "PreToolUse" not in hooks_


def test_providers_that_report_a_wait_report_its_end():
    """A wait no event ends keeps the agent waiting until its turn ends."""
    for name in providers.names():
        provider = providers.get(name)
        # Each provider's module, or the module of the base it shares, maps its native
        # events in EVENTS.
        modules = [importlib.import_module(c.__module__) for c in type(provider).__mro__]
        events = next(m.EVENTS for m in modules if hasattr(m, "EVENTS"))
        mapped = set(events.values())
        if providers.WAITING in mapped:
            assert providers.RESUMED in mapped, name


# Claude Code's trust of a folder: projects[<folder>].hasTrustDialogAccepted in its global
# config, $CLAUDE_CONFIG_DIR/.claude.json or ~/.claude.json (2.1.291, read in its binary).
@pytest.fixture
def claude_home(tmp_path, cli_logins):
    """The agent's environment with an empty home for Claude Code, not logged in (its first
    run is the tests' below), and a writer of its config: trust(*folders) or raw(text)."""
    cli_logins.logged_out()
    home = tmp_path / "home"
    home.mkdir()
    env = {"HOME": str(home)}

    class Config:
        path = home / ".claude.json"

        def trust(self, *folders, path=None):
            projects = {str(f): {"hasTrustDialogAccepted": True} for f in folders}
            self.raw(json.dumps({"numStartups": 3, "projects": projects}), path)

        def raw(self, text, path=None):
            (path or self.path).write_text(text)

    return env, Config()


def _blocker(cwd, env):
    return providers.get("claude").first_hook_blocker(str(cwd), env)


def _recorded(repo, config_path):
    return base.Blocker(notes=(f"LADO recorded Claude Code's trust in {repo} in {config_path}",))


def _fallback(repo, why):
    return (
        f"Claude Code asks whether to trust {repo}: LADO could not record the trust ({why}); "
        'in its terminal choose "Yes, I trust this folder" (Enter alone answers "No, exit" '
        "and closes the agent)"
    )


def _config(path):
    return json.loads(path.read_text())


def test_claude_records_its_trust_in_a_repo_it_does_not_trust(repo, claude_home):
    env, config = claude_home
    other = {"/elsewhere": {"hasTrustDialogAccepted": True, "allowedTools": ["Bash"]}}
    config.raw(json.dumps({"numStartups": 3, "oauthAccount": {"a": 1}, "projects": other}))
    assert _blocker(repo, env) == _recorded(repo, config.path)
    assert _config(config.path) == {
        "numStartups": 3,
        "oauthAccount": {"a": 1},
        "projects": {**other, str(repo.resolve()): {"hasTrustDialogAccepted": True}},
    }
    assert config.path.read_text().startswith('{\n  "numStartups": 3,')  # indent 2
    assert _blocker(repo, env) == base.Blocker()  # trusted now


def test_claude_config_is_made_with_the_trust_alone(repo, claude_home):
    env, config = claude_home  # no config at all: Claude Code trusts nothing yet
    assert _blocker(repo, env) == _recorded(repo, config.path)
    assert _config(config.path) == {"projects": {str(repo): {"hasTrustDialogAccepted": True}}}
    assert config.path.stat().st_mode & 0o777 == 0o600
    assert sorted(p.name for p in config.path.parent.iterdir()) == [".claude.json"]


def test_claude_does_not_block_in_the_repo_it_trusts(repo, claude_home):
    env, config = claude_home
    config.trust(repo)
    before = (config.path.read_bytes(), config.path.stat().st_mtime_ns)
    assert _blocker(repo, env) == base.Blocker()
    assert (config.path.read_bytes(), config.path.stat().st_mtime_ns) == before


def test_claude_trust_entry_it_made_earlier_keeps_its_keys(repo, claude_home):
    env, config = claude_home
    entry = {"hasTrustDialogAccepted": False, "allowedTools": [], "x": 1}
    config.raw(json.dumps({"projects": {str(repo): entry}}))
    assert _blocker(repo, env) == _recorded(repo, config.path)
    assert _config(config.path)["projects"][str(repo)] == {**entry, "hasTrustDialogAccepted": True}


def test_claude_trust_is_kept_by_the_real_path(repo, tmp_path, claude_home):
    env, config = claude_home
    link = tmp_path / "link"
    link.symlink_to(repo)
    config.trust(repo.resolve())
    assert _blocker(link, env) == base.Blocker()
    config.trust(link)  # a path through a link is no key of Claude Code's
    assert _blocker(link, env) == _recorded(repo.resolve(), config.path)
    assert _config(config.path)["projects"][str(repo.resolve())]["hasTrustDialogAccepted"]


def test_claude_trusts_a_worktree_by_its_main_repo(repo, tmp_path, claude_home):
    env, config = claude_home
    worktree = repo / ".lado" / "worktrees" / "s" / "w1"
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "-b", "w1", str(worktree)])
    config.trust(repo)
    assert _blocker(worktree, env) == base.Blocker()


def test_claude_records_a_worktrees_trust_for_its_main_repo(repo, claude_home):
    env, config = claude_home
    worktree = repo / ".lado" / "worktrees" / "s" / "w1"
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "-b", "w1", str(worktree)])
    assert _blocker(worktree, env) == _recorded(repo, config.path)
    assert list(_config(config.path)["projects"]) == [str(repo)]


def test_claude_config_symlink_is_written_through(repo, tmp_path, claude_home):
    env, config = claude_home
    target = tmp_path / "dotfiles" / "claude.json"
    target.parent.mkdir()
    target.write_text(json.dumps({"numStartups": 1}))
    target.chmod(0o600)
    config.path.symlink_to(target)
    assert _blocker(repo, env) == _recorded(repo, config.path)
    assert config.path.is_symlink() and config.path.resolve() == target
    assert _config(target)["projects"] == {str(repo): {"hasTrustDialogAccepted": True}}
    assert target.stat().st_mode & 0o777 == 0o600
    assert sorted(p.name for p in target.parent.iterdir()) == ["claude.json"]


def test_claude_config_keeps_its_mode(repo, claude_home):
    env, config = claude_home
    config.raw("{}")
    config.path.chmod(0o644)
    _blocker(repo, env)
    assert config.path.stat().st_mode & 0o777 == 0o644


@pytest.mark.parametrize("entry", ["x", None])
def test_claude_trust_entry_that_is_no_object_is_left_alone(repo, claude_home, entry):
    env, config = claude_home
    config.raw(json.dumps({"projects": {str(repo): entry}}))
    before = config.path.read_bytes()
    blocker = _blocker(repo, env)
    assert blocker.notes == () and blocker.warning is None
    assert blocker.reason.startswith(_fallback(repo, "").split("(")[0] + "(")
    assert str(config.path) in blocker.reason and "not a JSON object" in blocker.reason
    assert config.path.read_bytes() == before


def test_claude_trust_it_cannot_write_waits_with_why(repo, claude_home):
    env, config = claude_home
    config.raw(json.dumps({"numStartups": 3}))
    home = config.path.parent
    home.chmod(0o500)
    try:
        listing = sorted(p.name for p in home.iterdir())
        blocker = _blocker(repo, env)
        assert sorted(p.name for p in home.iterdir()) == listing
    finally:
        home.chmod(0o700)
    assert blocker.notes == ()
    assert blocker.reason.startswith(f"Claude Code asks whether to trust {repo}: LADO could not ")
    assert "Permission denied" in blocker.reason and str(home) in blocker.reason
    assert blocker.reason.endswith(_fallback(repo, "").split(")", 1)[1])


def test_claude_trust_write_that_fails_leaves_no_temporary_file(repo, claude_home, monkeypatch):
    env, config = claude_home
    config.raw(json.dumps({"numStartups": 3}))
    before = config.path.read_bytes()

    def fail(*args):
        raise OSError("disk full")

    monkeypatch.setattr("os.replace", fail)
    assert _blocker(repo, env).reason == _fallback(repo, "disk full")
    assert config.path.read_bytes() == before
    assert sorted(p.name for p in config.path.parent.iterdir()) == [".claude.json"]


def test_claude_trusts_a_folder_under_a_trusted_one_inside_the_repo(repo, claude_home):
    env, config = claude_home
    deep = repo / "sub" / "deeper"
    deep.mkdir(parents=True)
    config.trust(repo / "sub")
    assert _blocker(deep, env) == base.Blocker()


def test_claude_trust_above_the_repo_does_not_cover_it(repo, claude_home):
    env, config = claude_home
    config.trust(repo.parent, "/")
    assert _blocker(repo, env) == _recorded(repo, config.path)


def test_claude_trust_is_read_from_the_agents_claude_config_dir(repo, tmp_path, claude_home):
    env, config = claude_home
    own = tmp_path / "own-claude-config"
    own.mkdir()
    config.trust(repo, path=own / ".claude.json")
    assert _blocker(repo, {**env, "CLAUDE_CONFIG_DIR": str(own)}) == base.Blocker()


def test_claude_trust_is_recorded_in_the_agents_claude_config_dir(repo, tmp_path, claude_home):
    env, config = claude_home
    config.raw("{}")  # in the home, which CLAUDE_CONFIG_DIR replaces
    own = tmp_path / "own-claude-config"
    own.mkdir()
    env = {**env, "CLAUDE_CONFIG_DIR": str(own)}
    assert _blocker(repo, env) == _recorded(repo, own / ".claude.json")
    assert _blocker(repo, env) == base.Blocker()
    assert config.path.read_text() == "{}"


def test_claude_older_config_file_wins(repo, claude_home):
    env, config = claude_home
    config.trust(repo)
    older = Path(env["HOME"]) / ".claude" / ".config.json"
    older.parent.mkdir()
    config.raw("{}", path=older)
    assert _blocker(repo, env) == _recorded(repo, older)
    assert _config(older) == {"projects": {str(repo): {"hasTrustDialogAccepted": True}}}


@pytest.mark.parametrize(
    ("text", "error"),
    [
        ("{not json", "Expecting property name enclosed in double quotes"),
        ("[]", "not a JSON object"),
        ('{"projects": []}', "its projects are not a JSON object"),
    ],
)
def test_claude_config_it_cannot_read_is_a_warning(repo, claude_home, text, error):
    env, config = claude_home
    config.raw(text)
    blocker = _blocker(repo, env)
    assert blocker.reason is None and blocker.notes == ()
    assert blocker.warning.startswith(f"cannot tell whether Claude Code trusts {repo}: ")
    assert str(config.path) in blocker.warning and error in blocker.warning
    assert config.path.read_text() == text


def test_claude_reads_only_the_projects_of_its_config(repo, claude_home):
    env, config = claude_home
    # Other keys may hold anything; only projects is read, and only the trust written.
    config.raw(json.dumps({"oauthAccount": None, "projects": {str(repo): {"x": 1}}}))
    assert _blocker(repo, env).notes
    assert _config(config.path) == {
        "oauthAccount": None,
        "projects": {str(repo): {"x": 1, "hasTrustDialogAccepted": True}},
    }


# Claude Code's first run (2.1.295, checked by hand): the theme screen until
# hasCompletedOnboarding, and "Detected a custom API key" until the key's last 20
# characters are in customApiKeyResponses.approved.
KEY = "sk-ant-api03-" + "k" * 30 + "abcdefghijklmnopqrst"
TAIL = KEY[-20:]


def _onboarded(path):
    return f"LADO recorded Claude Code's first run in {path}"


def _approved(path):
    return f"LADO recorded the approval of ANTHROPIC_API_KEY in {path}"


def test_claude_fresh_config_with_a_login_gets_the_trust_then_the_first_run(
    repo, claude_home, cli_logins
):
    env, config = claude_home
    cli_logins.logged_in()
    assert _blocker(repo, env).notes == (
        _recorded(repo, config.path).notes[0],
        _onboarded(config.path),
    )
    assert _config(config.path) == {
        "projects": {str(repo): {"hasTrustDialogAccepted": True}},
        "hasCompletedOnboarding": True,
    }
    assert config.path.stat().st_mode & 0o777 == 0o600


def test_claude_approves_the_api_key_it_gives(repo, claude_home, cli_logins):
    env, config = claude_home
    keep = {"approved": ["x" * 20], "rejected": ["y" * 20]}
    config.raw(
        json.dumps(
            {
                "hasCompletedOnboarding": True,
                "customApiKeyResponses": keep,
                "projects": {str(repo): {"hasTrustDialogAccepted": True}},
            }
        )
    )
    cli_logins.logged_in("api_key")
    env = {**env, "ANTHROPIC_API_KEY": KEY}
    blocker = _blocker(repo, env)
    assert blocker == base.Blocker(notes=(_approved(config.path),))
    assert _config(config.path)["customApiKeyResponses"] == {
        "approved": ["x" * 20, TAIL],
        "rejected": ["y" * 20],
    }
    assert TAIL not in repr(blocker) and KEY[:10] not in repr(blocker)
    assert _blocker(repo, env) == base.Blocker()  # approved already


def test_claude_leaves_a_rejected_key_and_waits_with_why(repo, claude_home, cli_logins):
    env, config = claude_home
    text = json.dumps(
        {
            "hasCompletedOnboarding": True,
            "customApiKeyResponses": {"approved": [], "rejected": [TAIL]},
            "projects": {str(repo): {"hasTrustDialogAccepted": True}},
        }
    )
    config.raw(text)
    cli_logins.logged_in("api_key")
    blocker = _blocker(repo, {**env, "ANTHROPIC_API_KEY": KEY})
    assert config.path.read_text() == text
    assert blocker.notes == ()
    assert blocker.reason == (
        "Claude Code asks whether to use ANTHROPIC_API_KEY, which you rejected before (in "
        f"{config.path}): in its terminal choose to use it, or remove the key from "
        "customApiKeyResponses.rejected there"
    )
    assert TAIL not in blocker.reason


def test_claude_api_key_responses_that_are_no_object_are_a_warning(repo, claude_home, cli_logins):
    env, config = claude_home
    text = json.dumps(
        {
            "hasCompletedOnboarding": True,
            "customApiKeyResponses": [],
            "projects": {str(repo): {"hasTrustDialogAccepted": True}},
        }
    )
    config.raw(text)
    cli_logins.logged_in("api_key")
    blocker = _blocker(repo, {**env, "ANTHROPIC_API_KEY": KEY})
    assert config.path.read_text() == text
    assert blocker.reason is None and blocker.notes == ()
    assert "customApiKeyResponses" in blocker.warning and str(config.path) in blocker.warning


def test_other_providers_never_block_the_first_hook(repo):
    for name in ("kilo", "opencode"):
        assert providers.get(name).first_hook_blocker(str(repo), {}) == base.Blocker()


def test_lado_passes_its_workspace_on_to_each_agent(repo, lado_home, monkeypatch):
    # A supervisor's `lado mcp` starts sessions in a project and refuses ones inside
    # projects/ by the workspace: LADO's own, not the one its login shell may name or not.
    agent = state.Agent(
        "s", "supervisor", "supervisor", str(repo), None, None, state.STARTING, "kilo"
    )
    monkeypatch.delenv("LADO_REPOS", raising=False)
    assert "LADO_REPOS" not in base.agent_env(agent)
    monkeypatch.setenv("LADO_REPOS", "/srv/workspace")
    assert base.agent_env(agent)["LADO_REPOS"] == "/srv/workspace"
    assert base.mcp_server(agent).env["LADO_REPOS"] == "/srv/workspace"
    monkeypatch.setenv("LADO_REPOS", "")
    assert "LADO_REPOS" not in base.agent_env(agent)


def test_a_launch_for_a_session_in_the_server_takes_lado_s_settings_from_its_record(
    repo, lado_home, monkeypatch, tmp_path
):
    # lado server's own environment is nobody's: another folder, a workspace.
    agent = state.Agent("s", "w1", "developer", str(repo), None, None, state.STARTING, "kilo")
    monkeypatch.setenv(agent_env.ENV_DIR_VAR, "/server/vars")
    monkeypatch.setenv("LADO_REPOS", "/server/repos")
    monkeypatch.setenv(base.TEMP_PARENT_VAR, str(tmp_path / "server-tmp"))
    record = {
        agent_env.SOURCE_VAR: "shell",
        agent_env.ENV_DIR_VAR: "/session/vars",
        OLD_MODE_VARIABLE: OLD_MODE,  # an older LADO's record: read by no one
        base.TEMP_PARENT_VAR: str(tmp_path / "session-tmp"),
    }
    with agent_env.acting_for("s", record, None, "spawn_worker"):
        env = base.agent_env(agent)
        temp = base.temp_path(agent, {})
    assert env[agent_env.ENV_DIR_VAR] == "/session/vars"
    assert "LADO_REPOS" not in env and OLD_MODE_VARIABLE not in env
    assert env[agent_client.ADDRESS_VARIABLE] == str(
        agent_socket.socket_path(state.home(), os.getuid())
    )
    assert temp == tmp_path / "session-tmp" / f"lado-{os.getuid()}" / "s" / "w1"
    # The same launch outside the server: LADO's settings are the process's.
    env = base.agent_env(agent)
    assert (env[agent_env.ENV_DIR_VAR], env["LADO_REPOS"]) == ("/server/vars", "/server/repos")
    assert base.temp_path(agent, {}).is_relative_to(tmp_path / "server-tmp")


@pytest.mark.parametrize("variable", [None, OLD_MODE, "remote"])
def test_the_launch_gives_the_server_s_address_whatever_the_old_variable(
    lado_home, monkeypatch, variable
):
    if variable is not None:
        monkeypatch.setenv(OLD_MODE_VARIABLE, variable)
    address = str(agent_socket.socket_path(state.home(), os.getuid()))
    assert base.agent_api_env() == {agent_client.ADDRESS_VARIABLE: address}
    with agent_env.acting_for("s", {agent_env.SOURCE_VAR: "shell"}, None, "spawn_worker"):
        assert base.agent_api_env() == {agent_client.ADDRESS_VARIABLE: address}


def _temp(repo):
    """The temporary folder the launch helpers give the agent (AgentSpec.temp_dir)."""
    return repo.parent / "temp" / "w1"


def _kilo_launch(repo, permission_mode=None, read_only=False, temp=True):
    sess = state.Session("s", str(repo), permission_mode, "kilo")
    agent = state.Agent(
        "s", "w1", "worker", str(repo), None, None, state.STARTING, "kilo", instance="i1"
    )
    spec = providers.AgentSpec(
        "the role",
        mcp={"lado": base.mcp_server(agent)},
        read_only=read_only,
        temp_dir=_temp(repo) if temp else None,
    )
    launch = agent_helpers.provider_launch(providers.get("kilo"), agent, sess, spec)
    config = json.loads(launch.env["KILO_CONFIG_CONTENT"])
    return launch, config


def test_kilo_launch_writes_config_and_env(repo, lado_home):
    launch, config = _kilo_launch(repo)
    assert launch.argv == ["kilo"]
    assert launch.env["KILO_NO_DAEMON"] == "1"
    # The config goes in as text: a KILO_CONFIG file loses to the repo's own kilo.json, the
    # text wins (Kilo 7.8.3). The same text is in the agent's config folder to look at.
    assert "KILO_CONFIG" not in launch.env
    file = lado_home / "agents" / "s" / "w1" / "kilo.json"
    assert file.read_text() == launch.env["KILO_CONFIG_CONTENT"]
    [role] = config["instructions"]
    assert open(role).read() == "the role"
    mcp = config["mcp"]["lado"]
    assert mcp["type"] == "local"
    assert mcp["command"][-1] == "lado.mcp_stdio"
    assert mcp["environment"] == {
        "LADO_HOME": str(lado_home),
        "LADO_SESSION": "s",
        "LADO_AGENT": "w1",
        "LADO_TMUX_SOCKET": tmux.socket(),
        "LADO_INSTANCE": "i1",
        agent_client.ADDRESS_VARIABLE: str(agent_socket.socket_path(lado_home, os.getuid())),
        agent_queue.VARIABLE: str(base.queue_folder("s", "w1", "i1")),
    }
    [[plugin, options]] = config["plugin"]
    assert plugin == opencode_family.PLUGIN.as_uri()
    assert set(options["hooks"]) == set(opencode_family.EVENTS) - {opencode_family.TUI_READY}
    idle = options["hooks"]["session.idle"]
    assert idle[-9:-8] == ["session.idle"]
    assert idle[-8:-4] == ["--session", "s", "--agent", "w1"]
    assert idle[-2:] == ["--class", "needs_answer"]  # no --limit: the plugin waits
    assert config["permission"] == {
        "external_directory": {f"{lado_home}/**": "allow", f"{_temp(repo)}/**": "allow"}
    }


def test_kilo_agent_takes_no_snapshots(repo):
    # On a slow repo Kilo's snapshot setup asks the human whether to go on; the agent waits.
    _, config = _kilo_launch(repo)
    assert config["snapshot"] is False


@pytest.mark.parametrize(
    ("mode", "flags", "edit"),
    [
        (None, [], None),
        ("acceptEdits", [], None),
        ("default", [], "ask"),
        ("bypassPermissions", ["--auto"], None),
        ("plan", ["--agent", "plan"], None),
    ],
)
def test_kilo_permission_modes(repo, lado_home, mode, flags, edit):
    launch, config = _kilo_launch(repo, mode)
    assert launch.argv == ["kilo", *flags]
    assert config["permission"].get("edit") == edit
    # Its own temporary folder is no outside folder to ask about, in every mode (LAD-328).
    assert config["permission"]["external_directory"] == {
        f"{lado_home}/**": "allow",
        f"{_temp(repo)}/**": "allow",
    }
    # --auto announces every permission and approves it at once: not a wait for the human.
    hooks_ = config["plugin"][0][1]["hooks"]
    for event in ("permission.asked", "permission.replied"):
        assert (event in hooks_) == (mode != "bypassPermissions")
    for event in ("question.asked", "question.replied", "question.rejected"):
        assert event in hooks_  # --auto does not answer questions


@pytest.mark.parametrize("name", providers.names())
def test_every_mode_has_its_words_or_its_value(name):
    provider = providers.get(name)
    listed = provider.mode_words()
    assert [mode for mode, _ in listed] == list(provider.permission_modes)
    for mode, words in listed:
        assert words.title and words.summary
        if mode not in provider.permission_mode_words:
            assert words == base.ModeWords(mode, mode, "", False)
    assert set(provider.permission_mode_words) <= set(provider.permission_modes)
    for alias, mode in provider.permission_mode_aliases.items():
        assert alias not in provider.permission_modes and mode in provider.permission_modes


def test_a_modes_other_name_is_taken_as_its_mode():
    claude = providers.get("claude")
    assert claude.resolve_permission_mode("manual") == "default"
    assert claude.resolve_permission_mode("plan") == "plan"
    assert claude.resolve_permission_mode(None) is None
    claude.check_permission_mode("manual")  # taken
    with pytest.raises(ValueError, match=r"supported: default, acceptEdits, auto,"):
        claude.check_permission_mode("ask")
    assert providers.get("kilo").resolve_permission_mode("manual") == "manual"


def test_the_modes_words():
    claude = dict(providers.get("claude").mode_words())
    assert claude["default"] == base.ModeWords(
        "Ask before changes (recommended)",
        "Asks before changes",
        "Asks before it edits files or runs commands.",
    )
    assert claude["bypassPermissions"].title == "Full access, never ask ⚠"
    assert claude["bypassPermissions"].risky
    assert claude["auto"] == base.ModeWords(
        "Let Claude judge the risk",
        "Claude judges the risk",
        "Checks each action for risk, runs what it judges safe and stops the rest. Needs a "
        "plan and model with Claude Code's auto mode.",
    )
    assert "manual" not in claude  # another name of default, not a row of its own
    codex = dict(providers.get("codex").mode_words())
    assert codex["default"].title == "Work inside this folder (recommended)"
    assert codex["bypassPermissions"].risky
    for name in ("kilo", "opencode"):
        words = dict(providers.get(name).mode_words())
        assert [m for m, w in words.items() if w.risky] == ["bypassPermissions"]
        assert words["plan"].title == "Plan only, no changes"


def _opencode_launch(repo, permission_mode=None, read_only=False, temp=True):
    sess = state.Session("s", str(repo), permission_mode, "opencode")
    agent = state.Agent(
        "s", "w1", "worker", str(repo), None, None, state.STARTING, "opencode", instance="i1"
    )
    spec = providers.AgentSpec(
        "the role",
        mcp={"lado": base.mcp_server(agent)},
        read_only=read_only,
        temp_dir=_temp(repo) if temp else None,
    )
    launch = agent_helpers.provider_launch(providers.get("opencode"), agent, sess, spec)
    config = json.loads(launch.env["OPENCODE_CONFIG_CONTENT"])
    return launch, config


def test_opencode_launch_writes_config_and_env(repo, lado_home):
    launch, config = _opencode_launch(repo)
    assert launch.argv == ["opencode"]
    # The config goes in as text, after the repo's own opencode.json (OpenCode 1.18.34); the
    # same text is in the agent's config folder to look at.
    assert launch.env == {
        "OPENCODE_CONFIG_CONTENT": launch.env["OPENCODE_CONFIG_CONTENT"],
        "OPENCODE_DISABLE_AUTOUPDATE": "1",
        "OPENCODE_TUI_CONFIG": str(lado_home / "agents" / "s" / "w1" / "tui.json"),
        "XDG_STATE_HOME": str(lado_home / "agent-state" / "s" / "w1"),
    }
    file = lado_home / "agents" / "s" / "w1" / "opencode.json"
    assert file.read_text() == launch.env["OPENCODE_CONFIG_CONTENT"]
    [role] = config["instructions"]
    assert open(role).read() == "the role"
    mcp = config["mcp"]["lado"]
    assert (mcp["type"], mcp["command"][-1]) == ("local", "lado.mcp_stdio")
    assert mcp["environment"]["LADO_INSTANCE"] == "i1"
    [[plugin, options]] = config["plugin"]
    assert plugin == opencode_family.PLUGIN.as_uri()
    assert set(options["hooks"]) == set(opencode_family.EVENTS) - {opencode_family.TUI_READY}
    idle = options["hooks"]["session.idle"]
    assert idle[-9:-8] == ["session.idle"]
    assert idle[-8:-4] == ["--session", "s", "--agent", "w1"]
    assert idle[-2:] == ["--class", "needs_answer"]  # no --limit: the plugin waits
    assert config["skills"] == {"paths": [str(lado_home / "agents" / "s" / "w1" / "skills")]}
    assert config["permission"]["external_directory"] == {
        f"{lado_home}/**": "allow",
        f"{_temp(repo)}/**": "allow",
    }
    assert (config["autoupdate"], config["snapshot"]) == (False, False)


# What each mode asks the human, as Claude Code's modes of the same name do. OpenCode's
# default agent asks only before external_directory and doom_loop (OpenCode 1.18.34).
@pytest.mark.parametrize(
    ("mode", "flags", "permission"),
    [
        (None, [], {}),  # OpenCode's own defaults, as with Kilo
        ("default", [], {"edit": "ask", "bash": "ask"}),
        ("acceptEdits", [], {"bash": "ask"}),
        ("bypassPermissions", ["--auto"], {}),
        ("plan", ["--agent", "plan"], {}),
    ],
)
def test_opencode_permission_modes(repo, lado_home, mode, flags, permission):
    launch, config = _opencode_launch(repo, mode)
    assert launch.argv == ["opencode", *flags]
    readable = {"external_directory": {f"{lado_home}/**": "allow", f"{_temp(repo)}/**": "allow"}}
    assert config["permission"] == {**readable, **permission}
    # OpenCode's plan agent runs bash without asking (1.18.34); plan changes nothing unasked.
    assert config.get("agent") == (
        {"plan": {"permission": {"lado_*": "allow", "bash": "ask"}}} if mode == "plan" else None
    )
    hooks_ = config["plugin"][0][1]["hooks"]
    for event in ("permission.asked", "permission.replied"):
        assert (event in hooks_) == (mode != "bypassPermissions")
    for event in ("question.asked", "question.replied", "question.rejected"):
        assert event in hooks_  # --auto does not answer questions


@pytest.mark.parametrize("launch", [_kilo_launch, _opencode_launch])
def test_a_read_only_family_agent_keeps_its_temporary_folder(repo, lado_home, launch):
    # Read-only takes the edits away there as in the working folder; the folder stays its own.
    _, config = launch(repo, "default", read_only=True)
    assert config["permission"]["edit"] == "deny"
    assert config["permission"]["external_directory"] == {
        f"{lado_home}/**": "allow",
        f"{_temp(repo)}/**": "allow",
    }


@pytest.mark.parametrize("launch", [_kilo_launch, _opencode_launch])
def test_a_family_agent_with_no_temporary_folder_gets_lado_home_alone(repo, lado_home, launch):
    _, config = launch(repo, temp=False)
    assert config["permission"] == {"external_directory": {f"{lado_home}/**": "allow"}}


def test_opencode_declares_its_permission_modes_and_version():
    opencode_cli = providers.get("opencode")
    assert (opencode_cli.title, opencode_cli.command) == ("OpenCode", "opencode")
    assert opencode_cli.permission_modes == ("default", "acceptEdits", "bypassPermissions", "plan")
    assert opencode_cli.tested_version == "1.18"
    assert opencode_cli.install_hint == "install it: `npm install -g opencode-ai`"


@pytest.mark.parametrize("provider", list(FAMILY))
@pytest.mark.parametrize(
    ("native", "payload", "expected"),
    [
        ("tui.ready", {}, Event(providers.SESSION_START, ready=True)),
        ("tui.silent", {}, Event(providers.SESSION_START, note=opencode_family.TUI_SILENT_NOTE)),
        ("plugin.init", {"directory": "/r"}, None),  # the server's start says nothing of the TUI
        ("chat.message", {"sessionID": "x", "prompt": "hi"}, Event(providers.PROMPT_SUBMIT, "hi")),
        ("session.idle", {"sessionID": "x"}, Event(providers.TURN_END)),
        ("permission.asked", {"id": "per_1"}, Event(providers.WAITING, key="per_1")),
        ("permission.replied", {"id": "per_1"}, Event(providers.RESUMED, key="per_1")),
        ("question.asked", {"id": "que_1"}, Event(providers.WAITING, key="que_1")),
        ("question.replied", {"id": "que_1"}, Event(providers.RESUMED, key="que_1")),
        ("question.rejected", {"id": "que_1"}, Event(providers.RESUMED, key="que_1")),
        ("dispose", {}, Event(providers.SESSION_END)),
        ("session.created", {}, None),
        # The plugin could not hand the turn-end hook's output on.
        (
            "plugin.error",
            {"sessionID": "x", "error": {"name": "promptAsync", "message": "fetch failed"}},
            Event(providers.HOOK_ERROR, error="promptAsync: fetch failed"),
        ),
    ],
)
def test_opencode_family_maps_native_events(provider, native, payload, expected):
    assert (
        providers.get(provider).parse_event(
            native, json.dumps(payload), base.HookLaunch.environment()
        )
        == expected
    )


@pytest.mark.parametrize("provider", list(FAMILY))
def test_the_opencode_familys_prompt_names_the_model_and_its_variant(provider):
    cli = providers.get(provider)
    payload = {"prompt": "hi", "model": "anthropic/claude-sonnet-5-5", "variant": "high"}
    event = cli.parse_event("chat.message", json.dumps(payload), base.HookLaunch.environment())
    assert (event.kind, event.prompt) == (providers.PROMPT_SUBMIT, "hi")
    assert (event.model, event.effort) == ("anthropic/claude-sonnet-5-5", "high")
    # A model with no variant runs its default one: the effort is the CLI's default.
    default = cli.parse_event(
        "chat.message", json.dumps({"prompt": "hi", "model": "a/b"}), base.HookLaunch.environment()
    )
    assert (default.model, default.effort) == ("a/b", "")
    # No model named: the event says nothing of either.
    plain = cli.parse_event(
        "chat.message", json.dumps({"prompt": "hi", "model": 1}), base.HookLaunch.environment()
    )
    assert (plain.model, plain.effort) == ("", None)
    assert (
        cli.parse_event(
            "chat.message", json.dumps({"prompt": "hi"}), base.HookLaunch.environment()
        ).effort
        is None
    )


@pytest.mark.parametrize("provider", list(FAMILY))
@pytest.mark.parametrize(
    ("error", "expected"),
    [
        ({"name": "APIError", "message": "Overloaded\nretry"}, "APIError: Overloaded"),
        ({"name": "ProviderAuthError"}, "ProviderAuthError"),
        # The human pressed Esc: a turn end as any other.
        ({"name": "MessageAbortedError"}, ""),
    ],
)
def test_opencode_family_turn_end_carries_the_error_the_plugin_saw(provider, error, expected):
    """No error of theirs is taken for one that passes by itself: the plugin gives only the
    error's class name (BACKLOG.md), so LADO does not resume their agents."""
    payload = json.dumps({"sessionID": "x", "error": error})
    assert providers.get(provider).parse_event(
        "session.idle", payload, base.HookLaunch.environment()
    ) == Event(providers.TURN_END, error=expected, transient=False)


STOP_THE_PLUGIN = """
import { LadoPlugin } from %(plugin)s
const client = { session: { abort: async () => {} } }
const hooks = { "session.idle": %(hook)s }
const plugin = await LadoPlugin({ client, directory: "/repo" }, { hooks })
const error = { name: "ContextOverflowError", data: { message: %(said)s } }
for (let n = 0; n < 3; n++) {
  await plugin.event({ event: { type: "session.error", properties: { sessionID: "s", error } } })
}
await plugin.event({ event: { type: "session.idle", properties: { sessionID: "s" } } })
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node")
@pytest.mark.parametrize("provider", list(FAMILY))
def test_a_stopped_turn_says_why_past_the_cut_of_a_long_server_message(provider, tmp_path):
    """The plugin's own error through the core's cut of an Event.error (base.error_line)."""
    out = tmp_path / "payload.json"
    write = f"import pathlib, sys; pathlib.Path({str(out)!r}).write_text(sys.stdin.read())"
    script = STOP_THE_PLUGIN % {
        "plugin": json.dumps(opencode_family.PLUGIN.as_uri()),
        "hook": json.dumps([sys.executable, "-c", write]),
        "said": json.dumps("This model's maximum context length is 4000 tokens. " * 8),
    }
    subprocess.run(["node", "--input-type=module", "-e", script], check=True, timeout=30)
    event = providers.get(provider).parse_event(
        "session.idle", out.read_text(), base.HookLaunch.environment()
    )
    assert "the model's context is too small for the agent's request" in event.error
    assert event.error.endswith("…") and len(event.error) == base.ERROR_LIMIT
    assert event.details.count("maximum context length") == 8
    assert event.details.startswith("This model's maximum context length")


@pytest.mark.parametrize("provider", list(FAMILY))
def test_a_stopped_turn_keeps_only_the_servers_text_in_its_body(provider):
    error = {"name": "ContextOverflowError", "message": "too long.", "stopped": 3}
    event = providers.get(provider).parse_event(
        "session.idle", json.dumps({"error": error}), base.HookLaunch.environment()
    )
    assert event.error == (
        "ContextOverflowError: LADO stopped the turn after 3 attempts: the model's context is "
        "too small for the agent's request; too long."
    )
    assert event.details == "too long."


@pytest.mark.parametrize("provider", list(FAMILY))
def test_a_stopped_turn_with_no_message_of_the_server_says_why(provider):
    error = {"name": "ContextOverflowError", "stopped": 3}
    event = providers.get(provider).parse_event(
        "session.idle", json.dumps({"error": error}), base.HookLaunch.environment()
    )
    assert event.error == (
        "ContextOverflowError: LADO stopped the turn after 3 attempts: the model's context is "
        "too small for the agent's request"
    )
    assert event.details == ""


# As the human saw it in LAD-211: the server's JSON inside the CLI's.
LM_STUDIO_REFUSAL = json.dumps(
    {
        "message": "Engine protocol predict request returned 400: "
        + json.dumps(
            {
                "error": {
                    "code": 400,
                    "message": "request (21556 tokens) exceeds the available context size "
                    "(16384 tokens), try increasing it",
                    "type": "exceed_context_size_error",
                }
            }
        )
    }
)


@pytest.mark.parametrize("provider", list(FAMILY))
def test_a_servers_refusal_for_context_reads_in_lados_words(provider):
    error = {"name": "UnknownError", "message": LM_STUDIO_REFUSAL}
    event = providers.get(provider).parse_event(
        "session.idle", json.dumps({"error": error}), base.HookLaunch.environment()
    )
    assert event.error == (
        "ContextOverflowError: the model's context is too small for the agent's request; "
        "request (21556 tokens) exceeds the available context size (16384 tokens)"
    )
    assert event.details == f"UnknownError: {LM_STUDIO_REFUSAL}"


@pytest.mark.parametrize("provider", list(FAMILY))
@pytest.mark.parametrize(
    ("status", "text", "line"),
    [
        (
            401,
            "Incorrect API key provided",
            "the model provider refused the key (401): Incorrect API key provided",
        ),
        (
            401,
            "Unauthorized: Invalid token",
            "the model provider refused the key (401): Unauthorized: Invalid token",
        ),
        (402, "No credits", "the model provider asks for payment (402): No credits"),
        (403, "Quota", "the model provider refused access (403): Quota"),
        (
            429,
            "Slow down\nplease",
            "the model provider limits requests, or the quota is spent (429): Slow down",
        ),
    ],
)
def test_a_provider_s_refusal_reads_in_lado_s_words(provider, status, text, line):
    error = {"name": "APIError", "message": text, "status": status}
    event = providers.get(provider).parse_event(
        "session.idle", json.dumps({"error": error}), base.HookLaunch.environment()
    )
    assert (event.error, event.details, event.transient) == (line, text, False)


@pytest.mark.parametrize("provider", list(FAMILY))
@pytest.mark.parametrize(
    ("status", "text", "line"),
    [
        (
            400,
            "Bad Request: invalid api key secret",
            "the model provider refused the key (400): Bad Request: invalid api key secret",
        ),
        (400, "Bad API-Key", "the model provider refused the key (400): Bad API-Key"),
        (
            400,
            "reasoning_effort='xhigh' is not supported",
            "the model provider refused the request (400): reasoning_effort='xhigh' is not "
            "supported",
        ),
        (404, "No such model", "the model provider refused the request (404): No such model"),
        (422, "Bad field", "the model provider refused the request (422): Bad field"),
    ],
)
def test_any_other_4xx_of_a_provider_is_a_refusal_with_its_status(provider, status, text, line):
    error = {"name": "APIError", "message": text, "status": status}
    event = providers.get(provider).parse_event(
        "session.idle", json.dumps({"error": error}), base.HookLaunch.environment()
    )
    assert (event.error, event.details, event.transient) == (line, text, False)


@pytest.mark.parametrize("provider", list(FAMILY))
def test_a_408_is_no_refusal(provider):
    error = {"name": "APIError", "message": "Timeout", "status": 408}
    event = providers.get(provider).parse_event(
        "session.idle", json.dumps({"error": error}), base.HookLaunch.environment()
    )
    assert event.error == "APIError: Timeout"


@pytest.mark.parametrize("provider", list(FAMILY))
def test_another_status_stays_as_the_cli_gave_it(provider):
    error = {"name": "APIError", "message": "broke", "status": 500}
    event = providers.get(provider).parse_event(
        "session.idle", json.dumps({"error": error}), base.HookLaunch.environment()
    )
    assert (event.error, event.details) == ("APIError: broke", "")


@pytest.mark.parametrize("provider", list(FAMILY))
@pytest.mark.parametrize("error", [{"status": 401}, {"status": 500}, {"name": "UnknownError"}])
def test_a_key_at_the_cut_of_the_line_leaves_no_part_of_it(provider, error, monkeypatch):
    key = "sk-canary-0123456789abcdef"
    monkeypatch.setenv(f"{base.KEY_VARIABLE}AAAA1111", key)
    said = "x" * (base.ERROR_LIMIT - 60) + key + " end"
    payload = {"error": {"name": "APIError", **error, "message": said}}
    event = providers.get(provider).parse_event(
        "session.idle", json.dumps(payload), base.HookLaunch.environment()
    )
    for text in (event.error, event.details):
        assert "sk-canary" not in text and "0123456789" not in text
    assert "***" in event.error


@pytest.mark.parametrize("provider", list(FAMILY))
def test_a_refusal_for_context_with_no_sizes_still_says_why(provider):
    error = {"name": "UnknownError", "message": '{"type": "exceed_context_size_error"}'}
    event = providers.get(provider).parse_event(
        "session.idle", json.dumps({"error": error}), base.HookLaunch.environment()
    )
    assert event.error == (
        "ContextOverflowError: the model's context is too small for the agent's request"
    )
    assert event.details == 'UnknownError: {"type": "exceed_context_size_error"}'


@pytest.mark.parametrize("provider", list(FAMILY))
def test_another_unknown_error_stays_as_the_cli_gave_it(provider):
    error = {"name": "UnknownError", "message": '{"error": "bad gateway"}'}
    event = providers.get(provider).parse_event(
        "session.idle", json.dumps({"error": error}), base.HookLaunch.environment()
    )
    assert event.error == 'UnknownError: {"error": "bad gateway"}'
    assert event.details == ""


@pytest.mark.parametrize("provider", list(FAMILY))
def test_an_error_that_fits_has_no_details(provider):
    payload = json.dumps({"error": {"name": "APIError", "message": "Overloaded"}})
    assert (
        providers.get(provider)
        .parse_event("session.idle", payload, base.HookLaunch.environment())
        .details
        == ""
    )


TUI_VARIABLES = {"kilo": "KILO_TUI_CONFIG", "opencode": "OPENCODE_TUI_CONFIG"}


@pytest.mark.parametrize("provider", list(FAMILY))
def test_the_tui_plugin_is_in_a_file_of_the_agents_own(repo, lado_home, provider):
    sess = state.Session("s", str(repo), None, provider)
    agent = state.Agent(
        "s", "w1", "worker", str(repo), None, None, state.STARTING, provider, instance="i1"
    )
    launch = agent_helpers.provider_launch(
        providers.get(provider), agent, sess, providers.AgentSpec("the role")
    )
    file = lado_home / "agents" / "s" / "w1" / "tui.json"
    assert launch.env[TUI_VARIABLES[provider]] == str(file)
    [[uri, options]] = json.loads(file.read_text())["plugin"]
    assert uri == opencode_family.TUI_PLUGIN.as_uri()
    assert options == {"hook": base.hook_argv(agent, "tui.ready")}


@pytest.mark.parametrize("variable", TUI_VARIABLES.values())
def test_the_tui_config_variables_are_reserved(variable):
    assert variable in base.CLI_VARIABLES


@pytest.mark.parametrize("provider", list(FAMILY))
def test_the_server_plugin_is_not_given_the_tuis_report(repo, lado_home, provider):
    sess = state.Session("s", str(repo), None, provider)
    agent = state.Agent(
        "s", "w1", "worker", str(repo), None, None, state.STARTING, provider, instance="i1"
    )
    launch = agent_helpers.provider_launch(
        providers.get(provider), agent, sess, providers.AgentSpec("the role")
    )
    [[_, options]] = json.loads(launch.env[FAMILY[provider]])["plugin"]
    assert "tui.ready" not in options["hooks"] and "plugin.init" not in options["hooks"]


@pytest.mark.parametrize("provider", list(FAMILY))
def test_a_start_s_limit_is_past_the_server_plugin_s_wait(repo, lado_home, provider):
    sess = state.Session("s", str(repo), None, provider)
    agent = state.Agent(
        "s", "w1", "worker", str(repo), None, None, state.STARTING, provider, instance="i1"
    )
    launch = agent_helpers.provider_launch(
        providers.get(provider), agent, sess, providers.AgentSpec("the role")
    )
    [[_, options]] = json.loads(launch.env[FAMILY[provider]])["plugin"]
    assert options["tuiWait"] == opencode_family.TUI_WAIT * 1000
    assert providers.get(provider).start_silence == opencode_family.TUI_WAIT + 15
    assert options["hooks"]["tui.silent"] == base.hook_argv(agent, "tui.silent")


def test_the_tui_plugin_ships_inside_the_package():
    import lado

    assert opencode_family.TUI_PLUGIN.is_file()
    assert opencode_family.TUI_PLUGIN.parent == Path(lado.__file__).parent / "providers"


@pytest.mark.parametrize("provider", list(FAMILY))
def test_opencode_family_confirms_the_turn_end_output_by_the_prompt_it_makes(
    repo, fake_tmux, provider
):
    runtime.start_session(str(repo), "s", None, provider)
    runtime.send_message("s", "w1", "supervisor", "done")  # supervisor is starting: queued
    cli = providers.get(provider)
    text = hooks.handle(
        cli, cli.parse_event("session.idle", "{}", base.HookLaunch.environment()), "s", "supervisor"
    )
    [done] = state.list_messages("s")
    assert (done.state, done.channel) == (state.SENT, state.HOOK_OUTPUT)
    # The plugin's promptAsync makes it the next user message: "chat.message" runs for it.
    prompt = json.dumps({"sessionID": "ses_1", "prompt": text})
    hooks.handle(
        cli,
        cli.parse_event("chat.message", prompt, base.HookLaunch.environment()),
        "s",
        "supervisor",
    )
    assert state.list_messages("s")[0].state == state.DELIVERED


def test_output_the_plugin_could_not_hand_on_is_logged_and_typed_in_after_the_delay(
    repo, fake_tmux
):
    runtime.start_session(str(repo), "s", None, "opencode")
    runtime.send_message("s", "w1", "supervisor", "done")  # supervisor is starting: queued
    cli = providers.get("opencode")
    assert hooks.handle(
        cli, cli.parse_event("session.idle", "{}", base.HookLaunch.environment()), "s", "supervisor"
    )
    payload = {"sessionID": "ses_1", "error": {"name": "promptAsync", "message": "fetch failed"}}
    hooks.handle(
        cli,
        cli.parse_event("plugin.error", json.dumps(payload), base.HookLaunch.environment()),
        "s",
        "supervisor",
    )
    log = (state.home() / "hooks.log").read_text()
    assert log == "s/supervisor: promptAsync: fetch failed\n"
    # The CLI never took the output: as for any hand-over no hook followed, sweep types it.
    [done] = state.list_messages("s")
    runtime.sweep("s", now=done.sent_at + runtime.RETRY_DELAYS[0])
    assert fake_tmux[-1] == ("send_text", "s", "supervisor", "[from w1] done")


def test_turn_end_hands_over_queued_messages_without_an_idle_moment(repo, fake_tmux, monkeypatch):
    """No one sees the messages delivered and the agent idle, as if it were done with them
    before it got them."""
    runtime.start_session(str(repo), "s", None, provider="claude")
    state.set_status("s", "supervisor", state.BUSY)
    runtime.send_message("s", "w1", "supervisor", "done")  # busy: queued
    status_once_delivered = []
    take_pending = state.take_pending

    def spy(*args, **kwargs):
        taken = take_pending(*args, **kwargs)
        if taken:
            status_once_delivered.append(state.get_agent("s", "supervisor").status)
        return taken

    monkeypatch.setattr(state, "take_pending", spy)
    out = hooks.handle(providers.get("claude"), Event(providers.TURN_END), "s", "supervisor")
    assert json.loads(out)["reason"] == "[from w1] done"
    assert status_once_delivered == [state.BUSY]


def test_unknown_provider_is_refused(repo, fake_tmux):
    with pytest.raises(runtime.LadoError, match="known: claude, codex, kilo, opencode"):
        runtime.start_session(str(repo), "s", None, "nope")
    assert state.get_session("s") is None
    runtime.start_session(str(repo), "s", None, provider="claude")
    with pytest.raises(runtime.LadoError, match="known: claude, codex, kilo, opencode"):
        runtime.spawn_worker("s", "task", provider="nope")
    assert [a.name for a in state.list_agents("s")] == ["supervisor"]


def test_permission_mode_the_provider_cannot_honour_is_refused(repo, fake_tmux):
    with pytest.raises(runtime.LadoError, match='"dontAsk" is not supported by Kilo CLI'):
        runtime.start_session(str(repo), "s", "dontAsk", "kilo")
    assert state.get_session("s") is None
    assert fake_tmux == []
    runtime.start_session(str(repo), "s", "dontAsk", provider="claude")
    with pytest.raises(runtime.LadoError, match="supported: default, acceptEdits"):
        runtime.spawn_worker("s", "task", provider="kilo")
    assert [a.name for a in state.list_agents("s")] == ["supervisor"]
    assert len(fake_tmux) == 1


def test_resume_with_a_provider_that_cannot_honour_the_stored_mode_is_refused(repo, fake_tmux):
    runtime.start_session(str(repo), "s", "dontAsk", provider="claude")
    runtime.stop_session("s")
    with pytest.raises(runtime.LadoError, match='"dontAsk" is not supported by Kilo CLI'):
        runtime.start_session(str(repo), "s", None, "kilo")
    sess = state.get_session("s")
    assert (sess.provider, sess.permission_mode, bool(sess.stopped_at)) == (
        "claude",
        "dontAsk",
        True,
    )


def _spec_with_kit_parts(agent, skill_dir):
    return providers.AgentSpec(
        "the role",
        skills={"notes": skill_dir},
        mcp={
            "lado": base.mcp_server(agent),
            "db": providers.McpServer(["db-server", "--port", "1"], {"T": "x"}),
        },
    )


@pytest.fixture
def skill_dir(tmp_path):
    path = tmp_path / "kit" / "skills" / "notes"
    (path / "scripts").mkdir(parents=True)
    (path / "SKILL.md").write_text("---\nname: notes\ndescription: d\n---\n")
    return path


def test_the_lado_mcp_server_of_every_provider_starts_the_lean_front(repo):
    """lado.mcp_stdio straight away, not through lado.cli, whose imports cost 0.05 s."""
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, "claude")
    command = base.mcp_server(agent).command
    assert command == interpreter.run_module("lado.mcp_stdio")


def test_claude_gets_skills_and_kit_mcp(repo, skill_dir):
    sess = state.Session("s", str(repo), None, provider="claude")
    agent = state.Agent(
        "s", "w1", "worker", str(repo), None, None, state.STARTING, provider="claude"
    )
    claude = providers.get("claude")
    spec = _spec_with_kit_parts(agent, skill_dir)
    cmd = agent_helpers.provider_launch(claude, agent, sess, spec).argv
    mcp = json.loads(open(cmd[cmd.index("--mcp-config") + 1]).read())["mcpServers"]
    # The kit's tools too are in the prompt from the start (2.1.346+ defers them otherwise);
    # the timeout stays LADO's alone.
    assert mcp["db"] == {
        "command": "db-server",
        "args": ["--port", "1"],
        "env": {"T": "x"},
        "alwaysLoad": True,
    }
    assert mcp["lado"]["args"][-1] == "lado.mcp_stdio"
    # LADO's tools are in the prompt from the start, not deferred behind tool search.
    assert mcp["lado"]["alwaysLoad"] is True
    # The server says which launch it serves; the session-start hook waits for it.
    assert mcp["lado"]["env"]["LADO_INSTANCE"] == agent.instance
    assert claude.capabilities.hold_first_turn
    added = Path(cmd[cmd.index("--add-dir") + 1])
    link = added / ".claude" / "skills" / "notes"
    assert link.is_symlink() and link.resolve() == skill_dir.resolve()
    assert (link / "scripts").is_dir()
    # Without skills, no --add-dir and no stale links.
    cmd = agent_helpers.provider_launch(claude, agent, sess, providers.AgentSpec("the role")).argv
    assert "--add-dir" not in cmd and not added.exists()
    assert agent_helpers.claude_prompt(cmd) == "the role"


@pytest.mark.parametrize("provider", ["claude", "codex", *FAMILY])
def test_no_prompt_or_input_on_the_command_line(repo, lado_home, provider):
    # `ps` shows a process's argv to every user of the machine.
    sess = state.Session("s", str(repo), None, provider)
    agent = state.Agent("s", "w1", "worker", str(repo), None, "TASK-MARK", state.STARTING, provider)
    spec = providers.AgentSpec("PROMPT-MARK\nthe role", mcp={"lado": base.mcp_server(agent)})
    cli = providers.get(provider)
    # The half that decides the launch: a renderer's launch_command is the base's, unused.
    decides = cli.render if base.renders(cli) else cli.launch_command
    assert "first_message" not in inspect.signature(decides).parameters
    argv = agent_helpers.provider_launch(cli, agent, sess, spec).argv
    assert not [a for a in argv if "MARK" in a]
    assert not {"--", "--prompt", "--append-system-prompt"} & set(argv)
    if provider == "claude":
        prompt = Path(argv[argv.index("--append-system-prompt-file") + 1])
        assert prompt == lado_home / "agents" / "s" / "w1" / "prompt.md"
        assert prompt.read_text() == spec.prompt


def _family_launch(repo, provider, mode=None, notice=None, **spec):
    sess = state.Session("s", str(repo), mode, provider)
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, provider)
    return agent_helpers.provider_launch(
        providers.get(provider), agent, sess, providers.AgentSpec("the role", **spec), notice
    )


def _user_state(tmp_path, provider, text):
    """The user's `/model` memory of `provider`'s CLI, as a home the agent's environment names."""
    file = tmp_path / "user" / ".local" / "state" / provider / "model.json"
    file.parent.mkdir(parents=True)
    file.write_text(text)
    return file, {"HOME": str(tmp_path / "user")}


def _agent_state(lado_home, provider):
    return lado_home / "agent-state" / "s" / "w1" / provider / "model.json"


@pytest.mark.parametrize("provider", list(FAMILY))
def test_lado_s_servers_do_not_come_from_the_user_s_memory(repo, provider, lado_home, tmp_path):
    ours = {"providerID": "lado-aaaa1111", "modelID": "m1"}
    theirs = {"providerID": "anthropic", "modelID": "m2"}
    _, environ = _user_state(
        tmp_path,
        provider,
        json.dumps(
            {
                "recent": [ours, theirs],
                "model": {"code": ours, "plan": theirs},
                "variant": {"lado-aaaa1111/m1": "high", "anthropic/m2": "low"},
            }
        ),
    )
    _family_launch(repo, provider, environ=environ)
    assert json.loads(_agent_state(lado_home, provider).read_text()) == {
        "recent": [theirs],
        "model": {"plan": theirs},
        "variant": {"anthropic/m2": "low"},
    }


@pytest.mark.parametrize("provider", list(FAMILY))
def test_the_state_of_xdg_state_home_is_the_user_s_when_set(repo, provider, lado_home, tmp_path):
    file = tmp_path / "elsewhere" / provider / "model.json"
    file.parent.mkdir(parents=True)
    file.write_text('{"recent": []}')
    environ = {"HOME": str(tmp_path / "user"), "XDG_STATE_HOME": str(tmp_path / "elsewhere")}
    _family_launch(repo, provider, environ=environ)
    assert _agent_state(lado_home, provider).exists()


@pytest.mark.parametrize("provider", list(FAMILY))
def test_a_memory_that_cannot_be_read_is_said_and_stops_nothing(
    repo, provider, lado_home, tmp_path
):
    file, environ = _user_state(tmp_path, provider, "not json")
    launch = _family_launch(repo, provider, environ=environ)
    assert len(launch.warnings) == 1 and str(file) in launch.warnings[0]
    assert not _agent_state(lado_home, provider).exists()


def _user_kv(tmp_path, provider, data=b'{"theme":"lado"}'):
    file = tmp_path / "user" / ".local" / "state" / provider / "kv.json"
    file.parent.mkdir(parents=True)
    file.write_bytes(data)
    return file, {"HOME": str(tmp_path / "user")}


def _agent_kv(lado_home, provider):
    return _agent_state(lado_home, provider).with_name("kv.json")


@pytest.mark.parametrize("provider", list(FAMILY))
def test_a_new_state_folder_takes_a_copy_of_the_user_s_tui_settings(
    repo, provider, lado_home, tmp_path
):
    file, environ = _user_kv(tmp_path, provider)
    before = file.stat().st_mtime_ns
    launch = _family_launch(repo, provider, environ=environ)
    assert _agent_kv(lado_home, provider).read_bytes() == file.read_bytes()
    assert file.stat().st_mtime_ns == before
    assert launch.warnings == []


@pytest.mark.parametrize("provider", list(FAMILY))
def test_the_agent_s_tui_settings_stay_at_a_resume(repo, provider, lado_home, tmp_path):
    _, environ = _user_kv(tmp_path, provider)
    own = _agent_kv(lado_home, provider)
    own.parent.mkdir(parents=True)
    own.write_text("its own")
    _family_launch(repo, provider, environ=environ)
    assert own.read_text() == "its own"


@pytest.mark.parametrize("provider", list(FAMILY))
def test_no_tui_settings_of_the_user_is_no_warning(repo, provider, lado_home, tmp_path):
    launch = _family_launch(repo, provider, environ={"HOME": str(tmp_path / "nobody")})
    assert launch.warnings == []
    assert not _agent_kv(lado_home, provider).exists()


@pytest.mark.parametrize("provider", list(FAMILY))
def test_tui_settings_that_cannot_be_read_warn_and_the_agent_starts(
    repo, provider, lado_home, tmp_path
):
    file, environ = _user_kv(tmp_path, provider)
    file.unlink()
    file.mkdir()
    launch = _family_launch(repo, provider, environ=environ)
    assert len(launch.warnings) == 1 and str(file) in launch.warnings[0]
    assert not _agent_kv(lado_home, provider).exists()


NPM_SWITCHES = {"npm_config_fetch_retries": "0", "npm_config_fetch_timeout": "5000"}
ON_SERVER = "lado-aaaa1111/qwen3-8b"


def _switches(launch):
    return {name: launch.env[name] for name in NPM_SWITCHES if name in launch.env}


def _plugin_package(config):
    (config / "opencode" / "node_modules" / "@opencode-ai" / "plugin").mkdir(parents=True)


def test_opencode_on_a_server_does_not_wait_for_npm(repo, tmp_path):
    environ = {"HOME": str(tmp_path)}
    launch = _family_launch(repo, "opencode", model=ON_SERVER, environ=environ)
    assert _switches(launch) == NPM_SWITCHES


def test_opencode_with_the_package_in_its_config_folder_needs_no_switches(repo, tmp_path):
    _plugin_package(tmp_path / ".config")
    environ = {"HOME": str(tmp_path)}
    assert _switches(_family_launch(repo, "opencode", model=ON_SERVER, environ=environ)) == {}


def test_the_package_is_looked_for_in_the_config_folder_the_user_chose(repo, tmp_path):
    _plugin_package(tmp_path / "elsewhere")
    _plugin_package(tmp_path / "home" / ".config")
    environ = {"HOME": str(tmp_path / "home"), "XDG_CONFIG_HOME": str(tmp_path / "elsewhere")}
    assert _switches(_family_launch(repo, "opencode", model=ON_SERVER, environ=environ)) == {}
    environ["XDG_CONFIG_HOME"] = str(tmp_path / "empty")
    launch = _family_launch(repo, "opencode", model=ON_SERVER, environ=environ)
    assert _switches(launch) == NPM_SWITCHES


def test_opencode_on_a_built_in_model_gets_no_switches(repo, tmp_path):
    environ = {"HOME": str(tmp_path)}
    assert _switches(_family_launch(repo, "opencode", model="a/b", environ=environ)) == {}
    assert _switches(_family_launch(repo, "opencode", environ=environ)) == {}


def test_kilo_on_a_server_gets_no_switches(repo, tmp_path):
    environ = {"HOME": str(tmp_path)}
    assert _switches(_family_launch(repo, "kilo", model=ON_SERVER, environ=environ)) == {}


def test_the_user_s_own_npm_value_stays(repo, tmp_path):
    environ = {"HOME": str(tmp_path), "npm_config_fetch_retries": "5"}
    launch = _family_launch(repo, "opencode", model=ON_SERVER, environ=environ)
    assert _switches(launch) == {"npm_config_fetch_timeout": "5000"}


HOME_SERVER = base.ServerEntry(
    "aaaa1111",
    "LM Studio дома",
    "http://localhost:1234/v1",
    "http://localhost:1234",
    "",
    None,
    (("qwen3-8b", "Локальная Qwen"), ("qwen/qwen3-coder", "Рабочая Qwen")),
)
GATEWAY = base.ServerEntry(
    "bbbb2222",
    "Шлюз",
    "https://llm.example.com/v1",
    "https://llm.example.com",
    "LADO_MODEL_KEY_BBBB2222",
    "KEY-CANARY",
    (("gw-opus", "Шлюз Opus"),),
)


def _limit_of(repo, provider, limit):
    server = dataclasses.replace(HOME_SERVER, limits={"qwen3-8b": limit})
    launch = _family_launch(repo, provider, servers=(server,))
    models = json.loads(launch.env[FAMILY[provider]])["provider"]["lado-aaaa1111"]["models"]
    assert models["qwen/qwen3-coder"] == {"name": "Рабочая Qwen"}
    return models["qwen3-8b"]


@pytest.mark.parametrize("provider", list(FAMILY))
@pytest.mark.parametrize(
    ("limit", "written"),
    [
        (base.Limit(65536), {"context": 65536, "output": 8192}),
        (base.Limit(24000), {"context": 24000, "output": 6000}),
        (base.Limit(65536, 2048), {"context": 65536, "output": 2048}),
        (base.Limit(65536, 100000), {"context": 65536, "output": 16384}),
        (base.Limit(3), {"context": 3, "output": 1}),
        (base.Limit(131071), {"context": 131071, "output": 8192}),
        (base.Limit(131072), {"context": 131072, "output": 32000}),
        (base.Limit(262144), {"context": 262144, "output": 32000}),
        (base.Limit(131072, 117964), {"context": 131072, "output": 32768}),
        (base.Limit(262144, 2048), {"context": 262144, "output": 2048}),
    ],
)
def test_a_known_context_goes_to_the_config_with_its_output(repo, provider, limit, written):
    assert _limit_of(repo, provider, limit) == {"name": "Локальная Qwen", "limit": written}


@pytest.mark.parametrize("provider", list(FAMILY))
def test_the_model_on_the_command_line_keeps_the_notice_and_the_mode(repo, provider):
    launch = _family_launch(repo, provider, "plan", NOTICE, model="a/b")
    assert launch.argv == [provider, "--prompt", NOTICE, "--agent", "plan", "--model", "a/b"]


@pytest.mark.parametrize("provider", list(FAMILY))
def test_each_server_is_a_provider_of_the_config(repo, provider):
    launch = _family_launch(repo, provider, servers=(HOME_SERVER, GATEWAY))
    config = json.loads(launch.env[FAMILY[provider]])
    assert config["provider"] == {
        "lado-aaaa1111": {
            "npm": "@ai-sdk/openai-compatible",
            "name": "LADO · LM Studio дома",
            "options": {"baseURL": "http://localhost:1234/v1"},
            "models": {
                "qwen3-8b": {"name": "Локальная Qwen"},
                "qwen/qwen3-coder": {"name": "Рабочая Qwen"},
            },
        },
        "lado-bbbb2222": {
            "npm": "@ai-sdk/openai-compatible",
            "name": "LADO · Шлюз",
            "options": {
                "baseURL": "https://llm.example.com/v1",
                "apiKey": "{env:LADO_MODEL_KEY_BBBB2222}",
            },
            "models": {"gw-opus": {"name": "Шлюз Opus"}},
        },
    }
    assert "model" not in config and "--model" not in launch.argv


@pytest.mark.parametrize("provider", list(FAMILY))
def test_a_key_is_in_the_environment_and_nowhere_else(repo, provider, lado_home):
    launch = _family_launch(repo, provider, servers=(HOME_SERVER, GATEWAY))
    assert launch.env["LADO_MODEL_KEY_BBBB2222"] == "KEY-CANARY"
    assert "KEY-CANARY" not in launch.env[FAMILY[provider]]
    assert "KEY-CANARY" not in " ".join(launch.argv)
    for file in (lado_home / "agents").rglob("*"):
        assert not file.is_file() or "KEY-CANARY" not in file.read_text()


def test_the_repr_of_a_spec_holds_no_key():
    assert "KEY-CANARY" not in repr(providers.AgentSpec("the role", servers=(GATEWAY,)))


def test_codex_is_told_a_server_s_model_as_it_is():
    cli = providers.get("codex")
    assert cli.external_whole_process
    assert cli.server_model("aaaa1111", "qwen/qwen3-coder") == "qwen/qwen3-coder"
    assert cli.on_server("qwen/qwen3-coder") is None


def test_claude_code_is_told_a_server_s_model_as_it_is():
    cli = providers.get("claude")
    assert cli.external_whole_process
    assert cli.server_model("aaaa1111", "qwen/qwen3-coder") == "qwen/qwen3-coder"
    assert cli.on_server("qwen/qwen3-coder") is None
    assert cli.min_context == 65536


@pytest.mark.parametrize(
    ("model", "reserved"),
    [
        ("sonnet", True),
        ("Sonnet", True),
        ("OPUS", True),
        ("Haiku", True),
        ("default", True),
        ("opus[1m]", True),
        ("x[1m]", True),
        ("qwen[1M]", True),
        ("qwen3-8b", False),
        ("Qwen/Qwen3-8B", False),
        ("", False),
    ],
)
def test_claude_code_reserves_its_own_names(model, reserved):
    assert providers.get("claude").reserved_model(model) is reserved


@pytest.mark.parametrize("provider", ["codex", "kilo", "opencode"])
def test_another_cli_reserves_no_name(provider):
    assert providers.get(provider).reserved_model("sonnet") is False


NOTICE = "[from lado] your task (#7, 40 lines: call read_messages)"


def test_claude_takes_no_notice_on_the_command_line(repo):
    claude = providers.get("claude")
    assert not claude.capabilities.notice_on_argv
    sess = state.Session("s", str(repo), None, "claude")
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, "claude")
    with pytest.raises(ValueError, match="notice"):
        spec = providers.AgentSpec("the role")
        agent_helpers.provider_launch(claude, agent, sess, spec, notice=NOTICE)


def _mcp_configs(provider: str, launch) -> dict:
    """The MCP servers of the config LADO wrote for the launch, by name, as the CLI reads
    them."""
    if provider == "claude":
        path = launch.argv[launch.argv.index("--mcp-config") + 1]
        return json.loads(Path(path).read_text())["mcpServers"]
    if provider == "codex":
        return tomllib.loads((Path(launch.env["CODEX_HOME"]) / "config.toml").read_text())[
            "mcp_servers"
        ]
    return json.loads(launch.env[FAMILY[provider]])["mcp"]


# Each CLI's key of a server's tool timeout and its value for LADO's TOOL_TIMEOUT (150 s).
TIMEOUT_KEYS = {
    "claude": ("timeout", 150000),
    "codex": ("tool_timeout_sec", 150),
    "kilo": ("timeout", 150000),
    "opencode": ("timeout", 150000),
}


@pytest.mark.parametrize("provider", sorted(TIMEOUT_KEYS))
def test_lado_s_tool_timeout_is_written(repo, skill_dir, provider):
    sess = state.Session("s", str(repo), None, provider)
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, provider)
    spec = dataclasses.replace(_spec_with_kit_parts(agent, skill_dir), environ=dict(os.environ))
    launch = agent_helpers.provider_launch(providers.get(provider), agent, sess, spec)
    servers = _mcp_configs(provider, launch)
    key, value = TIMEOUT_KEYS[provider]
    assert base.TOOL_TIMEOUT == 150
    assert servers["lado"].get(key) == value
    assert key not in servers["db"]  # a kit's server waits as its CLI's default


@pytest.mark.parametrize("provider", sorted(TIMEOUT_KEYS))
def test_only_claude_code_loads_every_server_up_front_and_never_the_repository_s(
    repo, skill_dir, provider
):
    """Claude Code 2.1.346+ defers a --mcp-config server's tools without alwaysLoad (LAD-402);
    the other CLIs have no such key, and the repository's .mcp.json is the human's."""
    own = json.dumps({"mcpServers": {"mine": {"command": "my-server"}}})
    (repo / ".mcp.json").write_text(own)
    sess = state.Session("s", str(repo), None, provider)
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, provider)
    spec = _spec_with_kit_parts(agent, skill_dir)
    launch = agent_helpers.provider_launch(providers.get(provider), agent, sess, spec)
    servers = _mcp_configs(provider, launch)
    assert set(servers) == {"lado", "db"}
    marked = {name for name, server in servers.items() if "alwaysLoad" in server}
    assert marked == (set(servers) if provider == "claude" else set())
    assert all(s.get("alwaysLoad", True) is True for s in servers.values())
    assert (repo / ".mcp.json").read_text() == own


@pytest.mark.parametrize("provider", list(FAMILY))
def test_opencode_family_gets_skills_and_kit_mcp(repo, skill_dir, provider):
    sess = state.Session("s", str(repo), None, provider)
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, provider)
    spec = _spec_with_kit_parts(agent, skill_dir)
    launch = agent_helpers.provider_launch(providers.get(provider), agent, sess, spec)
    config = json.loads(launch.env[FAMILY[provider]])
    assert config["mcp"]["db"] == {
        "type": "local",
        "command": ["db-server", "--port", "1"],
        "environment": {"T": "x"},
    }
    [skills] = config["skills"]["paths"]
    assert Path(skills, "notes").resolve() == skill_dir.resolve()
    # The links are under LADO_HOME, which the agent may read.
    assert Path(skills).is_relative_to(state.home())


def test_claude_may_read_the_folders_of_spec_read(repo, skill_dir, tmp_path):
    sess = state.Session("s", str(repo), None, provider="claude")
    agent = state.Agent(
        "s", "w1", "worker", str(repo), None, None, state.STARTING, provider="claude"
    )
    read = [tmp_path / "files", tmp_path / "more"]
    spec = providers.AgentSpec("the role", skills={"notes": skill_dir}, read=read)
    cmd = agent_helpers.provider_launch(providers.get("claude"), agent, sess, spec).argv
    added = [cmd[i + 1] for i, arg in enumerate(cmd) if arg == "--add-dir"]
    assert added[1:] == [str(p) for p in read]
    assert added[0] == str(base.config_dir(agent) / "skills")


CLAUDE_LOGINS = (
    "CLAUDE_CODE_OAUTH_TOKEN",
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
)


def test_claude_code_needs_the_keychain_on_a_mac_without_another_login(monkeypatch):
    from lado.providers import claude

    claude_cli = providers.get("claude")
    monkeypatch.setattr(claude.sys, "platform", "darwin")
    hint = claude_cli.keychain_login({"PATH": "/bin"})
    assert hint == ", or set `CLAUDE_CODE_OAUTH_TOKEN` (`claude setup-token`) in your login shell"
    for name in CLAUDE_LOGINS:
        assert claude_cli.keychain_login({name: "x"}) is None, name
    monkeypatch.setattr(claude.sys, "platform", "linux")
    assert claude_cli.keychain_login({}) is None


# Read-only roles (AgentSpec.read_only): each provider that can takes its CLI's edit tools
# away in the agent's own config; nothing else of the config changes.


def _files(launch_dir: Path) -> dict[str, str]:
    return {p.name: p.read_text() for p in sorted(launch_dir.iterdir()) if p.is_file()}


def _launch_with(repo, name, mode=None, read_only=None):
    """The files of the agent's config folder and its launch, for a spec with `read_only`
    (None: not given at all)."""
    sess = state.Session("s", str(repo), mode, name)
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, name, "i1")
    extra = {} if read_only is None else {"read_only": read_only}
    spec = providers.AgentSpec("the role", mcp={"lado": base.mcp_server(agent)}, **extra)
    launch = agent_helpers.provider_launch(providers.get(name), agent, sess, spec)
    return _files(base.config_path(agent)), launch


@pytest.mark.parametrize("name", ["claude", "codex", *FAMILY])
@pytest.mark.parametrize("mode", [None, "default", "bypassPermissions"])
def test_an_agent_that_is_not_read_only_gets_the_config_it_always_got(repo, name, mode):
    if mode and mode not in providers.get(name).permission_modes:
        pytest.skip(f"{name} has no mode {mode}")
    as_before = _launch_with(repo, name, mode)
    assert _launch_with(repo, name, mode, read_only=False) == as_before
    files = "\n".join(as_before[0].values())
    for marker in ('"Edit"', '"NotebookEdit"', '"edit": "deny"', "PreToolUse"):
        assert marker not in files


def test_capabilities_say_which_clis_take_the_edit_tools_away():
    can = {n for n in providers.names() if providers.get(n).capabilities.deny_edit_tools}
    # Codex 0.162: checked by hand on a model it has no metadata for (providers/codex.py).
    assert can == {"claude", "codex", "kilo", "opencode"}


@pytest.mark.parametrize("mode", [None, "default", "bypassPermissions", "plan"])
def test_claude_denies_a_read_only_agent_its_edit_tools(repo, mode):
    normal, _ = _launch_with(repo, "claude", mode)
    files, launch = _launch_with(repo, "claude", mode, read_only=True)
    settings = json.loads(files["settings.json"])
    assert settings["permissions"]["deny"] == [
        "SendMessage",
        "ListAgents",
        "Edit",
        "Write",
        "NotebookEdit",
    ]
    settings["permissions"]["deny"] = ["SendMessage", "ListAgents"]
    assert settings == json.loads(normal["settings.json"])
    assert {k: v for k, v in files.items() if k != "settings.json"} == {
        k: v for k, v in normal.items() if k != "settings.json"
    }


@pytest.mark.parametrize("name", list(FAMILY))
@pytest.mark.parametrize("mode", [None, "default", "acceptEdits", "bypassPermissions", "plan"])
def test_the_opencode_family_denies_a_read_only_agent_edits_in_each_built_in_agent(
    repo, name, mode
):
    _, normal = _launch_with(repo, name, mode)
    _, launch = _launch_with(repo, name, mode, read_only=True)
    config, expected = json.loads(launch.env[FAMILY[name]]), json.loads(normal.env[FAMILY[name]])
    cli = providers.get(name)
    # An agent's own rules come after the global ones: a repo's `agent.build.permission.edit:
    # allow` would win over the global deny (checked by hand), so each built-in agent gets it.
    expected["permission"]["edit"] = "deny"
    agents = expected.setdefault("agent", {})
    for agent in cli.BUILT_IN_AGENTS:
        agents.setdefault(agent, {}).setdefault("permission", {})["edit"] = "deny"
    assert config == expected
    assert launch.argv == normal.argv


def test_the_built_in_agents_of_each_family_cli():
    # `opencode agent list` 1.18.35 and `kilo agent list` 7.8.8 (compaction, summary and
    # title run no tools).
    assert providers.get("opencode").BUILT_IN_AGENTS == ("build", "plan", "general", "explore")
    assert providers.get("kilo").BUILT_IN_AGENTS == (
        "code",
        "ask",
        "debug",
        "orchestrator",
        "plan",
        "general",
        "explore",
    )


def test_hook_limits_are_what_each_cli_gives_a_hook(repo):
    claude, kilo, opencode = (providers.get(n) for n in ("claude", "kilo", "opencode"))
    # Claude Code 2.1.296: a command hook without its own timeout gets 600 s (read in the
    # binary); LADO's turn-end hooks set theirs. The plugin of the OpenCode family waits for
    # the hook with no limit.
    # Its exit (SessionEnd) waits 1.5 s for a hook without one: LADO sets 4 s, so the hook's
    # one attempt of a notification (2 s) fits within it less LADO's reserves (1.5 s).
    events = ("UserPromptSubmit", "Stop", "StopFailure", "SessionEnd")
    limits = [claude.hook_limit(e) for e in events]
    assert limits == [600, 60, 60, 4]
    written = _claude_settings(repo)  # the hooks LADO writes
    for native in events:
        timeout = written[native][0]["hooks"][0].get("timeout", 600)
        assert timeout == claude.hook_limit(native)
    assert kilo.hook_limit("session.idle") is None
    assert opencode.hook_limit("chat.message") is None


def test_gitpaths_reads_no_git_as_outside_git(tmp_path, monkeypatch):
    from lado.providers import gitpaths

    monkeypatch.setenv("PATH", str(tmp_path))
    assert gitpaths.git_root(tmp_path) == Path(tmp_path.resolve().anchor)
    assert gitpaths.main_root(tmp_path) == tmp_path.resolve()
    assert gitpaths.folders(tmp_path) == base.GitFolders()


def test_gitpaths_reads_a_worktree_s_folders_as_each_alone(repo, monkeypatch):
    from lado.providers import gitpaths

    worktree = repo / "wt"
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", str(worktree)], check=True)
    alone = {
        "top": gitpaths.rev_parse(worktree, "--show-toplevel"),
        "git_dir": gitpaths.rev_parse(worktree, "--git-dir"),
        "common_dir": gitpaths.rev_parse(worktree, "--git-common-dir"),
    }
    calls = []
    real = gitpaths.rev_parse
    monkeypatch.setattr(gitpaths, "rev_parse", lambda *a: calls.append(a) or real(*a))
    assert gitpaths.folders(worktree) == base.GitFolders(**alone)
    assert len(calls) == 1
    # In a git folder there is no work tree: what can be asked is asked alone.
    found = gitpaths.folders(repo / ".git")
    assert found.top is None and found.common_dir == str((repo / ".git").resolve())


# A Claude agent on a model server.

CLAUDE_MODEL = "qwen3-8b"
CLAUDE_SERVER = dataclasses.replace(
    GATEWAY,
    models=((CLAUDE_MODEL, "Шлюз Qwen"),),
)
CLAUDE_KEYLESS = dataclasses.replace(CLAUDE_SERVER, key_variable="", key=None)


def _claude_launch(repo, servers=(), model=None):
    sess = state.Session("s", str(repo), None, provider="claude")
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, "claude")
    spec = providers.AgentSpec("the role", model=model, servers=servers)
    launch = agent_helpers.provider_launch(providers.get("claude"), agent, sess, spec)
    settings = json.loads(Path(launch.argv[launch.argv.index("--settings") + 1]).read_text())
    return launch, settings


def _server_env(server_root, model, **more):
    return {
        "ANTHROPIC_BASE_URL": server_root,
        base.MODEL_SERVER: "bbbb2222",
        "ANTHROPIC_DEFAULT_MODEL": model,
        "ANTHROPIC_SMALL_FAST_MODEL": model,
        "ANTHROPIC_API_KEY": "",
        "ANTHROPIC_AUTH_TOKEN": "",
        "ANTHROPIC_CUSTOM_HEADERS": "",
        "CLAUDE_CODE_OAUTH_TOKEN": "",
        "CLAUDE_CODE_USE_BEDROCK": "",
        "CLAUDE_CODE_USE_VERTEX": "",
        "CLAUDE_CODE_USE_FOUNDRY": "",
        "CLAUDE_CODE_USE_ANTHROPIC_AWS": "",
        "CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD": "",
        "CLAUDE_CODE_USE_MANTLE": "",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS": "1",
        "CLAUDE_CODE_ATTRIBUTION_HEADER": "0",
        "CLAUDE_CODE_MAX_RETRIES": "7",
        "CLAUDE_CODE_EFFORT_LEVEL": "auto",
        **more,
    }


def test_a_claude_agent_on_a_server_has_it_in_its_own_settings(repo):
    launch, settings = _claude_launch(repo, (CLAUDE_SERVER,), CLAUDE_MODEL)
    assert settings["env"] == _server_env("https://llm.example.com", CLAUDE_MODEL)
    assert settings["apiKeyHelper"] == "printenv LADO_MODEL_KEY_BBBB2222"
    assert settings["availableModels"] == [CLAUDE_MODEL]
    assert launch.argv[launch.argv.index("--model") + 1] == CLAUDE_MODEL
    assert launch.model == state.Choice(CLAUDE_MODEL, state.SESSION)


def test_what_claude_code_hands_its_children_is_named_as_the_launch_s(repo):
    """It gives the `env` of its settings to the processes it starts, `lado mcp` among them."""
    launch, settings = _claude_launch(repo, (CLAUDE_SERVER,), CLAUDE_MODEL)
    assert set(launch.cli_env) == set(settings["env"])
    launch, _ = _claude_launch(repo, (), "opus")
    assert launch.cli_env == ()


def test_a_claude_agent_on_a_server_with_no_key_sends_a_placeholder(repo):
    launch, settings = _claude_launch(repo, (CLAUDE_KEYLESS,), CLAUDE_MODEL)
    assert settings["apiKeyHelper"] == "echo no-key"
    assert launch.env == {"LADO_MODEL_SERVER": "bbbb2222", "ANTHROPIC_UNIX_SOCKET": ""}


def test_a_known_context_goes_to_a_claude_agent(repo):
    server = dataclasses.replace(CLAUDE_SERVER, limits={CLAUDE_MODEL: base.Limit(65536)})
    _, settings = _claude_launch(repo, (server,), CLAUDE_MODEL)
    assert settings["env"] == _server_env(
        "https://llm.example.com",
        CLAUDE_MODEL,
        CLAUDE_CODE_MAX_CONTEXT_TOKENS="65536",
        CLAUDE_CODE_MAX_OUTPUT_TOKENS="8192",
    )


@pytest.mark.parametrize(
    ("limit", "output"),
    [
        (base.Limit(131072), "16384"),
        (base.Limit(262144), "16384"),
        (base.Limit(1048576, 943717), "16384"),
        (base.Limit(131071), "8192"),
        (base.Limit(16000), "4000"),
        (base.Limit(65536, 2048), "2048"),
        (base.Limit(65536, 32000), "16384"),
    ],
)
def test_a_claude_agent_s_output_leaves_room_in_a_known_context(repo, limit, output):
    server = dataclasses.replace(CLAUDE_SERVER, limits={CLAUDE_MODEL: limit})
    _, settings = _claude_launch(repo, (server,), CLAUDE_MODEL)
    assert settings["env"]["CLAUDE_CODE_MAX_OUTPUT_TOKENS"] == output


@pytest.mark.parametrize(
    ("limit", "window"),
    [
        (base.Limit(131072), "114688"),
        (base.Limit(262144), "245760"),
        (base.Limit(131071), None),
        (base.Limit(65536, 32000), None),
    ],
)
def test_a_large_context_compacts_where_the_output_still_fits(repo, limit, window):
    server = dataclasses.replace(CLAUDE_SERVER, limits={CLAUDE_MODEL: limit})
    _, settings = _claude_launch(repo, (server,), CLAUDE_MODEL)
    assert settings["env"].get("CLAUDE_CODE_AUTO_COMPACT_WINDOW") == window


def test_a_claude_agent_on_a_server_may_use_lado_s_tools(repo):
    _, settings = _claude_launch(repo, (CLAUDE_SERVER,), CLAUDE_MODEL)
    assert settings["permissions"]["allow"] == ["mcp__lado__*"]
    assert settings["permissions"]["deny"] == claude_provider.BUILT_IN_MESSAGING


def test_a_provider_finds_no_problem_in_a_login_value_by_default():
    codex = providers.get("codex")
    for variable in codex.login_variables:
        assert codex.login_value_problem(variable, "anything at all") is None


NOT_A_TOKEN = (
    "This is not a Claude subscription token: a token starts with sk-ant-oat01-. Run claude "
    "setup-token and paste the whole token it prints."
)
NOT_A_KEY = (
    "This is not an Anthropic API key: a key starts with sk-ant-api03-. Create one at "
    "console.anthropic.com → API keys and paste it whole."
)
KEY_AS_TOKEN = (
    "This is an API key (sk-ant-api03-…), not a subscription token: to pay per use with it, "
    "choose “Pay per use — API billing”."
)
TOKEN_AS_KEY = (
    "This is a subscription token (sk-ant-oat01-…), not an API key: to use your subscription, "
    "choose “Subscription — Claude Pro or Max”."
)
BROKEN = (
    "This token or key has characters it cannot have (a space or a line break?): copy it "
    "again as one line."
)


@pytest.mark.parametrize(
    ("variable", "value", "problem"),
    [
        (claude_provider.TOKEN, "sk-ant-oat01-canary_Tail-9", None),
        (claude_provider.TOKEN, "sk-ant-oat02-canaryTail", None),
        ("ANTHROPIC_API_KEY", "sk-ant-api03-canary_Tail-9", None),
        ("ANTHROPIC_API_KEY", "sk-ant-api04-canaryTail", None),
        (claude_provider.TOKEN, "sk-ant-api03-canaryTail", KEY_AS_TOKEN),
        (claude_provider.TOKEN, "sk-ant-api03-canary Tail", KEY_AS_TOKEN),
        ("ANTHROPIC_API_KEY", "sk-ant-oat01-canaryTail", TOKEN_AS_KEY),
        (claude_provider.TOKEN, "canaryTail" * 9, NOT_A_TOKEN),
        ("ANTHROPIC_API_KEY", "canaryTail" * 9, NOT_A_KEY),
        (claude_provider.TOKEN, "sk-ant-oat01-canary Tail", BROKEN),
        (claude_provider.TOKEN, "sk-ant-oat01-canary\nTail", BROKEN),
        ("ANTHROPIC_API_KEY", "sk-ant-api03-canary+Tail", BROKEN),
        ("OTHER", "canaryTail", None),
    ],
)
def test_claude_code_checks_the_format_of_a_pasted_login(variable, value, problem):
    found = providers.get("claude").login_value_problem(variable, value)
    assert found == problem
    assert "canary" not in (found or "")


def test_a_claude_agent_on_a_built_in_model_has_nothing_of_a_server(repo, lado_home):
    launch, settings = _claude_launch(repo, (), "opus")
    assert launch.env == {}
    assert set(settings) == {"hooks", "permissions", "enableAllProjectMcpServers"}
    assert "CLAUDE_CODE_EFFORT_LEVEL" not in json.dumps(settings)
    config = lado_home / "agents" / "s" / "w1"
    assert launch.argv == [
        "claude",
        "--mcp-config",
        str(config / "mcp.json"),
        "--settings",
        str(config / "settings.json"),
        "--append-system-prompt-file",
        str(config / "prompt.md"),
        "--model",
        "opus",
    ]


def test_claude_code_needs_no_login_on_a_server():
    claude = providers.get("claude")
    assert claude.needs_login({})
    assert not claude.needs_login({base.MODEL_SERVER: "bbbb2222"})


def test_a_claude_agent_with_no_config_is_on_no_server(repo):
    agent = state.Agent("s", "w9", "worker", str(repo), None, None, state.STOPPED, "claude")
    assert providers.get("claude").launched_on(agent) is None


def test_a_launch_records_the_key_id_of_its_token_in_its_config_folder(repo, lado_home):
    """agent_token.key_gone tells a key gone from an invented key id by it."""
    agent = state.Agent("s", "w1", "worker", str(repo), None, None, state.STARTING, "kilo")
    token = base.agent_env(agent)[agent_token.VARIABLE]
    record = base.config_path(agent) / agent_token.KEY_RECORD
    assert record.read_text() == token.split(".")[1]


# What each CLI's list of models rests on (Provider.model_list_sources, lado.model_lists).


def test_opencode_family_list_sources_by_xdg_and_home():
    home = {"HOME": "/home/u"}
    assert providers.get("opencode").model_list_sources(home) == (
        Path("/home/u/.config/opencode"),
        Path("/home/u/.config/opencode/config.json"),
        Path("/home/u/.config/opencode/opencode.json"),
        Path("/home/u/.config/opencode/opencode.jsonc"),
        Path("/home/u/.local/share/opencode/auth.json"),
        Path("/home/u/.cache/opencode/models.json"),
    )
    xdg = {
        **home,
        "XDG_CONFIG_HOME": "/x/config",
        "XDG_DATA_HOME": "/x/data",
        "XDG_CACHE_HOME": "/x/cache",
        "KILO_CONFIG": "/x/mine.json",
        "KILO_CONFIG_DIR": "/x/dir",
    }
    assert providers.get("kilo").model_list_sources(xdg) == (
        Path("/x/config/kilo"),
        Path("/x/config/kilo/config.json"),
        Path("/x/config/kilo/kilo.json"),
        Path("/x/config/kilo/kilo.jsonc"),
        Path("/x/data/kilo/auth.json"),
        Path("/x/cache/kilo/models.json"),
        Path("/x/mine.json"),
        Path("/x/dir"),
        Path("/x/dir/config.json"),
        Path("/x/dir/kilo.json"),
        Path("/x/dir/kilo.jsonc"),
    )


def test_codex_list_sources_in_its_home():
    codex = providers.get("codex")
    assert codex.model_list_sources({"HOME": "/home/u"}) == (
        Path("/home/u/.codex/config.toml"),
        Path("/home/u/.codex/auth.json"),
        Path("/home/u/.codex/models_cache.json"),
    )
    assert codex.model_list_sources({"HOME": "/home/u", "CODEX_HOME": "/c"})[0] == Path(
        "/c/config.toml"
    )


def test_claude_code_list_rests_on_its_program_alone():
    assert providers.get("claude").model_list_sources({"HOME": "/home/u"}) == ()
