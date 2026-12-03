"""`lado hook` in two halves in one process: the client (lado.hook_entry, lado.agent_client)
reads the event, takes a read-only agent's fingerprint from its arguments, prints and
confirms the print; the server (lado.agent_api) checks the token and the launch and answers.
"""

import dataclasses
import json
import shlex
import time
import traceback

import agent_helpers
import pytest
from test_read_only_hooks import _baseline, _events, _tree, quiet  # noqa: F401 (a fixture)

from lado import (
    agent_api,
    agent_client,
    agent_token,
    cli,
    fingerprint,
    hook_entry,
    hooks,
    interpreter,
    providers,
    runtime,
    state,
)
from lado.agent_client import HookCall
from lado.providers import base


def _journal(home):
    path = home / "errors.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def _call(native, agent, instance, payload="{}", snapshot=None):
    return HookCall(native, "s", agent, instance, payload, time.monotonic(), time.time(), snapshot)


def _token(agent):
    return agent_token.mint("s", agent, state.get_agent("s", agent).instance)


@pytest.fixture
def lead(repo, fake_tmux):
    """Session "s" on Claude Code with a worker w1; the supervisor's turn has started."""
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    agent_helpers.forget_tasks("s")
    instance = state.get_agent("s", "supervisor").instance
    assert (
        agent_api.hook_event(
            _token("supervisor"), _call("UserPromptSubmit", "supervisor", instance)
        )
        is None
    )
    return instance


def _stop_with_a_report(instance):
    runtime.send_message("s", "w1", "supervisor", "report")
    call = _call("Stop", "supervisor", instance)
    return call, agent_api.hook_event(_token("supervisor"), call)


def test_a_token_of_another_launch_is_refused_before_any_state_is_read(
    lead, lado_home, monkeypatch
):
    other = agent_token.mint("s", "w1", state.get_agent("s", "w1").instance)

    def no_reads(*args):
        raise AssertionError("the agent's row was read")

    monkeypatch.setattr(state, "get_agent", no_reads)
    assert agent_api.hook_event(other, _call("Stop", "supervisor", lead)) is None
    log = (lado_home / "hooks.log").read_text()
    assert "hook s/supervisor: agent token refused: another launch" in log
    assert other not in log


def test_an_earlier_launch_changes_nothing(lead):
    before = state.get_agent("s", "supervisor").status
    call = _call("Stop", "supervisor", "an-earlier-instance")
    assert agent_api.hook_event(None, call) is None
    assert state.get_agent("s", "supervisor").status == before


def test_without_lado_db_nothing_is_made(lado_home):
    assert agent_api.hook_event(None, _call("Stop", "supervisor", "i")) is None
    assert not lado_home.exists()


def test_a_turn_end_answers_with_the_queue_marked_printed_only_once_confirmed(lead):
    call, answer = _stop_with_a_report(lead)
    assert json.loads(answer.output) == {"decision": "block", "reason": "[from w1] report"}
    assert (answer.provider, answer.where) == ("claude", "turn_end")
    [report] = state.list_messages("s")
    assert report.printed_at is None
    agent_api.hook_done(_token("supervisor"), call, answer, None)
    [report] = state.list_messages("s")
    assert report.printed_at is not None


def test_a_print_that_fails_is_journaled_and_its_messages_wait_to_be_typed_in(lead, lado_home):
    call, answer = _stop_with_a_report(lead)
    agent_api.hook_done(_token("supervisor"), call, answer, OSError("broken pipe"))
    assert "OSError: broken pipe" in (lado_home / "hooks.log").read_text()
    [line] = _journal(lado_home)
    assert (line["where"], line["type"]) == ("hook:turn_end", "OSError")
    [report] = state.list_messages("s")
    assert (report.channel, report.printed_at) == (state.TYPED, None)


def test_the_client_prints_then_confirms(lead, monkeypatch, capsys):

    runtime.send_message("s", "w1", "supervisor", "report")
    monkeypatch.setenv(agent_client.TOKEN_VARIABLE, _token("supervisor"))
    monkeypatch.setattr("sys.stdin.read", lambda: "{}")
    assert hook_entry.main("Stop", "s", "supervisor", lead) == 0
    assert json.loads(capsys.readouterr().out)["reason"] == "[from w1] report"
    [report] = state.list_messages("s")
    assert report.printed_at is not None


# The read-only agent's fingerprint in the client.


def _no_git(*args):
    raise AssertionError("the server half took a fingerprint of its own")


def _handle(event, agent, snapshot, payload=None):
    claude = providers.get("claude")
    neutral = claude.parse_event(event, json.dumps(payload or {}))
    return hooks.handle(claude, neutral, "s", agent, None, snapshot)


