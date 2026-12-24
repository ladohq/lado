"""`lado hook` in two halves in one test process: the client (lado.hook_entry, lado.agent_client)
reads the event, takes a read-only agent's fingerprint from its arguments, prints and
confirms the print; the server (lado.agent_api, behind the Agent API's entry in this process
where a test runs the client: agent_api_here) checks the token and the launch and answers.
"""

import contextlib
import dataclasses
import json
import shlex
import sqlite3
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
    model_settings,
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


def _remove_keys():
    for key in agent_token.keys_dir().iterdir():
        key.unlink()


def _hooks_refused(agent="w1"):
    return [e for e in state.list_events("s") if e.agent == agent and e.kind == "hooks_refused"]


def test_a_hook_whose_key_is_gone_marks_its_launch_once(lead, lado_home, fake_tmux):
    w1 = state.get_agent("s", "w1")
    state.set_status("s", "w1", state.IDLE)
    runtime.send_message("s", "supervisor", "w1", "ping")  # typed into w1's window
    token = _token("w1")
    _remove_keys()
    assert agent_api.hook_event(token, _call("UserPromptSubmit", "w1", w1.instance)) is None
    [notice] = _hooks_refused()
    assert notice.detail == runtime.refused_notice("w1", runtime.KEY_GONE)
    [ping] = [m for m in state.list_messages("s") if m.summary == "ping"]
    assert ping.state == state.FAILED
    # Its sender is told after the commit, once: typed into the supervisor's window.
    told = [m for m in state.list_messages("s") if m.sender == state.LADO]
    assert [m.summary for m in told] == [
        f"message #{ping.id} to w1 not delivered: LADO refuses w1's hooks: ping"
    ]
    assert [line["where"] for line in _journal(lado_home)] == ["hook:token"]
    # The next refused hook of the launch finds the mark: no event, no line in the journal.
    assert agent_api.hook_event(token, _call("Stop", "w1", w1.instance)) is None
    agent_api.hook_done(token, _call("Stop", "w1", w1.instance), None, None)
    assert len(_hooks_refused()) == 1
    assert len(_journal(lado_home)) == 1
    assert len(told) == len([m for m in state.list_messages("s") if m.sender == state.LADO])


def test_a_marked_launch_s_hooks_change_nothing_when_its_key_is_back(lead, fake_tmux):
    """The mark holds until the next launch: a key file put back changes nothing."""
    w1 = state.get_agent("s", "w1")
    state.set_status("s", "w1", state.IDLE)
    runtime.send_message("s", "supervisor", "w1", "ping")  # typed into w1's window
    token = _token("w1")
    keys = {key: key.read_bytes() for key in agent_token.keys_dir().iterdir()}
    _remove_keys()
    assert agent_api.hook_event(token, _call("UserPromptSubmit", "w1", w1.instance)) is None
    for key, data in keys.items():
        key.write_bytes(data)
    for native in ("UserPromptSubmit", "Stop"):
        call = _call(native, "w1", w1.instance, json.dumps({"prompt": "[from supervisor] ping"}))
        assert agent_api.hook_event(token, call) is None
        agent_api.hook_done(token, call, None, None)
    assert state.get_agent("s", "w1").status == state.WAITING
    assert runtime.status_reason("s", "w1") == runtime.refused_notice("w1", runtime.KEY_GONE)
    [ping] = [m for m in state.list_messages("s") if m.summary == "ping"]
    assert ping.state == state.FAILED
    assert state.get_agent("s", "w1").seen_at == w1.seen_at


def test_an_invented_key_id_or_an_earlier_launch_marks_nothing(lead, lado_home):
    w1 = state.get_agent("s", "w1")
    version, key_id, payload, mac = _token("w1").split(".")
    forged = ".".join((version, "0" * 16 if key_id != "0" * 16 else "1" * 16, payload, mac))
    assert agent_api.hook_event(forged, _call("Stop", "w1", w1.instance)) is None
    earlier = agent_token.mint("s", "w1", "earlier")
    _remove_keys()
    assert agent_api.hook_event(earlier, _call("Stop", "w1", "earlier")) is None
    assert _hooks_refused() == []
    assert [line["where"] for line in _journal(lado_home)] == ["hook:token", "hook:token"]


