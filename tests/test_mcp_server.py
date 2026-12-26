import asyncio
import io
import json
import logging
import os
import re
import threading
import time
from pathlib import Path

import agent_helpers
import anyio
import pytest
from agent_helpers import OLD_MODE_VARIABLE
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.stdio import stdio_server
from mcp.shared.exceptions import MCPError
from mcp.types import InputRequiredResult

from lado import (
    agent_api,
    agent_client,
    agent_env,
    git_workspace,
    mcp_server,
    mcp_stdio,
    runtime,
    state,
    tmux,
)


def _tools(session, agent):
    tools = asyncio.run(mcp_server.build(session, agent).list_tools())
    return sorted(t.name for t in tools)


def test_only_supervisor_can_spawn_workers(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    agent_helpers.forget_tasks("s")
    supervisor_tools = [
        "ask_human",
        "finish_worker",
        "flow_advance",
        "flow_cancel",
        "flow_start",
        "flow_status",
        "list_agents",
        "list_artifacts",
        "list_models",
        "read_artifact",
        "read_messages",
        "recommend",
        "send_message",
        "spawn_worker",
        "start_session",
        "write_artifact",
    ]
    assert _tools("s", "supervisor") == supervisor_tools
    assert _tools("s", "w1") == [
        "ask_human",
        "flow_advance",
        "flow_status",
        "list_agents",
        "list_artifacts",
        "read_artifact",
        "read_messages",
        "send_message",
        "write_artifact",
    ]


def _read_only_lead(repo):
    kit = repo.parent / "kits" / "quiet"
    (kit / "agents").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: quiet\nversion: 1.0.0\nsupervisor: boss\n")
    (kit / "agents" / "boss.md").write_text(
        "---\nname: boss\ndescription: watches\nread_only: true\n---\nWatch.\n"
    )
    (kit / "agents" / "dev.md").write_text("---\nname: dev\ndescription: d\n---\nDevelop.\n")
    agent_helpers.install_kit(kit)
    runtime.start_session(str(repo), "s", None, provider="claude", kit_names=["quiet"])


def test_a_read_only_supervisor_has_no_command_tools_and_is_refused_them(repo, fake_tmux):
    _read_only_lead(repo)
    tools = _tools("s", "supervisor")
    assert not set(mcp_server.COMMAND_TOOLS) & set(tools)
    assert "flow_advance" in tools and "send_message" in tools
    assert "recommend" in tools  # it changes nothing but the card
    assert "list_models" in tools  # it reads and starts nothing
    for tool in mcp_server.COMMAND_TOOLS:
        with pytest.raises(ToolError) as refused:
            _call("s", "supervisor", tool, {})
        assert str(refused.value) == f"role boss is read-only: {tool} is not available"
    # Another tool it lacks is the library's own error.
    with pytest.raises(ToolError, match="Unknown tool"):
        _call("s", "supervisor", "no_such_tool", {})
    assert [a.name for a in state.list_agents("s")] == ["supervisor"]


def test_command_tools_are_the_supervisor_s_own():
    assert set(mcp_server.COMMAND_TOOLS) == {
        "spawn_worker",
        "finish_worker",
        "flow_start",
        "flow_cancel",
        "start_session",
    }


def test_listing_the_tools_records_that_the_server_is_ready(repo, fake_tmux):
    """The agent's session-start hook waits for this (lado.hooks)."""
    runtime.start_session(str(repo), "s", None, provider="claude")
    asyncio.run(mcp_server.build("s", "supervisor", instance="abc").list_tools())
    ready = [(e.agent, e.detail) for e in state.list_events("s") if e.kind == state.MCP_READY]
    assert ready == [("supervisor", "abc")]


def test_list_agents_says_since_when_and_how_long_each_has_its_status(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    agent_helpers.forget_tasks("s")
    with state.connect() as db:
        db.execute(
            "UPDATE events SET created_at = strftime('%Y-%m-%d %H:%M:%f', 'now', '-90 seconds')"
            " WHERE agent = 'w1'"
        )
        db.execute("DELETE FROM events WHERE agent = 'supervisor'")
    result = asyncio.run(mcp_server.build("s", "w1").call_tool("list_agents", {}))
    supervisor, worker = result.structured_content["result"]
    assert (supervisor["status_since"], supervisor["status_for_seconds"]) == (None, None)
    assert worker["status_since"] == state.status_since("s")["w1"].isoformat()
    assert 90 <= worker["status_for_seconds"] < 100


def test_list_agents_gives_each_agents_model_and_effort_with_their_sources(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    state.set_model(
        "s",
        "w1",
        state.Choice("gpt-5.6-sol", state.CLI_CONFIG, "profile work"),
        state.Choice("high", state.CLI_CONFIG, "profile work"),
    )
    result = asyncio.run(mcp_server.build("s", "supervisor").call_tool("list_agents", {}))
    supervisor, worker = result.structured_content["result"]
    keys = ("model", "model_source", "model_detail", "effort", "effort_source", "effort_detail")
    assert [worker[k] for k in keys] == [
        "gpt-5.6-sol",
        "cli-config",
        "profile work",
        "high",
        "cli-config",
        "profile work",
    ]
    assert [supervisor[k] for k in keys] == [None, "cli", None, None, "cli", None]


def test_list_agents_names_a_model_of_a_server_by_its_saved_name(repo, fake_tmux):
    server = state.add_model_server("gw", "Шлюз", "http://gw", "OpenAI-compatible", [])
    state.add_model("Шлюз Qwen", "opencode", "gw-qwen", server.id)
    runtime.start_session(str(repo), "s", None, provider="opencode")
    state.report_model("s", "supervisor", "lado-gw/gw-qwen", None)
    result = asyncio.run(mcp_server.build("s", "supervisor").call_tool("list_agents", {}))
    assert result.structured_content["result"][0]["model"] == "Шлюз Qwen"


def test_list_agents_shows_an_agent_in_background_with_its_time_and_nothing_more(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    state.set_status("s", "w1", state.BACKGROUND)
    result = asyncio.run(mcp_server.build("s", "supervisor").call_tool("list_agents", {}))
    worker = result.structured_content["result"][1]
    assert (worker["status"], worker["status_reason"]) == (state.BACKGROUND, None)
    assert worker["status_since"] == state.status_since("s")["w1"].isoformat()
    assert not [key for key in worker if "task" in key and key != "task"]  # no task count


def test_list_agents_says_why_an_agent_waits_after_failed_messages(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    agent_helpers.forget_tasks("s")
    state.set_status("s", "supervisor", state.IDLE)
    runtime.send_message("s", "w1", "supervisor", "report")
    at = state.list_messages("s")[0].sent_at
    for delay in runtime.RETRY_DELAYS + runtime.RETRY_DELAYS[-1:]:
        at += delay
        runtime.sweep("s", now=at)
    result = asyncio.run(mcp_server.build("s", "w1").call_tool("list_agents", {}))
    supervisor, worker = result.structured_content["result"]
    assert supervisor["status"] == state.WAITING
    assert supervisor["status_reason"].startswith("did not take 1 message: answer the dialog")
    assert worker["status_reason"] is None


def test_list_agents_says_why_an_agent_stopped(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    agent_helpers.forget_tasks("s")
    runtime.agent_ended("s", "w1", "its CLI exited")
    result = asyncio.run(mcp_server.build("s", "supervisor").call_tool("list_agents", {}))
    supervisor, worker = result.structured_content["result"]
    assert (worker["status"], worker["status_reason"]) == (state.STOPPED, "its CLI exited")
    assert supervisor["status_reason"] is None


def test_a_report_is_a_summary_and_a_body_read_once(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    agent_helpers.forget_tasks("s")
    worker = mcp_server.build("s", "w1")
    report = {"to": "supervisor", "summary": "DONE: x added", "body": "Files: x.py\nChecks: ok"}
    asyncio.run(worker.call_tool("send_message", report))
    state.take_pending("s", "supervisor", state.DELIVERED)
    supervisor = mcp_server.build("s", "supervisor")
    result = asyncio.run(supervisor.call_tool("read_messages", {}))
    [message] = result.structured_content["result"]
    assert message.pop("time")
    assert message == {
        "id": 2,  # after w1's task
        "from": "w1",
        "summary": "DONE: x added",
        "body": "Files: x.py\nChecks: ok",
        "artifacts": [],
    }
    again = asyncio.run(supervisor.call_tool("read_messages", {}))
    assert again.structured_content == {"result": []}


def _busy_supervisor(repo):
    """A session whose supervisor is in its turn, with worker w1 and nothing queued."""
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    agent_helpers.forget_tasks("s")
    state.take_pending("s", "supervisor", state.DELIVERED)
    state.set_status("s", "supervisor", state.BUSY)


def _mid_turn(messages):
    return f"{runtime.MID_TURN}\n{runtime.format_messages(messages)}"


def test_a_busy_agent_gets_its_queue_in_order_with_any_tools_result(repo, fake_tmux):
    _busy_supervisor(repo)
    runtime.send_message("s", "w1", "supervisor", "DONE: x added", "Files: x.py")
    runtime.send_message("s", "w1", "supervisor", "one more thing")
    queued = [m for m in state.list_messages("s") if m.state == state.PENDING]
    before = time.time()
    result = asyncio.run(mcp_server.build("s", "supervisor").call_tool("list_agents", {}))
    assert [a["name"] for a in result.structured_content["result"]] == ["supervisor", "w1"]
    lines = _mid_turn(queued)
    assert "[from w1] DONE: x added (#" in lines and "1 line: call read_messages)" in lines
    assert result.content[-1].text == lines
    assert result.structured_content["lado_messages"] == lines  # Claude Code, Codex
    stored = {m.id: m for m in state.list_messages("s")}
    for message in queued:
        taken = stored[message.id]
        assert (taken.state, taken.channel) == (state.DELIVERED, state.TOOL_RESULT)
        assert taken.sent_at >= before


def test_a_tool_without_structured_content_gets_the_lines_as_text(repo, fake_tmux):
    _busy_supervisor(repo)
    runtime.send_message("s", "w1", "supervisor", "DONE")
    [queued] = [m for m in state.list_messages("s") if m.state == state.PENDING]
    server = mcp_server.build("s", "supervisor")
    result = asyncio.run(server.call_tool("write_artifact", {"name": "n", "content": "x"}))
    assert result.structured_content is None
    assert json.loads(result.content[0].text)["name"] == "n"
    assert result.content[-1].text == _mid_turn([queued])


def test_with_nothing_queued_a_tools_result_is_unchanged(repo, fake_tmux):
    _busy_supervisor(repo)
    result = asyncio.run(mcp_server.build("s", "supervisor").call_tool("list_agents", {}))
    assert list(result.structured_content) == ["result"]
    assert len(result.content) == 2  # one block per agent
    assert all(runtime.MID_TURN not in block.text for block in result.content)


def test_a_tool_that_fails_carries_the_queue_in_its_error(repo, fake_tmux):
    _busy_supervisor(repo)
    runtime.send_message("s", "w1", "supervisor", "DONE", "the report")
    [queued] = [m for m in state.list_messages("s") if m.state == state.PENDING]
    server = mcp_server.build("s", "supervisor")
    with pytest.raises(ToolError) as error:
        asyncio.run(server.call_tool("read_artifact", {"name": "nothing"}))
    assert 'no artifact "nothing"' in str(error.value)
    assert str(error.value).endswith(_mid_turn([queued]))
    [taken] = [m for m in state.list_messages("s") if m.id == queued.id]
    assert (taken.state, taken.channel) == (state.DELIVERED, state.TOOL_RESULT)


def test_read_messages_returns_a_waiting_message_at_once(repo, fake_tmux):
    _busy_supervisor(repo)
    runtime.send_message("s", "w1", "supervisor", "DONE", "the report")
    runtime.send_message("s", "w1", "supervisor", "a line only")
    report, line = [m for m in state.list_messages("s") if m.state == state.PENDING]
    result = asyncio.run(mcp_server.build("s", "supervisor").call_tool("read_messages", {}))
    [read] = result.structured_content["result"]
    assert (read["id"], read["body"]) == (report.id, "the report")
    assert result.structured_content["lado_messages"] == _mid_turn([line])
    states = {m.id: m.state for m in state.list_messages("s")}
    assert (states[report.id], states[line.id]) == (state.READ, state.DELIVERED)
    again = asyncio.run(mcp_server.build("s", "supervisor").call_tool("read_messages", {}))
    assert again.structured_content == {"result": []}


def test_a_reminder_to_an_agent_whose_message_waits_carries_its_line(repo, fake_tmux):
    _busy_supervisor(repo)
    runtime.send_message("s", "w1", "supervisor", "DONE", "the report")
    [report] = [m for m in state.list_messages("s") if m.state == state.PENDING]
    server = mcp_server.build("s", "supervisor")
    reminder = {"to": "w1", "summary": "send your report"}
    with pytest.raises(ToolError) as error:
        asyncio.run(server.call_tool("send_message", reminder))
    assert f"w1's message #{report.id} waits for you" in str(error.value)
    assert str(error.value).endswith(_mid_turn([report]))
    assert [m.summary for m in state.list_messages("s") if m.recipient == "w1"] == []
    asyncio.run(server.call_tool("read_messages", {}))
    asyncio.run(server.call_tool("send_message", reminder))
    assert [m.summary for m in state.list_messages("s") if m.recipient == "w1"] == [
        "send your report"
    ]


def test_a_message_to_the_human_carries_the_queue_and_goes(repo, fake_tmux):
    _busy_supervisor(repo)
    runtime.send_message("s", "w1", "supervisor", "DONE", "the report")
    [report] = [m for m in state.list_messages("s") if m.state == state.PENDING]
    server = mcp_server.build("s", "supervisor")
    result = asyncio.run(server.call_tool("send_message", {"to": "human", "summary": "x done"}))
    assert result.structured_content["lado_messages"] == _mid_turn([report])
    assert [m.summary for m in state.list_messages("s") if m.recipient == state.HUMAN] == ["x done"]


def test_a_result_that_cannot_carry_lines_leaves_the_queue_waiting(repo, fake_tmux, monkeypatch):
    _busy_supervisor(repo)
    runtime.send_message("s", "w1", "supervisor", "DONE")
    asks = InputRequiredResult(request_state="r")

    async def asking(self, name, arguments, context):
        return asks

    monkeypatch.setattr(mcp_server._Server, "_lado_call", asking)
    server = mcp_server.build("s", "supervisor")
    assert asyncio.run(server.call_tool("list_agents", {})) is asks
    assert [m.state for m in state.list_messages("s")] == [state.PENDING]


def test_read_messages_that_fails_otherwise_still_carries_what_it_took(
    repo, fake_tmux, monkeypatch
):
    _busy_supervisor(repo)
    runtime.send_message("s", "w1", "supervisor", "DONE")
    [line] = state.list_messages("s")

    async def failing(self, name, arguments, context):
        raise MCPError(-32603, "it broke")

    monkeypatch.setattr(mcp_server._Server, "_lado_call", failing)
    server = mcp_server.build("s", "supervisor")
    with pytest.raises(ToolError) as error:
        asyncio.run(server.call_tool("read_messages", {}))
    assert "it broke" in str(error.value)
    assert str(error.value).endswith(_mid_turn([line]))


def test_finish_worker_reports_what_it_removed(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    worker = runtime.spawn_worker("s", "task", name="w1")
    server = mcp_server.build("s", "supervisor")
    result = asyncio.run(server.call_tool("finish_worker", {"name": "w1", "discard": True}))
    assert json.loads(result.content[0].text) == {
        "name": "w1",
        "finished": "discarded",
        "removed": {"window": "w1", "worktree": worker.cwd, "branch": "lado/s/w1"},
        "dropped_messages": 1,  # its task
    }
    assert state.get_agent("s", "w1") is None


def test_finish_worker_reports_what_was_already_gone(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    worker = runtime.spawn_worker("s", "task", name="w1")
    git_workspace._git(str(repo), "worktree", "remove", worker.cwd)
    server = mcp_server.build("s", "supervisor")
    result = asyncio.run(server.call_tool("finish_worker", {"name": "w1"}))
    assert json.loads(result.content[0].text) == {
        "name": "w1",
        "finished": "merged",
        "removed": {"window": "w1", "branch": "lado/s/w1"},
        "already_gone": {"worktree": worker.cwd},
        "dropped_messages": 1,
    }


@pytest.mark.parametrize(
    ("tool", "args", "reason"),
    [
        ("finish_worker", {"name": "supervisor"}, "end the whole session with `lado stop s`"),
        ("send_message", {"to": "nobody", "summary": "hi"}, 'no running agent "nobody"'),
        ("send_message", {"to": "w1", "summary": "a\nb"}, "summary must be one line"),
        (
            "send_message",
            {"to": "w1", "summary": "done\N{LINE SEPARATOR}tests pass"},
            "summary must be one line of visible text: U+2028 LINE SEPARATOR is not allowed; "
            "put the details in body",
        ),
        (
            "ask_human",
            {"question": "Merge?", "choices": ["yes\N{RIGHT-TO-LEFT OVERRIDE}"]},
            "U+202E RIGHT-TO-LEFT OVERRIDE is not allowed",
        ),
        ("spawn_worker", {"task": "t", "role": "boss"}, 'no worker role "boss"'),
    ],
)
def test_tool_errors_tell_the_agent_why(repo, fake_tmux, tool, args, reason):
    runtime.start_session(str(repo), "s", None, provider="claude")
    server = mcp_server.build("s", "supervisor")
    with pytest.raises(ToolError) as error:
        asyncio.run(server.call_tool(tool, args))
    assert reason in str(error.value)


@pytest.mark.parametrize(
    ("tool", "args"), [("list_agents", {}), ("send_message", {"to": "w1", "summary": "hi"})]
)
def test_a_tool_on_an_older_schema_says_why_and_changes_nothing(repo, fake_tmux, tool, args):
    """LADO upgraded in place under a running session: `lado mcp` runs the new code."""
    runtime.start_session(str(repo), "s", None, provider="claude")
    agent_helpers.previous_schema()
    before = agent_helpers.database()
    server = mcp_server.build("s", "supervisor", instance="abc")
    asyncio.run(server.list_tools())  # the CLI still gets the tools
    with pytest.raises(ToolError) as error:
        asyncio.run(server.call_tool(tool, args))
    assert "LADO was upgraded under a running session" in str(error.value)
    assert "`lado stop --all`, then `lado start`" in str(error.value)
    assert agent_helpers.database() == before


def test_a_run_start_of_a_session_without_the_record_is_refused_before_any_git(
    repo, fake_tmux, monkeypatch
):
    runtime.start_session(str(repo), "s", None, provider="claude")
    gits = []
    real = git_workspace._run_git
    monkeypatch.setattr(git_workspace, "_run_git", lambda *a, **k: gits.append(a) or real(*a, **k))
    server = mcp_server.build("s", "supervisor")
    old = {"LADO_TMUX_SOCKET": "lado", OLD_MODE_VARIABLE: "server"}
    with agent_env.acting_for("s", old, {"PATH": os.environ["PATH"]}, "flow_start"):
        with pytest.raises(ToolError) as error:
            asyncio.run(server.call_tool("flow_start", {"flow": "x", "task": "t"}))
    assert str(error.value).endswith(
        'session "s" was started by an earlier LADO and has no recorded environment for '
        "flow_start; restart it: lado stop s, then lado start"
    )
    assert gits == [] and state.list_runs("s") == []


def test_spawn_worker_without_tmux_says_why_and_what_its_undo_could_not_do(
    repo, fake_tmux, monkeypatch
):
    runtime.start_session(str(repo), "s", None, provider="claude")

    def no_tmux(*args):
        raise tmux.TmuxMissing("tmux is not installed or not on PATH (/nowhere)")

    monkeypatch.setattr(tmux, "new_window", no_tmux)
    monkeypatch.setattr(tmux, "kill_window", no_tmux)
    server = mcp_server.build("s", "supervisor")
    with pytest.raises(ToolError) as error:
        asyncio.run(server.call_tool("spawn_worker", {"task": "t"}))
    assert str(error.value) == (
        "Error executing tool spawn_worker: tmux is not installed or not on PATH (/nowhere)\n"
        "undo of the spawn of worker: close its window failed: TmuxMissing: "
        "tmux is not installed or not on PATH (/nowhere)"
    )
    assert [a.name for a in state.list_agents("s")] == ["supervisor"]


def test_start_session_starts_the_session_the_human_approved(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    server = mcp_server.build("s", "supervisor")
    asyncio.run(server.call_tool("write_artifact", {"name": "brief", "content": "# Fix it"}))
    choice = runtime.START_CHOICE.format(name="fix-it")
    asked = runtime.ask_human("s", "supervisor", "Start one?", choices=[choice], attached=["brief"])
    question = int(asked.split("#")[1].split()[0])
    with pytest.raises(ToolError, match="the human has not approved starting session fix-it"):
        asyncio.run(server.call_tool("start_session", {"name": "fix-it", "question": question}))
    runtime.answer_question("s", question, choice)
    result = asyncio.run(
        server.call_tool("start_session", {"name": "fix-it", "question": question})
    )
    assert json.loads(result.content[0].text) == {
        "session": "fix-it",
        "repo": str(repo),
        "lead": "lead: supervisor of kit default",
        "provider": None,
        "warnings": [],
    }
    assert state.get_session("fix-it").repo == str(repo)


def test_spawn_worker_refuses_a_provider_without_the_sessions_mode(repo, fake_tmux):
    runtime.start_session(str(repo), "s", "dontAsk", provider="claude")
    server = mcp_server.build("s", "supervisor")
    with pytest.raises(ToolError) as error:
        asyncio.run(server.call_tool("spawn_worker", {"task": "t", "provider": "kilo"}))
    assert '"dontAsk" is not supported by Kilo CLI (kilo)' in str(error.value)


ACCEPTED = {
    "list_agents": "none",
    "flow_advance": "run, outcome, note_summary, note_body, artifacts",
    "flow_status": "run",
    "send_message": "to, summary, body, artifacts",
    "ask_human": "question, details, choices, free_answer, artifacts",
    "read_messages": "none",
    "write_artifact": "name, content, file, media_type, summary, title",
    "read_artifact": "name, from_line, to_line",
    "list_artifacts": "run",
    "spawn_worker": "task, name, provider, role, without, run, model",
    "list_models": "provider",
    "flow_start": "flow, task, name, human_language",
    "flow_cancel": "run, reason",
    "finish_worker": "name, discard",
    "start_session": "name, question",
    "recommend": "text, gate, question, choice, disagrees",
}


@pytest.mark.parametrize("tool", ACCEPTED)
def test_tools_refuse_unknown_arguments(repo, fake_tmux, tool):
    """An agent with a stale tool schema, or a typo, learns that its argument was not used."""
    runtime.start_session(str(repo), "s", None, provider="claude")
    assert sorted(ACCEPTED) == _tools("s", "supervisor")
    server = mcp_server.build("s", "supervisor")
    with pytest.raises(ToolError) as error:
        asyncio.run(server.call_tool(tool, {"foo": 1, "bar": 2}))
    assert str(error.value) == (
        f'{tool} has no argument "bar", "foo"; it accepts: {ACCEPTED[tool]}'
    )
    assert state.list_agents("s")[-1].name == "supervisor"  # nothing ran


def test_spawn_worker_takes_a_model_and_says_its_warnings(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    args = {"task": "t", "provider": "claude", "model": "claude-opus-5-5"}
    spawned = _call("s", "supervisor", "spawn_worker", args)
    assert "LADO cannot check claude-opus-5-5" in spawned["warnings"][0]
    worker = state.get_agent("s", spawned["name"])
    assert (worker.model, worker.model_source) == ("claude-opus-5-5", "supervisor")


def test_a_refused_model_is_the_tool_s_error(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    with pytest.raises(ToolError) as error:
        _call("s", "supervisor", "spawn_worker", {"task": "t", "model": "sonet"})
    assert "sonet is in no agent CLI's list of models; list_models shows them" in str(error.value)
    assert [a.name for a in state.list_agents("s")] == ["supervisor"]


def test_list_models_narrows_to_a_provider_and_a_worker_lacks_it(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    assert [c["cli"] for c in _call("s", "supervisor", "list_models")["clis"]][0] == "claude"
    [only] = _call("s", "supervisor", "list_models", {"provider": "kilo"})["clis"]
    assert only["cli"] == "kilo"
    with pytest.raises(ToolError, match="Unknown tool"):
        _call("s", "w1", "list_models")


def test_the_supervisor_is_told_how_to_choose_a_model(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    tools = {t.name: t for t in asyncio.run(mcp_server.build("s", "supervisor").list_tools())}
    spawn = " ".join(tools["spawn_worker"].description.split())
    models = " ".join(tools["list_models"].description.split())
    text = " ".join(runtime.SUPERVISOR_INSTRUCTIONS.split())
    assert '"claude", "codex", "kilo" or "opencode"' in spawn
    assert "- list_models:" in text
    for told in (spawn, models, text):
        assert "unless the human or the task names one" in told
        assert "tell the human the reason and ask: never pick another by yourself" in told
        assert "holds for that one spawn" in told


def test_spawn_worker_takes_a_provider(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    server = mcp_server.build("s", "supervisor")
    asyncio.run(server.call_tool("spawn_worker", {"task": "t", "provider": "kilo"}))
    agents = asyncio.run(server.call_tool("list_agents", {}))
    assert "kilo" in str(agents)
    assert state.get_agent("s", "worker").provider == "kilo"


SHIP = """\
name: ship
description: build it, then the supervisor merges it
start: build
states:
  build: {agent: worker, do: Build it., outcomes: {done: merge}}
  merge: {agent: supervisor, do: Merge it., outcomes: {merged: end}}
  end: {end: true}
"""


def _call(session, agent, tool, args=None):
    result = asyncio.run(mcp_server.build(session, agent).call_tool(tool, args or {}))
    if result.structured_content is None:  # a dict comes as JSON text
        return json.loads(result.content[0].text)
    return result.structured_content["result"]


def test_a_run_s_worker_takes_a_model(repo, fake_tmux):
    kit = repo.parent / "kits" / "k"
    (kit / "flows").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: k\nversion: 1.0.0\n")
    (kit / "flows" / "ship.yaml").write_text(SHIP)
    agent_helpers.install_kit(kit)
    runtime.start_session(str(repo), "s", None, kit_names=["default", "k"], provider="claude")
    _call("s", "supervisor", "flow_start", {"flow": "ship", "task": "Add x", "name": "x"})
    args = {"run": "ship/x", "model": "sonnet"}
    spawned = _call("s", "supervisor", "spawn_worker", args)
    worker = state.get_agent("s", spawned["name"])
    assert (worker.run, worker.model, worker.model_source) == ("ship/x", "sonnet", "supervisor")


def test_flow_tools_start_a_run_spawn_its_worker_and_advance_it(repo, fake_tmux):
    kit = repo.parent / "kits" / "k"
    (kit / "flows").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: k\nversion: 1.0.0\n")
    (kit / "flows" / "ship.yaml").write_text(SHIP)
    agent_helpers.install_kit(kit)
    runtime.start_session(str(repo), "s", None, kit_names=["default", "k"], provider="claude")
    run = _call("s", "supervisor", "flow_start", {"flow": "ship", "task": "Add x", "name": "x"})
    assert (run["run"], run["state"], run["acting"]) == ("ship/x", "build", "worker (not spawned)")
    [run] = _call("s", "supervisor", "flow_status", {"run": "ship/x"})
    worker = _call("s", "supervisor", "spawn_worker", {"run": "ship/x"})
    assert (worker["run"], worker["worktree"]) == ("ship/x", run["worktree"])
    assert worker["name"] == "worker"  # named after its role
    [agent] = [a for a in _call("s", "supervisor", "list_agents") if a["name"] == "worker"]
    assert agent["run"] == "ship/x"
    with pytest.raises(ToolError, match='unknown outcome "ok" for step build; valid: done'):
        _call("s", "worker", "flow_advance", {"run": "ship/x", "outcome": "ok"})
    args = {"run": "ship/x", "outcome": "done", "note_summary": "built", "note_body": "x.py"}
    after = _call("s", "worker", "flow_advance", args)
    assert (after["state"], after["acting"], after["note"]) == ("merge", "supervisor", "built")
    [status] = _call("s", "worker", "flow_status")
    assert status["outcomes"] == {"merged": "end"}
    cancelled = _call("s", "supervisor", "flow_cancel", {"run": "ship/x", "reason": "stop"})
    assert cancelled["finished_workers"] == ["worker"]
    assert cancelled["kept"] == {"worktree": run["worktree"], "branch": run["branch"]}


@pytest.mark.parametrize("run", [False, True])
def test_spawn_worker_says_what_holds_the_worker_before_its_first_hook(
    repo, fake_tmux, claude_config, run
):
    kit = repo.parent / "kits" / "k"
    (kit / "flows").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: k\nversion: 1.0.0\n")
    (kit / "flows" / "ship.yaml").write_text(SHIP)
    agent_helpers.install_kit(kit)
    claude_config.trust()  # Claude Code trusts no folder; Kilo asks nothing
    runtime.start_session(str(repo), "s", None, kit_names=["default", "k"], provider="kilo")
    args = {"provider": "claude"}
    if run:
        _call("s", "supervisor", "flow_start", {"flow": "ship", "task": "Add x", "name": "x"})
        args["run"] = "ship/x"
    else:
        args["task"] = "t"
    worker = _call("s", "supervisor", "spawn_worker", args)
    # LADO recorded the trust (in loop.log only): the next worker is trusted.
    assert worker["warnings"] == []
    log = (state.home() / "loop.log").read_text()
    assert log.count(claude_config.note(repo)) == 1
    worker = _call("s", "supervisor", "spawn_worker", {**args, "task": "t", "name": "w2"})
    assert worker["warnings"] == []
    claude_config.refuse()
    worker = _call("s", "supervisor", "spawn_worker", {**args, "task": "t", "name": "w3"})
    assert worker["warnings"] == [claude_config.reason(repo)]


SHORT = {
    "run",
    "flow",
    "state",
    "status",
    "acting",
    "outcomes",
    "produces",
    "gate",
    "visits",
    "note",
}


def test_flow_tools_return_short_results_and_the_supervisors_own_notices(repo, fake_tmux):
    kit = repo.parent / "kits" / "k"
    (kit / "flows").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: k\nversion: 1.0.0\n")
    (kit / "flows" / "ship.yaml").write_text(SHIP)
    agent_helpers.install_kit(kit)
    runtime.start_session(str(repo), "s", None, kit_names=["default", "k"], provider="claude")
    task = "Add x. " + "Details. " * 50
    args = {"flow": "ship", "task": task, "name": "x", "human_language": "ru"}
    run = _call("s", "supervisor", "flow_start", args)
    assert set(run) == SHORT | {"language", "notices"}
    assert run["language"] == "ru"
    assert run["notices"] == [
        "flow ship/x: step build needs a worker\n"
        'Start one with spawn_worker(role="worker", run="ship/x"); it gets the step as its task.'
    ]
    assert state.get_run("s", "ship/x").language == "ru"
    assert [m for m in state.list_messages("s") if m.recipient == "supervisor"] == []
    _call("s", "supervisor", "spawn_worker", {"run": "ship/x"})
    after = _call("s", "worker", "flow_advance", {"run": "ship/x", "outcome": "done"})
    assert set(after) == SHORT | {"language", "notices"}
    assert after["notices"] == []  # the worker's advance: the supervisor gets a message
    [status] = _call("s", "worker", "flow_status")
    assert set(status) == SHORT | {"language"}
    [detail] = _call("s", "supervisor", "flow_status", {"run": "ship/x"})
    assert detail["task"] == task.strip()
    assert detail["worktree"] == state.get_run("s", "ship/x").worktree


def test_no_agent_can_answer_a_gate(repo, fake_tmux):
    kit = repo.parent / "kits" / "k"
    (kit / "flows").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: k\nversion: 1.0.0\n")
    gated = SHIP.replace("{done: merge}", "{done: check}") + (
        "  check: {gate: approval, ask: 'Go?', outcomes: {approved: merge, rejected: build}}\n"
    )
    (kit / "flows" / "ship.yaml").write_text(gated)
    agent_helpers.install_kit(kit)
    runtime.start_session(str(repo), "s", None, kit_names=["default", "k"], provider="claude")
    _call("s", "supervisor", "flow_start", {"flow": "ship", "task": "Add x", "name": "x"})
    _call("s", "supervisor", "spawn_worker", {"run": "ship/x"})
    waiting = _call("s", "worker", "flow_advance", {"run": "ship/x", "outcome": "done"})
    assert waiting["gate"] == {"id": 1, "question": "Go?", "options": ["approve", "reject"]}
    for agent in ("worker", "supervisor"):
        with pytest.raises(ToolError, match=r"waits for the human \(gate #1\): answer with lado"):
            _call("s", agent, "flow_advance", {"run": "ship/x", "outcome": "approved"})
    assert state.open_gate("s", "ship/x").id == 1
    # The lead is asked for its view instead, and gives it with recommend.
    [request] = [m for m in state.list_messages("s") if m.summary.startswith("recommend on")]
    assert request.summary == "recommend on gate #1: ship/x at check"
    given = _call(
        "s",
        "supervisor",
        "recommend",
        {"gate": 1, "text": "Reject: no test", "choice": "Reject", "disagrees": True},
    )
    assert given == "recommendation on gate #1 stored; the human sees it on the gate's card"
    gate = state.open_gate("s", "ship/x")
    assert (gate.recommendation_state, gate.recommended_choice, gate.recommendation_disagrees) == (
        state.REC_GIVEN,
        "reject",
        True,
    )
    with pytest.raises(ToolError, match="give gate or question"):
        _call("s", "supervisor", "recommend", {"text": "x"})


def test_spawn_worker_needs_a_task_without_a_run(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    with pytest.raises(ToolError, match="give the worker a task"):
        _call("s", "supervisor", "spawn_worker", {})


def test_spawn_worker_takes_a_role_and_without(repo, fake_tmux):
    kit = repo.parent / "kits" / "k"
    (kit / "agents").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: k\nversion: 1.0.0\n")
    (kit / "agents" / "rev.md").write_text("---\nname: rev\ndescription: reviews\n---\nReview.\n")
    (kit / "skills" / "s").mkdir(parents=True)
    (kit / "skills" / "s" / "SKILL.md").write_text("---\nname: s\ndescription: d\n---\n")
    agent_helpers.install_kit(kit)
    runtime.start_session(str(repo), "s", None, kit_names=["default", "k"], provider="claude")
    server = mcp_server.build("s", "supervisor")
    args = {"task": "t", "role": "rev", "without": ["skill:s"]}
    asyncio.run(server.call_tool("spawn_worker", args))
    assert state.get_agent("s", "rev").role == "rev"
    cmd = fake_tmux[-1][-1]
    assert "--add-dir" not in cmd
    assert "role" in str(asyncio.run(server.call_tool("list_agents", {})))


def test_an_agent_writes_to_and_asks_the_human(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    runtime.spawn_worker("s", "task", name="w1")
    agent_helpers.forget_tasks("s")
    sent = _call("s", "w1", "send_message", {"to": "human", "summary": "a milestone"})
    assert sent == runtime.TO_HUMAN
    asked = _call(
        "s",
        "w1",
        "ask_human",
        {"question": "Merge?", "choices": ["yes", "no"], "free_answer": False},
    )
    # The lead is asked for its recommendation on w1's question too.
    message, question, request = state.list_messages("s")
    assert request.summary == f"recommend on question #{question.id} of w1"
    assert asked.startswith(f"question #{question.id} asked")
    assert (message.recipient, message.kind) == ("human", state.MESSAGE)
    assert (question.sender, question.choices, question.free_answer) == ("w1", ["yes", "no"], False)
    with pytest.raises(ToolError, match="no choices and no free answer"):
        _call("s", "w1", "ask_human", {"question": "Merge?", "free_answer": False})


def test_the_tools_tell_agents_about_the_human(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    tools = {t.name: t for t in asyncio.run(mcp_server.build("s", "supervisor").list_tools())}
    assert 'to="human"' in tools["send_message"].description
    assert "message from human" in tools["ask_human"].description


def test_ask_human_says_how_several_questions_go_and_what_a_reply_holds(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    tools = {t.name: t for t in asyncio.run(mcp_server.build("s", "supervisor").list_tools())}
    description = " ".join(tools["ask_human"].description.split())
    assert "Several questions are one call each" in description
    assert "together in one card and answers them in one go" in description
    assert "the answers come together" in description
    assert "the comment on a choice" in description
    assert "the whole own answer when it is longer than that line" in description
    assert '"Dismissed #<id>", its body the human\'s comment' in description
    assert "come as the message's artifacts" in description
    assert "either with the human's comment as its body" not in description


def test_send_message_says_an_agent_in_background_gets_a_message_at_once(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    tools = {t.name: t for t in asyncio.run(mcp_server.build("s", "supervisor").list_tools())}
    description = " ".join(tools["send_message"].description.split())
    assert "right away if the agent is idle or background" in description


def test_write_artifact_says_where_a_file_may_come_from(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    tools = {t.name: t for t in asyncio.run(mcp_server.build("s", "supervisor").list_tools())}
    description = " ".join(tools["write_artifact"].description.split())
    assert "only from the folder LADO started you in" in description
    assert "never from LADO's own folder" in description
    assert "copy it into your temporary folder first" in description


def test_a_worker_writes_a_file_of_its_worktree_as_an_artifact_and_others_read_it(
    repo, fake_tmux, tmp_path, monkeypatch
):
    runtime.start_session(str(repo), "s", None, provider="claude")
    worker = runtime.spawn_worker("s", "task", name="w1")
    (Path(worker.cwd) / "report.md").write_text("# Report\nall green\n")
    monkeypatch.chdir(tmp_path)  # `lado mcp` runs elsewhere: the path is the agent's
    args = {"name": "report", "file": "report.md", "summary": "first", "title": "Report"}
    written = _call("s", "w1", "write_artifact", args)
    assert written == {
        "name": "report",
        "status": "created",
        "size": 19,
        "media_type": "text/markdown",
    }
    assert _call("s", "w1", "write_artifact", args)["status"] == "unchanged"
    read = _call("s", "supervisor", "read_artifact", {"name": "report", "from_line": 2})
    assert (read["content"], read["lines"], read["from_line"], read["to_line"]) == (
        "all green\n",
        2,
        2,
        2,
    )
    [listed] = _call("s", "supervisor", "list_artifacts")
    assert {k: v for k, v in listed.items() if k != "time"} == {
        "name": "report",
        "title": "Report",
        "media_type": "text/markdown",
        "size": 19,
        "author": "w1",
        "summary": "first",
    }
    assert listed["time"].endswith(" UTC")


def test_list_artifacts_lists_the_agents_scope_or_a_runs(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    state.add_run(
        state.Run("s", "ship/x", "ship", "{}", {}, "t", "build", "/w", "lado/s/x", {"build": 1}),
        [],
    )
    _call("s", "supervisor", "write_artifact", {"name": "plan", "content": "x"})
    _call("s", "supervisor", "write_artifact", {"name": "ship/x/design", "content": "x"})
    assert [a["name"] for a in _call("s", "supervisor", "list_artifacts")] == ["plan"]
    listed = _call("s", "supervisor", "list_artifacts", {"run": "ship/x"})
    assert [a["name"] for a in listed] == ["ship/x/design"]


@pytest.mark.parametrize(
    ("tool", "args", "reason"),
    [
        ("write_artifact", {"name": "plan"}, "give exactly one of content and file"),
        ("write_artifact", {"name": "Plan", "content": "x"}, "a name is 1-64 characters"),
        ("read_artifact", {"name": "nothing"}, 'no artifact "nothing" in session s'),
        ("list_artifacts", {"run": "ship/none"}, 'no run "ship/none" in session s'),
    ],
)
def test_artifact_tools_tell_the_agent_why(repo, fake_tmux, tool, args, reason):
    runtime.start_session(str(repo), "s", None, provider="claude")
    with pytest.raises(ToolError, match=re.escape(reason)):
        _call("s", "supervisor", tool, args)


def test_read_artifact_of_a_binary_gives_its_metadata(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    (repo / "logo.png").write_bytes(b"\x89PNG")
    _call("s", "supervisor", "write_artifact", {"name": "logo", "file": "logo.png"})
    read = _call("s", "supervisor", "read_artifact", {"name": "logo"})
    assert (read["binary"], read["note"], read["size"]) == (
        True,
        "not shown: its header cannot be read as image/png",
        4,
    )


# The SDK's answer to one request of the protocol's housekeeping (mcp_server.answer), for a
# front that relays it: the same messages the SDK writes over stdio to the same requests.

HANDSHAKE = {
    "protocolVersion": "2025-06-18",
    "capabilities": {},
    "clientInfo": {"name": "test", "version": "1"},
}
META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientCapabilities": {},
    "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"},
}


def _serve(server, stdin, stdout) -> None:
    """Run `server` as MCPServer.run("stdio") does, but on these streams, to the end of
    `stdin`: the oracle the server half's answers are held against."""

    async def run() -> None:
        with (
            io.TextIOWrapper(stdin, encoding="utf-8", errors="replace") as text_in,
            io.TextIOWrapper(stdout, encoding="utf-8") as text_out,
        ):
            async with stdio_server(anyio.wrap_file(text_in), anyio.wrap_file(text_out)) as (
                read,
                write,
            ):
                lowlevel = server._lowlevel_server
                await lowlevel.run(read, write, lowlevel.create_initialization_options())

    anyio.run(run)


def _over_stdio(server, messages: list[dict]) -> list[dict]:
    """What the SDK writes over stdio to `messages` until it has answered the last: its
    result or error, or for `subscriptions/listen` its acknowledgment."""
    sdk_in, to_sdk = os.pipe()
    from_sdk, sdk_out = os.pipe()
    serving = threading.Thread(
        target=_serve,
        args=(server, os.fdopen(sdk_in, "rb"), os.fdopen(sdk_out, "wb")),
        daemon=True,
    )
    serving.start()
    for message in messages:
        os.write(to_sdk, (json.dumps({"jsonrpc": "2.0", **message}) + "\n").encode())
    last, lines, written = messages[-1], os.fdopen(from_sdk, "rb"), []
    while True:
        written.append(json.loads(lines.readline()))
        if written[-1].get("id") == last["id"] or (
            last["method"] == "subscriptions/listen"
            and written[-1].get("method") == "notifications/subscriptions/acknowledged"
        ):
            break
    os.close(to_sdk)
    serving.join(10)
    lines.close()
    return written


def _requests(era: str) -> list[dict]:
    params = {"_meta": META} if era == "2026-07-28" else {}
    listen = {**params, "notifications": {}}
    return [
        {"id": 7, "method": method, **({"params": listen if "listen" in method else params})}
        for method in agent_client.HOUSEKEEPING
        if method != "initialize"
    ]


@pytest.mark.parametrize("request_", _requests("handshake"), ids=lambda r: r["method"])
def test_a_handshake_request_is_answered_as_over_stdio(request_):
    server = mcp_server.build("s", "w1")
    opening = [
        {"id": 1, "method": "initialize", "params": HANDSHAKE},
        {"method": "notifications/initialized"},
    ]
    expected = _over_stdio(server, [*opening, request_])[1:]  # without the initialize's
    said = mcp_server.answer(server, {"jsonrpc": "2.0", **request_}, HANDSHAKE)
    assert said == expected


def test_a_handshake_s_initialize_is_answered_as_over_stdio():
    server = mcp_server.build("s", "w1")
    initialize = {"id": "a", "method": "initialize", "params": HANDSHAKE}
    expected = _over_stdio(server, [initialize])
    assert expected[0]["result"]["instructions"] == mcp_stdio.instructions("s", "w1")
    assert mcp_server.answer(server, {"jsonrpc": "2.0", **initialize}, None) == expected


@pytest.mark.parametrize("request_", _requests("2026-07-28"), ids=lambda r: r["method"])
def test_a_2026_request_is_answered_as_over_stdio(request_):
    server = mcp_server.build("s", "w1")
    expected = _over_stdio(server, [request_])
    said = mcp_server.answer(server, {"jsonrpc": "2.0", **request_}, None)
    assert said == expected


def test_a_2026_listen_is_acknowledged_under_the_request_s_id():
    server = mcp_server.build("s", "w1")
    listen = {"jsonrpc": "2.0", "id": "L", "method": "subscriptions/listen"}
    listen["params"] = {"_meta": META, "notifications": {"toolsListChanged": True}}
    [acknowledged] = mcp_server.answer(server, listen, None)
    assert acknowledged["method"] == "notifications/subscriptions/acknowledged"
    assert acknowledged["params"]["_meta"]["io.modelcontextprotocol/subscriptionId"] == "L"


def test_a_listen_is_answered_without_a_wait_or_a_warning(caplog):
    """Its session is ended while the SDK still holds the listen: the SDK's last write for
    it must fail at once, not wait a second on a stream nobody reads and warn."""
    server = mcp_server.build("s", "w1")
    listen = {"jsonrpc": "2.0", "id": "L", "method": "subscriptions/listen"}
    listen["params"] = {"_meta": META, "notifications": {"toolsListChanged": True}}
    mcp_server.answer(server, listen, None)  # the SDK's first load
    caplog.clear()
    began = time.monotonic()
    with caplog.at_level(logging.WARNING):
        mcp_server.answer(server, listen, None)
    assert time.monotonic() - began < 0.2
    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.WARNING] == []


def test_a_server_answers_one_request_after_another():
    server = mcp_server.build("s", "w1")
    tools = {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}
    first = mcp_server.answer(server, tools, HANDSHAKE)
    assert mcp_server.answer(server, tools, HANDSHAKE) == first


# One tool call answered on a built server (mcp_server.call), as `lado server` makes the
# calls of the simple tools, and the lines its answer carries (carry).


def _tool_call(name, arguments=None, id=5):
    params = {"name": name, "arguments": arguments or {}}
    return {"jsonrpc": "2.0", "id": id, "method": "tools/call", "params": params}


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("list_agents", {}),  # structured content
        ("write_artifact", {"name": "n", "content": "x"}),  # text only
        ("read_artifact", {"name": "nothing"}),  # an error result
    ],
)
def test_a_call_is_answered_as_over_stdio(repo, fake_tmux, name, arguments):
    runtime.start_session(str(repo), "s", None, provider="claude")
    server = mcp_server.build("s", "supervisor", carry=False)
    request = _tool_call(name, arguments)
    if name == "write_artifact":  # the same write again is "unchanged" over stdio too
        mcp_server.call(server, request, HANDSHAKE)
    opening = [
        {"id": 1, "method": "initialize", "params": HANDSHAKE},
        {"method": "notifications/initialized"},
    ]
    [expected] = _over_stdio(server, [*opening, request])[1:]
    assert mcp_server.call(server, request, HANDSHAKE) == expected


def test_an_image_is_answered_as_over_stdio(repo, fake_tmux):
    runtime.start_session(str(repo), "s", None, provider="claude")
    png = Path(repo) / "dot.png"
    png.write_bytes(
        bytes.fromhex(
            "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
            "1f15c4890000000d49444154789c6360000002000154a24f5d0000000049454e44ae426082"
        )
    )
    server = mcp_server.build("s", "supervisor", carry=False)
    write = _tool_call("write_artifact", {"name": "dot.png", "file": str(png)})
    mcp_server.call(server, write, HANDSHAKE)
    request = _tool_call("read_artifact", {"name": "dot.png"})
    opening = [
        {"id": 1, "method": "initialize", "params": HANDSHAKE},
        {"method": "notifications/initialized"},
    ]
    [expected] = _over_stdio(server, [*opening, request])[1:]
    said = mcp_server.call(server, request, HANDSHAKE)
    assert said == expected
    assert said["result"]["content"][-1]["type"] == "image"


def test_a_call_waits_for_a_tool_slower_than_the_housekeeping_s_limit(repo, fake_tmux, monkeypatch):
    runtime.start_session(str(repo), "s", None, provider="claude")
    monkeypatch.setattr(mcp_server, "ANSWER_WITHIN", 0.1)
    real = runtime.status_reasons

    def slow(session):
        time.sleep(0.5)
        return real(session)

    monkeypatch.setattr(runtime, "status_reasons", slow)
    server = mcp_server.build("s", "supervisor", carry=False)
    said = mcp_server.call(server, _tool_call("list_agents"), HANDSHAKE)
    assert said["result"]["structuredContent"]["result"][0]["name"] == "supervisor"


def test_a_server_built_without_carrying_takes_no_queue(repo, fake_tmux):
    _busy_supervisor(repo)
    runtime.send_message("s", "w1", "supervisor", "DONE", "the report")
    server = mcp_server.build("s", "supervisor", carry=False)
    said = mcp_server.call(server, _tool_call("list_agents"), HANDSHAKE)
    assert "lado_messages" not in said["result"]["structuredContent"]
    assert [m.state for m in state.list_messages("s") if m.sender == "w1"] == [state.PENDING]
    read = mcp_server.call(server, _tool_call("read_messages"), HANDSHAKE)
    assert [m["summary"] for m in read["result"]["structuredContent"]["result"]] == []


def test_carrying_adds_the_lines_after_a_result_s_content_and_in_its_structure():
    result = {"content": [{"type": "text", "text": "a"}], "structuredContent": {"result": "a"}}
    said = mcp_server.carry({"jsonrpc": "2.0", "id": 1, "result": result}, "LINES")
    assert said["result"]["content"] == [
        {"type": "text", "text": "a"},
        {"type": "text", "text": "LINES"},
    ]
    assert said["result"]["structuredContent"] == {"result": "a", "lado_messages": "LINES"}
    bare = mcp_server.carry({"id": 1, "result": {"content": []}}, "LINES")
    assert bare["result"] == {"content": [{"type": "text", "text": "LINES"}]}


def test_carrying_adds_the_lines_to_an_error_s_text():
    error = {"content": [{"type": "text", "text": "no artifact"}], "isError": True}
    said = mcp_server.carry({"id": 1, "result": error}, "LINES")
    assert said["result"] == {
        "content": [{"type": "text", "text": "no artifact\n\nLINES"}],
        "isError": True,
    }


@pytest.mark.parametrize(
    "message",
    [
        {"id": 1, "error": {"code": -32603, "message": "x"}},
        {"id": 1, "result": {"resultType": "input_required", "requestState": "r"}},
        {"id": 1, "result": {"content": [], "isError": True}},
    ],
)
def test_an_answer_that_cannot_carry_lines_is_left_as_it_is(message):
    assert not mcp_server.carries(message)
    assert mcp_server.carry(message, "LINES") is message


def test_nothing_to_carry_leaves_the_answer_as_it_is():
    message = {"id": 1, "result": {"content": []}}
    assert mcp_server.carry(message, "") is message


def test_a_request_the_sdk_cannot_read_is_unreadable():
    with pytest.raises(agent_api.Unreadable):
        mcp_server.answer(mcp_server.build("s", "w1"), {"jsonrpc": "1.0", "id": 1}, None)