def _repo():
    return state.get_session("s").repo


@pytest.mark.usefixtures("quiet")
def test_the_client_s_snapshot_is_the_fingerprint_of_its_folder_and_repository():
    tree = _tree("r1")
    taken = agent_client.take_snapshot(tree, _repo(), None, time.monotonic())
    assert taken == {"fingerprint": fingerprint.take(tree, _repo(), fingerprint.BUDGET)}


@pytest.mark.usefixtures("quiet")
def test_a_snapshot_with_no_time_left_in_the_hook_runs_no_git(monkeypatch):
    monkeypatch.setattr(fingerprint, "take", _no_git)
    reserved = agent_client.STARTUP_RESERVE + agent_client.QUEUE_RESERVE
    limit = reserved + fingerprint.MIN_BUDGET / 2
    taken = agent_client.take_snapshot(_tree("r1"), _repo(), limit, time.monotonic())
    assert taken == {"failed": "no time left in the hook"}


@pytest.mark.usefixtures("quiet")
def test_a_snapshot_whose_git_fails_says_why(monkeypatch):
    def slow(*args):
        raise fingerprint.FingerprintError("git took longer than 2 s")

    monkeypatch.setattr(fingerprint, "take", slow)
    taken = agent_client.take_snapshot(_tree("r1"), _repo(), 60, time.monotonic())
    assert taken == {"failed": "git took longer than 2 s"}


@pytest.mark.usefixtures("quiet")
def test_with_the_client_s_snapshots_the_server_takes_none_and_tells_the_change(monkeypatch):
    tree, repo = _tree("r1"), _repo()
    start = agent_client.take_snapshot(tree, repo, None, time.monotonic())
    open(f"{tree}/notes.md", "w").write("x\n")
    end = agent_client.take_snapshot(tree, repo, None, time.monotonic())
    monkeypatch.setattr(fingerprint, "take", _no_git)
    _handle("UserPromptSubmit", "r1", start, {"prompt": "go"})
    assert _baseline("r1") == {"state": "open", "fingerprint": start["fingerprint"]}
    _handle("Stop", "r1", end)
    assert _events(state.REPO_CHANGED) == ["new: notes.md"]
    assert _baseline("r1") == {"state": "closed", "fingerprint": end["fingerprint"]}


@pytest.mark.usefixtures("quiet")
def test_a_snapshot_that_failed_in_the_client_is_a_failed_check(monkeypatch, lado_home):
    monkeypatch.setattr(fingerprint, "take", _no_git)
    _handle("UserPromptSubmit", "r1", {"failed": "git took longer than 2 s"}, {"prompt": "go"})
    assert _events(state.REPO_CHECK_FAILED) == ["git took longer than 2 s"]
    assert _baseline("r1") == {"state": "closed", "fingerprint": None}
    assert "could not check r1's repository" in (lado_home / "hooks.log").read_text()


@pytest.mark.usefixtures("quiet")
def test_a_hook_with_read_only_takes_the_fingerprint_in_the_client_before_the_server(
    monkeypatch,
):
    order, snapshots = [], []
    take, hook_event, handle = fingerprint.take, agent_api.hook_event, hooks.handle

    def taking(*args):
        order.append("fingerprint")
        return take(*args)

    def serving(*args):
        order.append("server")
        return hook_event(*args)

    def handling(*args):
        snapshots.append(args[5])
        return handle(*args)

    monkeypatch.setattr(fingerprint, "take", taking)
    monkeypatch.setattr(agent_api, "hook_event", serving)
    monkeypatch.setattr(hooks, "handle", handling)
    monkeypatch.setenv(agent_client.TOKEN_VARIABLE, _token("r1"))
    monkeypatch.setattr("sys.stdin.read", lambda: json.dumps({"prompt": "go"}))
    instance = state.get_agent("s", "r1").instance
    assert (
        hook_entry.main("UserPromptSubmit", "s", "r1", instance, (_tree("r1"), _repo()), 600) == 0
    )
    assert order == ["fingerprint", "server"]
    [snapshot] = snapshots
    assert _baseline("r1") == {"state": "open", "fingerprint": snapshot["fingerprint"]}


