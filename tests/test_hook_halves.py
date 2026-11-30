"""`lado hook` in two halves in one process: the client (lado.hooks.main, lado.agent_client)
reads the event, takes a read-only agent's fingerprint from its arguments, prints and
confirms the print; the server (lado.agent_api) checks the token and the launch and answers.
"""

import json
import time

import agent_helpers
import pytest

from lado import agent_api, agent_client, agent_token, runtime, state
from lado.agent_client import HookCall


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
    instance =state.get_agent("s", "supervisor").instance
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
    from lado import hooks

    runtime.send_message("s", "w1", "supervisor", "report")
    monkeypatch.setenv(agent_client.TOKEN_VARIABLE, _token("supervisor"))
    monkeypatch.setattr("sys.stdin.read", lambda: "{}")
    assert hooks.main("Stop", "s", "supervisor", lead) == 0
    assert json.loads(capsys.readouterr().out)["reason"] == "[from w1] report"
    [report] = state.list_messages("s")
    assert report.printed_at is not None