def test_a_refused_lado_mcp_marks_nothing(lead):
    w1 = state.get_agent("s", "w1")
    token = _token("w1")
    _remove_keys()
    call = agent_client.McpCall("s", "w1", w1.instance)
    assert agent_api.mcp_refusal(token, call).startswith("unknown key")
    assert _hooks_refused() == []


def test_marking_never_breaks_the_hook(lead, lado_home, monkeypatch):
    w1 = state.get_agent("s", "w1")
    token = _token("w1")
    _remove_keys()

    def broken(*args):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(state, "mark_refused", broken)
    assert agent_api.hook_event(token, _call("Stop", "w1", w1.instance)) is None
    assert {line["where"] for line in _journal(lado_home)} == {"agent-api:mark", "hook:token"}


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


def _stop_then_another_batch(lead):
    """The supervisor's turn end hands w1's report over by its output; the turn goes on from
    it, and its next end hands "later" over the same way, before the first hook's
    confirmation comes."""
    call, answer = _stop_with_a_report(lead)
    state.confirm_channel("s", "supervisor", state.HOOK_OUTPUT)  # the turn went on from it
    runtime.send_message("s", "w1", "supervisor", "later")
    second = _call("Stop", "supervisor", lead)
    assert "later" in agent_api.hook_event(_token("supervisor"), second).output
    return call, answer


def _by_summary() -> dict:
    return {m.summary: m for m in state.list_messages("s")}


def test_an_answer_carries_the_ids_of_the_messages_it_hands_over(lead):
    call, answer = _stop_with_a_report(lead)
    assert answer.messages == (_by_summary()["report"].id,)


def test_a_late_confirmation_marks_only_the_messages_its_answer_carried(lead):
    call, answer = _stop_then_another_batch(lead)
    agent_api.hook_done(_token("supervisor"), call, answer, None)
    later = _by_summary()["later"]
    assert (later.state, later.channel, later.printed_at) == (state.SENT, state.HOOK_OUTPUT, None)


def test_a_late_failure_makes_only_the_messages_its_answer_carried_typed(lead):
    call, answer = _stop_then_another_batch(lead)
    agent_api.hook_done(_token("supervisor"), call, answer, OSError("broken pipe"))
    assert _by_summary()["later"].channel == state.HOOK_OUTPUT


@pytest.mark.usefixtures("agent_api_here")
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
    neutral = claude.parse_event(event, json.dumps(payload or {}), base.HookLaunch.environment())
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
@pytest.mark.usefixtures("agent_api_here")
def test_a_hook_with_read_only_takes_the_fingerprint_in_the_client_before_the_server(
    monkeypatch,
):
    order, snapshots = [], []
    take, hook_event, handle = fingerprint.take, agent_api.hook_event, hooks.handle

    def taking(*args):
        order.append("fingerprint")
        return take(*args)

    def serving(*args, **kwargs):
        order.append("server")
        return hook_event(*args, **kwargs)

    def handling(*args, **kwargs):
        snapshots.append(args[5])
        return handle(*args, **kwargs)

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
@pytest.mark.usefixtures("agent_api_here")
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
    if cli.events[event] == providers.SESSION_END:
        argv.append("--stop")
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
@pytest.mark.parametrize(("name", "event"), [("claude", "SessionEnd"), ("opencode", "dispose")])
def test_an_agent_s_stop_hook_says_so(name, event):
    """The agent's stop (`--stop`): its event waits in the queue and starts no server."""
    developer = dataclasses.replace(state.get_agent("s", "d1"), provider=name)
    assert base.hook_argv(developer, event)[-1] == "--stop"
    assert "--stop" not in base.hook_argv(developer, "Stop" if name == "claude" else "tui.silent")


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
    assert cli.main(["hook", "SessionEnd", *ids, "--class", "notification", "--stop"]) == 0
    assert calls == [
        ("Stop", "s", "a", "i", ("/w", "/r"), 600.0, None, False),
        ("Stop", "s", "a", "i", None, None, None, False),
        ("Stop", "s", "a", "i", None, 60.0, "needs_answer", False),
        ("SessionEnd", "s", "a", "i", None, None, "notification", True),
    ]


