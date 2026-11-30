"""`lado mcp` in two halves in one process: the front (lado.mcp_stdio) holds the client's
stdio and the answer cache, and reaches LADO's state only through lado.agent_client; the
server half (lado.agent_api) checks the token before it reads anything. The front talks to
the MCP SDK through one backend interface (mcp_stdio.McpBackend)."""

import json

import agent_helpers
import pytest

from lado import agent_api, agent_client, agent_token, runtime, state
from lado.agent_client import McpCall


def _journal(home):
    path = home / "errors.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def _log(home):
    path = home / "hooks.log"
    return path.read_text() if path.exists() else ""


def _me(agent):
    return McpCall("s", agent, state.get_agent("s", agent).instance)


def _token(agent):
    return agent_token.mint("s", agent, state.get_agent("s", agent).instance)


def _ready():
    return [e for e in state.list_events("s") if e.kind == state.MCP_READY]


@pytest.fixture
def session(repo, fake_tmux):
    """Session "s" with its supervisor and a worker w1, no mcp_ready recorded."""
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    agent_helpers.forget_tasks("s")
    with state.connect() as db:
        db.execute("DELETE FROM events WHERE kind = ?", (state.MCP_READY,))


@pytest.fixture
def spies(monkeypatch):
    """The calls of state.get_agent and state.add_event, still made."""
    calls = []
    get_agent, add_event = state.get_agent, state.add_event

    def spied_get(*args, **kwargs):
        calls.append("get_agent")
        return get_agent(*args, **kwargs)

    def spied_add(*args, **kwargs):
        calls.append("add_event")
        return add_event(*args, **kwargs)

    monkeypatch.setattr(state, "get_agent", spied_get)
    monkeypatch.setattr(state, "add_event", spied_add)
    return calls


def test_each_agent_s_own_token_is_not_refused(session, lado_home):
    for agent in ("supervisor", "w1"):
        assert agent_api.mcp_refusal(_token(agent), _me(agent)) is None
    assert "token" not in _log(lado_home)


def test_no_token_is_not_refused_and_logged_once(session, lado_home):
    assert agent_api.mcp_refusal(None, _me("w1")) is None
    assert agent_api.mcp_refusal(None, _me("w1")) is None
    lines = [line for line in _log(lado_home).splitlines() if "token" in line]
    assert lines == [
        "mcp s/w1: no agent token: launched by an earlier LADO, accepted until its next launch"
    ]


def test_a_token_of_another_launch_is_refused(session, lado_home):
    token = _token("w1")
    assert agent_api.mcp_refusal(token, _me("supervisor")) == "another launch"
    assert "mcp s/supervisor: agent token refused: another launch" in _log(lado_home)
    assert [line["where"] for line in _journal(lado_home)] == ["mcp:token"]
    assert token not in _log(lado_home) + json.dumps(_journal(lado_home))


def test_a_token_whose_key_is_gone_is_refused_with_its_way_out(session, lado_home):
    token = _token("supervisor")
    for key in agent_token.keys_dir().iterdir():
        key.unlink()
    why = agent_api.mcp_refusal(token, _me("supervisor"))
    assert why.startswith("unknown key")
    assert why.endswith("restart the session: lado stop, then lado start")


def test_the_tool_set_is_the_agent_s_row_s(session):
    assert agent_api.mcp_tool_set(_token("supervisor"), _me("supervisor")) == "supervisor"
    assert agent_api.mcp_tool_set(_token("w1"), _me("w1")) == "worker"
    assert agent_api.mcp_tool_set(None, McpCall("s", "gone", "")) == "none"


def test_the_tool_set_of_a_database_of_another_schema_is_none(session, monkeypatch):
    def other_schema(*_):
        raise state.SchemaError("newer")

    token, me = _token("w1"), _me("w1")
    monkeypatch.setattr(state, "get_agent", other_schema)
    assert agent_api.mcp_tool_set(token, me) == "none"


def test_a_token_of_another_launch_gets_no_tool_set_and_reads_no_row(session, lado_home, spies):
    token, me = _token("w1"), _me("supervisor")
    spies.clear()
    with pytest.raises(agent_client.Refused, match="^another launch$"):
        agent_api.mcp_tool_set(token, me)
    assert spies == []
    assert "mcp s/supervisor: agent token refused: another launch" in _log(lado_home)
    assert [line["where"] for line in _journal(lado_home)] == ["mcp:token"]
    assert token not in _log(lado_home) + json.dumps(_journal(lado_home))


def test_mcp_ready_is_recorded_with_the_launch_s_instance(session):
    me = _me("w1")
    agent_api.mcp_ready(_token("w1"), me)
    assert [(e.agent, e.detail) for e in _ready()] == [("w1", me.instance)]


def test_mcp_ready_without_an_instance_records_nothing(session, spies):
    agent_api.mcp_ready(None, McpCall("s", "w1", ""))
    assert _ready() == []
    assert "add_event" not in spies


def test_mcp_ready_of_a_token_of_another_launch_records_nothing(session, lado_home, spies):
    token, me = _token("w1"), _me("supervisor")
    spies.clear()
    agent_api.mcp_ready(token, me)
    assert spies == []
    assert _ready() == []
    assert "mcp s/supervisor: agent token refused: another launch" in _log(lado_home)
    assert [line["where"] for line in _journal(lado_home)] == ["mcp:token"]
    assert token not in _log(lado_home) + json.dumps(_journal(lado_home))


def test_mcp_ready_of_a_database_of_another_schema_does_not_raise(session, monkeypatch):
    def other_schema(*_):
        raise state.SchemaError("newer")

    token, me = _token("w1"), _me("w1")
    monkeypatch.setattr(state, "add_event", other_schema)
    agent_api.mcp_ready(token, me)