@pytest.mark.usefixtures("quiet")
def test_an_unexpected_error_of_the_client_s_fingerprint_still_starts_the_turn(monkeypatch):
    """E.g. git's output not in the locale's encoding: a failed check, never a lost turn."""

    def broken(*args):
        raise ValueError("not text")

    runtime.send_message("s", "supervisor", "r1", "look")
    [message] = [m for m in state.list_messages("s") if m.recipient == "r1"]
    monkeypatch.setattr(fingerprint, "take", broken)
    monkeypatch.setenv(agent_client.TOKEN_VARIABLE, _token("r1"))
    prompt = runtime.format_message(message)
    monkeypatch.setattr("sys.stdin.read", lambda: json.dumps({"prompt": prompt}))
    instance = state.get_agent("s", "r1").instance
    assert (
        hook_entry.main("UserPromptSubmit", "s", "r1", instance, (_tree("r1"), _repo()), 600) == 0
    )
    assert state.get_agent("s", "r1").status == state.BUSY
    [message] = [m for m in state.list_messages("s") if m.recipient == "r1"]
    assert message.state == state.DELIVERED
    assert _events(state.REPO_CHECK_FAILED) == ["ValueError: not text"]


# The arguments that carry what the client's fingerprint needs.


def _entry_argv(cli, agent, event):
    """Every hook's argv: the light entry, the ids, the event's class and the CLI's limit."""
    ids = ("--session", agent.session, "--agent", agent.name, "--instance", agent.instance)
    argv = interpreter.run_module("lado.hook_entry", event, *ids)
    argv += ["--class", base.event_class(cli, event)]
    if (limit := cli.hook_limit(event)) is not None:
        argv += ["--limit", f"{limit:g}"]
    return argv


@pytest.mark.usefixtures("quiet")
@pytest.mark.parametrize("name", ["claude", "codex", "kilo", "opencode"])
def test_every_hook_has_its_class_and_limit_and_a_read_only_turn_s_its_folder_and_repo(name):
    cli = providers.get(name)
    reviewer = dataclasses.replace(state.get_agent("s", "r1"), provider=name)
    developer = dataclasses.replace(state.get_agent("s", "d1"), provider=name)
    turn = 0
    for event, neutral in cli.events.items():
        assert base.hook_argv(developer, event) == _entry_argv(cli, developer, event)
        argv = base.hook_argv(reviewer, event)
        if neutral not in (providers.PROMPT_SUBMIT, providers.TURN_END):
            assert argv == _entry_argv(cli, reviewer, event)
            continue
        turn += 1
        assert argv == [*_entry_argv(cli, reviewer, event), "--read-only", reviewer.cwd, _repo()]
    assert turn >= 2  # its turn's start and end


@pytest.mark.usefixtures("quiet")
def test_a_codex_stop_hook_s_argv():
    developer = dataclasses.replace(state.get_agent("s", "d1"), provider="codex")
    ids = ["--session", "s", "--agent", "d1", "--instance", developer.instance]
    assert base.hook_argv(developer, "Stop") == interpreter.run_module(
        "lado.hook_entry", "Stop", *ids, "--class", "needs_answer", "--limit", "60"
    )


@pytest.mark.usefixtures("quiet")
def test_a_folder_with_a_space_survives_the_hook_command():
    reviewer = dataclasses.replace(state.get_agent("s", "r1"), cwd="/a folder/r1")
    command = base.hook_command(reviewer, "Stop")
    assert shlex.split(command)[-3:] == ["--read-only", "/a folder/r1", _repo()]


def test_lado_hook_hands_its_arguments_to_the_client(monkeypatch):
    """The previous argv through lado.cli, and the new one with its class."""
    calls = []
    monkeypatch.setattr(hook_entry, "main", lambda *args: calls.append(args) or 0)
    ids = ["--session", "s", "--agent", "a", "--instance", "i"]
    assert cli.main(["hook", "Stop", *ids, "--read-only", "/w", "/r", "--limit", "600"]) == 0
    assert cli.main(["hook", "Stop", *ids]) == 0
    assert cli.main(["hook", "Stop", *ids, "--class", "needs_answer", "--limit", "60"]) == 0
    assert calls == [
        ("Stop", "s", "a", "i", ("/w", "/r"), 600.0, None),
        ("Stop", "s", "a", "i", None, None, None),
        ("Stop", "s", "a", "i", None, 60.0, "needs_answer"),
    ]


def test_the_hook_s_entry_hands_its_arguments_to_the_client(monkeypatch):
    calls = []
    monkeypatch.setattr(hook_entry, "main", lambda *args: calls.append(args) or 0)
    ids = ["--session", "s", "--agent", "a", "--instance", "i"]
    argv = ["Stop", *ids, "--class", "needs_answer", "--limit", "600", "--read-only", "/w", "/r"]
    assert hook_entry.run(argv) == 0
    assert hook_entry.run(["Notification", *ids, "--class", "notification"]) == 0
    assert calls == [
        ("Stop", "s", "a", "i", ("/w", "/r"), 600.0, "needs_answer"),
        ("Notification", "s", "a", "i", None, None, "notification"),
    ]