def test_the_hook_s_entry_hands_its_arguments_to_the_client(monkeypatch):
    calls = []
    monkeypatch.setattr(hook_entry, "main", lambda *args: calls.append(args) or 0)
    ids = ["--session", "s", "--agent", "a", "--instance", "i"]
    argv = ["Stop", *ids, "--class", "needs_answer", "--limit", "600", "--read-only", "/w", "/r"]
    assert hook_entry.run(argv) == 0
    assert hook_entry.run(["Notification", *ids, "--class", "notification"]) == 0
    assert hook_entry.run(["SessionEnd", *ids, "--class", "notification", "--stop"]) == 0
    assert calls == [
        ("Stop", "s", "a", "i", ("/w", "/r"), 600.0, "needs_answer", False),
        ("Notification", "s", "a", "i", None, None, "notification", False),
        ("SessionEnd", "s", "a", "i", None, None, "notification", True),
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


# A turn's end from before the latest turn's start (its hook began earlier) changes nothing.


def _at(native, agent, at, payload=None):
    claude = providers.get("claude")
    neutral = claude.parse_event(native, json.dumps(payload or {}), base.HookLaunch.environment())
    return hooks.handle(claude, neutral, "s", agent, None, None, at=at)


def _late_lines(home) -> list[str]:
    log = home / "hooks.log"
    lines = log.read_text().splitlines() if log.exists() else []
    return [line for line in lines if "from before its latest turn's start" in line]


def test_a_turn_start_records_its_time(lead):
    _at("UserPromptSubmit", "w1", 100.0, {"prompt": "go"})
    assert state.get_agent("s", "w1").turn_at == 100.0


def test_a_turn_end_from_before_the_latest_turn_start_changes_nothing(lead, lado_home):
    _at("UserPromptSubmit", "w1", 100.0, {"prompt": "go"})
    runtime.send_message("s", "supervisor", "w1", "queued")
    seen = state.get_agent("s", "w1").seen_at
    told = len(state.list_messages("s"))
    error = {"error": "rate_limit"}
    assert _at("StopFailure", "w1", 99.0, error) is None
    assert _at("Stop", "w1", 99.5) is None
    w1 = state.get_agent("s", "w1")
    assert (w1.status, w1.seen_at, w1.resume_at) == (state.BUSY, seen, None)
    [queued] = [m for m in state.list_messages("s") if m.recipient == "w1"]
    assert queued.state == state.PENDING
    assert len(state.list_messages("s")) == told  # the lead is told nothing
    assert [e for e in state.list_events("s") if e.kind == state.TURN_ERROR] == []
    lines = _late_lines(lado_home)
    assert len(lines) == 2 and all("s/w1" in line for line in lines)
    assert "(1.000 s earlier)" in lines[0]


@pytest.mark.parametrize("at", [100.0, 101.0])
def test_a_turn_end_at_or_after_the_turn_start_hands_the_queue_over(lead, lado_home, at):
    _at("UserPromptSubmit", "w1", 100.0, {"prompt": "go"})
    runtime.send_message("s", "supervisor", "w1", "queued")
    output = _at("Stop", "w1", at)
    assert "queued" in json.loads(output)["reason"]
    assert _late_lines(lado_home) == []


def test_a_turn_end_with_no_turn_start_recorded_is_handled_as_before(lead, lado_home):
    state.set_status("s", "w1", state.BUSY)
    assert state.get_agent("s", "w1").turn_at is None
    runtime.send_message("s", "supervisor", "w1", "queued")
    assert "queued" in json.loads(_at("Stop", "w1", 1.0))["reason"]
    assert _late_lines(lado_home) == []


def test_the_server_half_dates_a_hook_by_its_start(lead, lado_home):
    instance = state.get_agent("s", "w1").instance
    prompt = json.dumps({"prompt": "go"})
    agent_api.hook_event(_token("w1"), _call("UserPromptSubmit", "w1", instance, prompt))
    turn_at = state.get_agent("s", "w1").turn_at
    assert turn_at is not None and abs(turn_at - time.time()) < 5
    late = dataclasses.replace(_call("Stop", "w1", instance), started=turn_at - 1)
    assert agent_api.hook_event(_token("w1"), late) is None
    assert len(_late_lines(lado_home)) == 1


@pytest.mark.parametrize("raised", [_Death, ValueError])
def test_an_event_s_id_is_kept_with_its_effects_or_not_at_all(lead, fake_tmux, monkeypatch, raised):
    """In the server (`in_server`): a death keeps neither the effects nor the id, and the id
    sent again is processed anew; an error keeps the effects before it with the id and no
    answer, so a repeat runs nothing a second time."""
    runtime.send_message("s", "w1", "supervisor", "report")
    monkeypatch.setattr(runtime, "sweep", lambda *a, **k: (_ for _ in ()).throw(raised("x")))
    payload = json.dumps({"error": "overloaded"})
    call = dataclasses.replace(_call("StopFailure", "supervisor", lead, payload), event_id="e" * 32)
    if raised is _Death:
        with pytest.raises(_Death):
            agent_api.hook_event(_token("supervisor"), call, in_server=True)
    else:
        assert agent_api.hook_event(_token("supervisor"), call, in_server=True) is None
    stored = state.stored_request("s", "supervisor", lead, "e" * 32, state.HOOK_REQUEST)
    [report] = state.list_messages("s")
    if raised is _Death:
        assert stored is None and report.state == state.PENDING
    else:
        assert json.loads(stored) == {"answer": None} and report.state == state.SENT


def _locked(where: str):
    """state.transaction whose BEGIN (`where` "begin") or COMMIT ("commit") fails as a busy
    or broken database does."""
    real = state.transaction

    @contextlib.contextmanager
    def failing():
        if where == "begin":
            raise sqlite3.OperationalError("database is locked")
        with real():
            yield
            raise sqlite3.OperationalError("disk I/O error")  # rolls the event back

    return failing


def _stop_with_a_report_in_server(lead):
    runtime.send_message("s", "w1", "supervisor", "report")
    return dataclasses.replace(_call("Stop", "supervisor", lead), event_id="f" * 32)


@pytest.mark.parametrize("where", ["begin", "commit"])
def test_in_the_server_a_transaction_that_fails_keeps_nothing_and_is_not_processed(
    lead, lado_home, monkeypatch, where
):
    call = _stop_with_a_report_in_server(lead)
    monkeypatch.setattr(state, "transaction", _locked(where))
    with pytest.raises(agent_api.NotProcessed):
        agent_api.hook_event(_token("supervisor"), call, in_server=True)
    assert state.stored_request("s", "supervisor", lead, "f" * 32, state.HOOK_REQUEST) is None
    assert state.get_agent("s", "supervisor").status == state.BUSY
    [report] = state.list_messages("s")
    assert report.state == state.PENDING
    assert [line["where"] for line in _journal(lado_home)] == ["server:agent-api"]


def test_in_the_server_a_failed_wait_before_the_transaction_is_not_processed(
    lead, lado_home, monkeypatch
):
    call = _stop_with_a_report_in_server(lead)

    def prepare(*args, **kwargs):
        raise RuntimeError("the fingerprint broke")

    monkeypatch.setattr(hooks, "prepare", prepare)
    with pytest.raises(agent_api.NotProcessed):
        agent_api.hook_event(_token("supervisor"), call, in_server=True)
    assert state.stored_request("s", "supervisor", lead, "f" * 32, state.HOOK_REQUEST) is None
    [report] = state.list_messages("s")
    assert report.state == state.PENDING
    assert [line["where"] for line in _journal(lado_home)] == ["server:agent-api"]


@pytest.mark.parametrize("where", ["begin", "commit"])
def test_in_one_process_a_transaction_that_fails_is_logged_as_before(
    lead, lado_home, monkeypatch, where
):
    call = _stop_with_a_report_in_server(lead)
    monkeypatch.setattr(state, "transaction", _locked(where))
    assert agent_api.hook_event(_token("supervisor"), call) is None
    assert [line["where"] for line in _journal(lado_home)] == ["hook:turn_end"]


# A queued event (lado.agent_queue), applied by the server when it reads the queue: nobody
# waits for its answer.


def test_a_queued_turn_end_types_the_queue_in_and_answers_nothing(lead, fake_tmux):
    runtime.send_message("s", "w1", "supervisor", "report")
    fake_tmux.clear()
    call = dataclasses.replace(_call("Stop", "supervisor", lead), event_id="d" * 32)
    assert agent_api.hook_event(_token("supervisor"), call, in_server=True, queued=True) is None
    [report] = state.list_messages("s")
    assert (report.state, report.channel) == (state.SENT, state.TYPED)
    assert _typed(fake_tmux) == [runtime.format_messages([report])]
    stored = state.stored_request("s", "supervisor", lead, "d" * 32, state.HOOK_REQUEST)
    assert json.loads(stored) == {"answer": None}


def test_a_queued_session_start_waits_for_no_mcp_server(lead, monkeypatch):
    def wait(*args, **kwargs):
        raise AssertionError("waited for LADO's MCP server")

    monkeypatch.setattr(hooks, "_wait_for_mcp", wait)
    state.set_status("s", "w1", state.STARTING)
    w1 = state.get_agent("s", "w1").instance
    call = _call("SessionStart", "w1", w1, json.dumps({"source": "startup"}))
    agent_api.hook_event(_token("w1"), call, in_server=True, queued=True)
    assert state.get_agent("s", "w1").status != state.STARTING


def test_a_queued_read_only_turn_without_a_snapshot_takes_no_fingerprint(lead, monkeypatch):
    me = dataclasses.replace(state.get_agent("s", "supervisor"), read_only=True)

    def snapshot(*args):
        raise AssertionError("took a fingerprint")

    monkeypatch.setattr(agent_client, "snapshot", snapshot)
    event = providers.get("claude").parse_event("Stop", "{}", base.HookLaunch.environment())
    prepared = hooks.prepare(providers.get("claude"), event, me, queued=True)
    assert prepared == {"failed": "its hook's event waited in the queue without a fingerprint"}


# The launch's data of an event (base.HookLaunch): the agent's environment in its process,
# what LADO recorded in the server, whose environment is no agent's.

ENV_CANARY = "sk-env-canary-0123"
KEPT_CANARY = "sk-kept-canary-4567"


def _refused_by_a_server(lead, in_server):
    """The supervisor's turn ends on a server's 401 that repeats both canaries; what the human
    is told, and the supervisor's resume."""
    said = f"API Error: 401 bad key {ENV_CANARY} {KEPT_CANARY}"
    payload = json.dumps({"error": "authentication_failed", "last_assistant_message": said})
    call = _call("StopFailure", "supervisor", lead, payload)
    agent_api.hook_event(_token("supervisor"), call, in_server=in_server)
    told = [m for m in state.list_messages("s") if m.recipient == state.HUMAN]
    return told, state.get_agent("s", "supervisor").resume_at


def test_in_the_agent_s_process_the_launch_is_its_environment(lead, monkeypatch):
    monkeypatch.setenv(base.MODEL_SERVER, "aaaa1111")
    monkeypatch.setenv(f"{base.KEY_VARIABLE}AAAA1111", ENV_CANARY)
    monkeypatch.setattr(model_settings, "kept_keys", lambda: (KEPT_CANARY,))
    [told], resume_at = _refused_by_a_server(lead, in_server=False)
    assert told.body == f"bad key *** {KEPT_CANARY}"
    assert resume_at is None


def test_in_the_server_the_launch_is_what_lado_recorded(lead, monkeypatch):
    monkeypatch.delenv(base.MODEL_SERVER, raising=False)
    monkeypatch.setenv(f"{base.KEY_VARIABLE}AAAA1111", ENV_CANARY)  # the server's own
    monkeypatch.setattr(model_settings, "kept_keys", lambda: (KEPT_CANARY,))
    monkeypatch.setattr(
        type(providers.get("claude")), "launched_on", lambda self, agent: "aaaa1111"
    )
    [told], resume_at = _refused_by_a_server(lead, in_server=True)
    assert told.body == f"bad key {ENV_CANARY} ***"
    assert resume_at is None


def test_in_the_server_an_agent_on_no_server_keeps_its_temporary_error(lead, monkeypatch):
    monkeypatch.setenv(base.MODEL_SERVER, "aaaa1111")  # the server's own
    monkeypatch.setattr(type(providers.get("claude")), "launched_on", lambda self, agent: None)
    payload = json.dumps({"error": "unknown", "last_assistant_message": "API Error: 402 Pay"})
    call = _call("StopFailure", "supervisor", lead, payload)
    agent_api.hook_event(_token("supervisor"), call, in_server=True)
    assert [m for m in state.list_messages("s") if m.recipient == state.HUMAN] == []
    assert state.get_agent("s", "supervisor").resume_at is not None


def test_in_the_server_the_kept_keys_are_read_once_and_only_for_an_error(lead, monkeypatch):
    reads = []
    monkeypatch.setattr(model_settings, "kept_keys", lambda: reads.append(1) or ())
    monkeypatch.setattr(
        type(providers.get("claude")), "launched_on", lambda self, agent: "aaaa1111"
    )
    agent_api.hook_event(_token("supervisor"), _call("Stop", "supervisor", lead), in_server=True)
    assert reads == []
    _refused_by_a_server(lead, in_server=True)
    assert reads == [1]


# The tmux socket of an event in the server: the session's recorded one (tmux.using).


def _typed_on(lead, monkeypatch, recorded: dict, in_server=True) -> list:
    """The supervisor's turn ends on a temporary error with a report queued, in a session
    whose record is `recorded`: the sockets its hand-over was typed on."""
    with state.connect() as db:
        db.execute("UPDATE sessions SET environment = ? WHERE name = 's'", (json.dumps(recorded),))
    typed = []
    monkeypatch.setattr(runtime.tmux, "send_text", lambda *a: typed.append(runtime.tmux.socket()))
    runtime.send_message("s", "w1", "supervisor", "report")
    payload = json.dumps({"error": "overloaded"})
    call = _call("StopFailure", "supervisor", lead, payload)
    agent_api.hook_event(_token("supervisor"), call, in_server=in_server)
    return typed


def test_in_the_server_a_hand_over_is_typed_on_the_session_s_socket(lead, monkeypatch):
    monkeypatch.setenv("LADO_TMUX_SOCKET", "the-server-s")
    assert _typed_on(lead, monkeypatch, {"LADO_TMUX_SOCKET": "x"}) == ["x"]
    assert runtime.tmux.socket() == "the-server-s"  # the binding ends with the event


def test_in_the_agent_s_process_a_hand_over_is_typed_on_its_environment_s_socket(lead, monkeypatch):
    monkeypatch.setenv("LADO_TMUX_SOCKET", "the-agent-s")
    recorded = {"LADO_TMUX_SOCKET": "x"}
    assert _typed_on(lead, monkeypatch, recorded, in_server=False) == ["the-agent-s"]


def test_in_the_server_a_session_without_a_socket_gets_nothing_typed_and_a_line(
    lead, monkeypatch, lado_home
):
    assert _typed_on(lead, monkeypatch, {}) == []
    lines = [
        line for line in (lado_home / "hooks.log").read_text().splitlines() if "socket" in line
    ]
    assert len(lines) == 1
    assert "s/supervisor" in lines[0] and "lado stop s, then lado start" in lines[0]
    assert _journal(lado_home) == []
    [report] = state.list_messages("s")
    assert (report.state, report.channel) == (state.SENT, state.TYPED)  # for the loop's sweep