def test_a_hook_run_has_one_event_id(lead, monkeypatch):
    """Made once per run of the hook, the same in its event and its confirmation; another
    run, another id."""
    seen = []
    answer = agent_client.Answer("go on", "claude", "turn_end")
    monkeypatch.setattr(agent_client, "hook_event", lambda token, call: seen.append(call) or answer)
    monkeypatch.setattr(agent_client, "hook_done", lambda token, call, *rest: seen.append(call))
    monkeypatch.setattr("sys.stdin.read", lambda: "{}")
    assert hook_entry.main("Stop", "s", "supervisor", lead, None, 60, "needs_answer") == 0
    assert hook_entry.main("Stop", "s", "supervisor", lead, None, 60, "needs_answer") == 0
    ids = [call.event_id for call in seen]
    assert ids[0] == ids[1] != ids[2] == ids[3]
    assert all(len(i) == 32 and int(i, 16) >= 0 for i in ids)
    assert {(call.kind, call.limit) for call in seen} == {("needs_answer", 60)}


# One transaction per event (G4): effects on lado.db commit together, and tmux typing and
# the agent's files follow the commit.


class _Death(BaseException):
    """The stand-in for the process's death in the middle of a hook event."""


def _failed_turn_with_a_report(lead, fake_tmux, monkeypatch, raised):
    """The supervisor's turn ends on an overload (its queue typed in: Claude Code ignores
    StopFailure's output) with w1's report queued; the sweep after the hand-over raises
    `raised`."""
    runtime.send_message("s", "w1", "supervisor", "report")

    def sweep(*args, **kwargs):
        raise raised("in the middle")

    monkeypatch.setattr(runtime, "sweep", sweep)
    fake_tmux.clear()
    payload = json.dumps({"error": "overloaded"})
    return agent_api.hook_event(
        _token("supervisor"), _call("StopFailure", "supervisor", lead, payload)
    )


def _typed(fake_tmux) -> list[str]:
    return [call[3] for call in fake_tmux if call[0] == "send_text"]


def test_a_death_in_the_middle_of_an_event_keeps_nothing(lead, fake_tmux, monkeypatch):
    with pytest.raises(_Death):
        _failed_turn_with_a_report(lead, fake_tmux, monkeypatch, _Death)
    assert state.get_agent("s", "supervisor").status == state.BUSY
    [report] = state.list_messages("s")
    assert report.state == state.PENDING
    assert state.get_agent("s", "supervisor").resume_at is None
    assert _typed(fake_tmux) == []


def test_an_error_in_the_middle_of_an_event_keeps_what_it_did(
    lead, fake_tmux, monkeypatch, lado_home
):
    assert _failed_turn_with_a_report(lead, fake_tmux, monkeypatch, ValueError) is None
    assert state.get_agent("s", "supervisor").status == state.BUSY  # busy with the report
    [report] = state.list_messages("s")
    assert (report.state, report.channel) == (state.SENT, state.TYPED)
    assert _typed(fake_tmux) == [runtime.format_messages([report])]
    assert "ValueError: in the middle" in (lado_home / "hooks.log").read_text()
    assert [line["type"] for line in _journal(lado_home)] == ["ValueError"]


def test_the_hand_over_is_typed_after_its_transaction_committed(lead, fake_tmux, monkeypatch):
    import sqlite3

    seen = []

    def send_text(session, agent, text):
        with sqlite3.connect(state.home() / "lado.db") as db:  # another connection's view
            seen.append(db.execute("SELECT state FROM messages").fetchall())

    runtime.send_message("s", "w1", "supervisor", "report")
    monkeypatch.setattr(runtime.tmux, "send_text", send_text)
    payload = json.dumps({"error": "overloaded"})
    agent_api.hook_event(_token("supervisor"), _call("StopFailure", "supervisor", lead, payload))
    assert seen == [[(state.SENT,)]]


def test_an_event_s_transaction_opens_no_second_connection(lead, monkeypatch):
    """Every event of Claude Code's: a state call inside the transaction that opened its own
    connection would wait for the transaction's write lock."""
    claude = providers.get("claude")
    real, second = state._open, []

    def guarded():
        if getattr(state._ambient, "conn", None) is not None:  # hook_event catches a raise
            second.append(traceback.format_stack()[-2])
        return real()

    monkeypatch.setattr(state, "_open", guarded)
    monkeypatch.setattr(hooks, "MCP_READY_TIMEOUT", 0.05)
    natives = sorted(claude.events, key=lambda n: claude.events[n] == providers.SESSION_END)
    for native in natives:
        runtime.send_message("s", "w1", "supervisor", f"before {native}")
        call = _call(native, "supervisor", lead, json.dumps({"prompt": "go", "error": "x"}))
        agent_api.hook_event(_token("supervisor"), call)
    assert second == []
    assert state.get_agent("s", "supervisor").status == state.STOPPED
