"""Agents talking through LADO for real: tmux, git, hooks and the MCP server as processes."""

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import agent_helpers
import pytest

from lado import agent_client, agent_token, artifacts, hooks, loop, runtime, state, tmux
from lado.server import run as server_run

pytestmark = pytest.mark.integration

SESSION = "itest"


def wait_for(check, what: str, timeout: float = agent_helpers.TIMEOUT):
    return agent_helpers.wait_for(check, what, SESSION, timeout)


def status(agent: str) -> str:
    return state.get_agent(SESSION, agent).status


def wait_status(agent: str, expected: str) -> None:
    wait_for(lambda: status(agent) == expected, f"{agent} to be {expected}")


def paused(agent: str, n: int) -> None:
    """Wait until the agent is in its n-th pause (fake agent's `pause`)."""
    wait_for(lambda: agent_helpers.paused(SESSION, agent, n), f"{agent} paused {n}")


def release(agent: str, n: int) -> None:
    agent_helpers.release(SESSION, agent, n)


# LADO's reminders of a human message the agent did not answer in the chat
# (hooks.REPLY_REMINDER) and of a text it left unread (hooks.UNREAD_REMINDER): the fake agent
# never answers the human and reads a body only when told to, so it gets them after such
# messages. The tests of delivery leave them out (inputs, the messages' columns); the
# reminders' own tests are in test_human_messages.py and test_unread_reminder.py.
REMINDERS = (
    hooks.REPLY_REMINDER.partition("#")[0],
    hooks.UNREAD_REMINDER.partition("{")[0],
)


def is_reminder(message: state.Message) -> bool:
    return message.sender == state.LADO and message.summary.startswith(REMINDERS)


def inputs(agent: str) -> list:
    """What the fake agent got as input, in order (a text, or what it logged for an input
    of its own, e.g. {"answer": ...}), without LADO's reminders."""
    log = agent_helpers.fake_logs(SESSION, agent) / "inputs.jsonl"
    got = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    kept = []
    for text in got:
        if isinstance(text, str):
            lines = text.split("\n")
            reminded = tuple(f"[from lado] {r}" for r in REMINDERS)
            text = "\n".join(x for x in lines if not x.startswith(reminded))
        if text:
            kept.append(text)
    return kept


def _column(column: str, recipient: str) -> list:
    """`column` of each message to `recipient` but LADO's reminders, in order."""
    messages = state.list_messages(SESSION)
    return [getattr(m, column) for m in messages if m.recipient == recipient and not is_reminder(m)]


def human(text: str) -> str:
    """The line LADO types for the human's message `text` (runtime.format_message)."""
    return f"[from human] {text}{runtime.HUMAN_REPLY_HINT}"


def got_line(agent: str, line: str, since: int = 0) -> bool:
    """Whether `line` is a whole line of an input the agent got after its first `since`."""
    return any(line in text.splitlines() for text in inputs(agent)[since:])


def seen(agent: str) -> dict:
    """What the fake agent wrote to its "seen" file."""
    path = agent_helpers.fake_logs(SESSION, agent) / "seen.json"
    return json.loads(path.read_text()) if path.exists() else {}


def message_states(recipient: str) -> list[str]:
    return _column("state", recipient)


def start(repo: Path, provider: str = "fake") -> None:
    runtime.start_session(str(repo), SESSION, None, provider)
    wait_status("supervisor", state.IDLE)


def test_a_message_sent_while_the_supervisor_starts_is_delivered(repo, monkeypatch, tmp_path):
    """Its session-start hook types it in: no turn ends before it, and nothing else runs.
    The fake agent's start is held until the message is sent, so it is sent while the
    supervisor is starting for certain: else the hook may run first, and `sent` is true."""
    ready = tmp_path / "ready"
    monkeypatch.setenv("FAKE_AGENT_START_HOLD", str(ready))
    runtime.start_session(str(repo), SESSION, None, "fake")
    assert status("supervisor") == state.STARTING
    reply = runtime.send_message(SESSION, "human", "supervisor", "hello")
    assert reply.startswith("queued; supervisor is starting")
    ready.touch()
    wait_for(lambda: message_states("supervisor") == [state.DELIVERED], "delivery")
    assert inputs("supervisor") == [human("hello")]
    wait_status("supervisor", state.IDLE)
    assert tmux.has_session(SESSION)


def test_first_turn_waits_for_the_one_lado_mcp_server_of_the_launch(repo):
    """The fake agent lists its LADO MCP server's tools while its session-start hook runs,
    like Claude Code; the hook returns only after the server has recorded it. Like a real
    CLI, it starts that server once and calls every tool on it: the server records
    mcp_ready once, however many tools the agent calls."""
    start(repo)
    task = "send supervisor one\nsend supervisor two\nread"
    worker = runtime.spawn_worker(SESSION, task, name="w1")
    wait_for(lambda: "read" in seen("w1"), "w1's tool calls")
    wait_status("w1", state.IDLE)
    events = [(e.kind, e.detail) for e in state.list_events(SESSION) if e.agent == "w1"]
    assert (state.MCP_READY, worker.instance) in events
    assert events.index((state.MCP_READY, worker.instance)) < events.index(
        (state.STATUS, state.BUSY)
    )
    ready = [e for e in state.list_events(SESSION) if e.kind == state.MCP_READY]
    assert [e.agent for e in ready] == ["supervisor", "w1"]


def _token_lines(agent: str) -> list[str]:
    log = state.home() / "hooks.log"
    lines = log.read_text().splitlines() if log.exists() else []
    return [line for line in lines if f" {SESSION}/{agent}: " in line and "token" in line]


def _lines() -> list[str]:
    log = state.home() / "hooks.log"
    return log.read_text().splitlines() if log.exists() else []


def _journaled() -> list[dict]:
    journal = state.home() / "errors.jsonl"
    return (
        [json.loads(line) for line in journal.read_text().splitlines()] if journal.exists() else []
    )


def test_an_agent_with_a_forged_token_changes_nothing(repo, monkeypatch):
    """Its hooks and its `lado mcp` run with another launch's token: nothing they do counts."""
    start(repo)
    forged = agent_token.mint(SESSION, "w1", "not-this-launch")
    monkeypatch.setenv("FAKE_AGENT_LAUNCH_TOKEN", forged)  # w1 only: the supervisor runs
    runtime.spawn_worker(SESSION, "send supervisor finished", name="w1")
    # The server half refuses it by the launch the request names, as in one process.
    refused = {
        f"hook {SESSION}/w1: agent token refused: another launch",
        f"mcp {SESSION}/w1: agent token refused: another launch",
    }
    journaled = {("hook:token", "w1"), ("mcp:token", "w1")}
    if agent_client.mode() == agent_client.SERVER:  # and each client logs the refusal it got
        refused |= {
            f"session_start {SESSION}/w1: agent-api /hook/event: refused 401 another launch",
            f"mcp {SESSION}/w1: agent-api /mcp/tools: refused 401 another launch",
        }

    def both_refused() -> bool:  # each logs its line, then journals it
        wheres = {(line["where"], line["agent"]) for line in _journaled()}
        return refused <= set(_lines()) and journaled <= wheres

    wait_for(both_refused, "w1's refusals")
    assert status("w1") == state.STARTING  # its session-start hook counted for nothing
    assert not [
        e for e in state.list_events(SESSION) if e.agent == "w1" and e.kind == state.MCP_READY
    ]
    for name in ("hooks.log", "errors.jsonl"):
        assert forged not in (state.home() / name).read_text()
    assert "[from w1] finished" not in inputs("supervisor")


def test_an_agent_with_its_token_works(repo):
    start(repo)
    runtime.spawn_worker(SESSION, "send supervisor finished", name="w1")
    wait_for(lambda: "[from w1] finished" in inputs("supervisor"), "the report")
    wait_status("w1", state.IDLE)
    assert seen("w1")["environ"][agent_token.VARIABLE]  # LADO gave it one
    assert _token_lines("w1") == [] and _token_lines("supervisor") == []


@pytest.mark.agent_api(
    "inprocess", reason="an agent of an earlier LADO, without a token, which the server refuses"
)
def test_an_agent_launched_without_a_token_works_and_is_logged_once(repo, monkeypatch):
    """As one launched by an earlier LADO, before an update in place."""
    start(repo)
    monkeypatch.setenv("FAKE_AGENT_LAUNCH_TOKEN", "")
    runtime.spawn_worker(SESSION, "send supervisor one\nsend supervisor two\nread", name="w1")
    wait_for(lambda: "read" in seen("w1"), "w1's tool calls")
    wait_for(lambda: "[from w1] two" in inputs("supervisor"), "the reports")
    wait_status("w1", state.IDLE)
    runtime.send_message(SESSION, "supervisor", "w1", "send supervisor three")
    wait_for(lambda: "[from w1] three" in inputs("supervisor"), "the third report")
    wait_status("w1", state.IDLE)
    [line] = _token_lines("w1")  # many hooks and its lado mcp, one line
    assert line.endswith(
        f"{SESSION}/w1: no agent token: launched by an earlier LADO, accepted until its next launch"
    )
    assert not [line for line in _journaled() if line["where"].endswith(":token")]


def test_message_to_idle_agent_is_pasted_and_confirmed(repo):
    start(repo)
    assert runtime.send_message(SESSION, "human", "supervisor", "hello", "there\nagain") == "sent"
    wait_for(lambda: message_states("supervisor") == [state.DELIVERED], "delivery")
    wait_status("supervisor", state.IDLE)
    assert inputs("supervisor") == [human("hello (#1, 2 lines: call read_messages)")]


def test_a_message_ending_in_a_backslash_is_submitted_and_confirmed(repo):
    """The fake agent, like Claude Code, reads a backslash before Enter as a line break.
    From LADO: the human's line ends in the hint, not in the text."""
    start(repo, "fake-paste")
    runtime.send_message(SESSION, "lado", "supervisor", "what now?\\")
    wait_for(lambda: message_states("supervisor") == [state.DELIVERED], "delivery")
    wait_status("supervisor", state.IDLE)
    # Queued while it is busy and typed in at its turn's end: the last line ends in `\\`.
    runtime.send_message(SESSION, "lado", "supervisor", "pause")
    runtime.send_message(SESSION, "lado", "supervisor", "hello", "the body")
    runtime.send_message(SESSION, "lado", "supervisor", "two\\\\")
    release("supervisor", 1)
    wait_for(lambda: message_states("supervisor") == [state.DELIVERED] * 4, "delivery")
    assert inputs("supervisor") == [
        "[from lado] what now?\\ ",
        "[from lado] pause",
        "[from lado] hello (#3, 1 line: call read_messages)\n[from lado] two\\\\ ",
    ]


def channels(recipient: str) -> list[str | None]:
    return _column("channel", recipient)


@pytest.mark.parametrize("provider", ["fake", "fake-stop"])
def test_messages_in_the_turn_end_output_are_delivered_once_confirmed(
    repo, provider, production_retry_delays
):
    """Confirmed by the prompt-submit hook of the text the output became ("fake", as
    OpenCode and Kilo), or by the end of the turn that went on from it ("fake-stop", as
    Claude Code); one batch at a time, each at once after the one before. A paused turn
    has no hook for as long as the test takes, maybe longer than the short retry delays,
    after which the output would be typed in once more."""
    start(repo, provider)
    assert runtime.send_message(SESSION, "human", "supervisor", "pause") == "sent"
    reply = runtime.send_message(SESSION, "human", "supervisor", "pause")
    assert reply.startswith("queued; supervisor is busy")
    runtime.send_message(SESSION, "human", "supervisor", "there")
    release("supervisor", 1)
    paused("supervisor", 2)  # in the turn that goes on from the output
    runtime.send_message(SESSION, "human", "supervisor", "hello")
    release("supervisor", 2)
    wait_for(lambda: message_states("supervisor") == [state.DELIVERED] * 4, "delivery")
    wait_status("supervisor", state.IDLE)
    # One short line per message, the queued ones in one input.
    assert inputs("supervisor") == [
        human("pause"),
        f"{human('pause')}\n{human('there')}",
        human("hello"),
    ]
    assert channels("supervisor") == [state.TYPED] + [state.HOOK_OUTPUT] * 3


def message_attempts(recipient: str) -> list[int]:
    return _column("attempts", recipient)


def test_the_turn_that_goes_on_from_the_turn_end_output_reads_its_body(repo):
    """As Claude Code: the batch is confirmed only by the end of the turn that went on from
    it, and in that turn the agent reads the body. The read message is never typed again;
    the pause after it, with no hook, makes the sweep type in what is left (the short retry
    delays)."""
    start(repo, "fake-stop")
    runtime.send_message(SESSION, "human", "supervisor", "pause")
    runtime.send_message(SESSION, "human", "supervisor", "read", "the details")
    runtime.send_message(SESSION, "human", "supervisor", "pause")
    release("supervisor", 1)
    paused("supervisor", 2)  # in the turn that goes on from the output, after its read
    assert [m["body"] for m in seen("supervisor")["read"]] == ["the details"]
    assert message_states("supervisor")[1:] == [state.READ, state.SENT]
    wait_for(lambda: message_attempts("supervisor")[2] == 2, "the pause typed in again")
    release("supervisor", 2)
    paused("supervisor", 3)  # the pause typed in again, alone
    release("supervisor", 3)
    wait_status("supervisor", state.IDLE)
    assert inputs("supervisor")[-1] == human("pause")
    assert message_states("supervisor")[1:] == [state.READ, state.DELIVERED]
    assert message_attempts("supervisor")[1] == 1


@pytest.mark.parametrize("provider", ["fake", "fake-stop"])
def test_a_turn_end_output_the_cli_drops_is_typed_in_once(repo, provider):
    start(repo, provider)
    runtime.send_message(SESSION, "human", "supervisor", "lose")
    runtime.send_message(SESSION, "human", "supervisor", "hello")
    release("supervisor", 1)
    wait_for(lambda: message_states("supervisor") == [state.DELIVERED] * 2, "delivery")
    wait_status("supervisor", state.IDLE)
    assert inputs("supervisor") == [human("lose"), human("hello")]
    assert channels("supervisor") == [state.TYPED, state.TYPED]


def test_a_slow_turn_that_goes_on_from_the_turn_end_output_gets_it_once(repo, fakes_known_to_lado):
    """As Claude Code and Codex ("fake-printed"): the hook marked its output printed, so the
    turn that goes on from it runs without a hook for longer than the first retry delay and
    is not typed into; its end confirms the batch."""
    start(repo, "fake-printed")
    runtime.send_message(SESSION, "human", "supervisor", "pause")
    runtime.send_message(SESSION, "human", "supervisor", "pause")  # the slow turn
    release("supervisor", 1)
    paused("supervisor", 2)  # in the turn that goes on from the output: no hook
    # Not a wait to act within: the session loop sweeps meanwhile and must type nothing.
    time.sleep(runtime.RETRY_DELAYS[0] + 4 * loop.INTERVAL)
    assert message_attempts("supervisor") == [1, 1]
    release("supervisor", 2)
    wait_for(lambda: message_states("supervisor") == [state.DELIVERED] * 2, "delivery")
    wait_status("supervisor", state.IDLE)
    assert inputs("supervisor") == [human("pause")] * 2
    assert channels("supervisor") == [state.TYPED, state.HOOK_OUTPUT]
    assert message_attempts("supervisor") == [1, 1]


@pytest.mark.own_server  # its server after the backstop (tests/agent_api_mode.py)
def test_a_printed_turn_end_output_the_cli_drops_is_typed_in_once_after_the_backstop(
    repo, monkeypatch, fakes_known_to_lado, request
):
    """The CLI broke its promise to take what the hook printed: the backstop, short here,
    types it in once (runtime.HOOK_OUTPUT_BACKSTOP)."""
    monkeypatch.setenv("LADO_HOOK_OUTPUT_BACKSTOP", "3")
    monkeypatch.setattr(runtime, "HOOK_OUTPUT_BACKSTOP", 3.0)
    request.getfixturevalue("lado_server")
    start(repo, "fake-printed")
    runtime.send_message(SESSION, "human", "supervisor", "lose")
    runtime.send_message(SESSION, "human", "supervisor", "hello")
    release("supervisor", 1)
    wait_for(lambda: message_states("supervisor") == [state.DELIVERED] * 2, "delivery")
    wait_status("supervisor", state.IDLE)
    assert inputs("supervisor") == [human("lose"), human("hello")]
    assert channels("supervisor") == [state.TYPED, state.TYPED]
    assert message_attempts("supervisor") == [1, 2]


def test_message_to_busy_agent_arrives_when_its_turn_ends(repo):
    """Typed in at its turn's end; the turn-end output's way is in the test above."""
    start(repo, "fake-paste")
    assert runtime.send_message(SESSION, "human", "supervisor", "pause") == "sent"
    reply = runtime.send_message(SESSION, "human", "supervisor", "hello")
    assert reply.startswith("queued; supervisor is busy")
    runtime.send_message(SESSION, "human", "supervisor", "there")
    release("supervisor", 1)
    wait_for(lambda: message_states("supervisor") == [state.DELIVERED] * 3, "delivery")
    wait_status("supervisor", state.IDLE)
    # One short line per message, the queued ones in one input.
    assert inputs("supervisor") == [human("pause"), f"{human('hello')}\n{human('there')}"]


def test_spawned_worker_reports_back_to_supervisor(repo):
    start(repo)
    runtime.send_message(SESSION, "human", "supervisor", "spawn send supervisor finished")
    # A worker spawned without a name is named after its role.
    wait_for(lambda: "[from worker] finished" in inputs("supervisor"), "the report")
    worker = state.get_agent(SESSION, "worker")
    assert (worker.branch, worker.task) == ("lado/itest/worker", "send supervisor finished")
    assert Path(worker.cwd, ".git").exists()
    runtime.git(str(repo), "rev-parse", "--verify", "lado/itest/worker")
    # Its task came through its queue: one line typed in, the text read with read_messages.
    assert inputs("worker")[0].startswith("[from lado] your task (#")
    [task] = seen("worker")["first_read"]
    assert (task["from"], task["summary"]) == ("lado", "your task")
    assert task["body"].startswith("send supervisor finished\n")
    assert message_states("worker") == [state.READ]
    # None of it is on the command line of its window, which `ps` shows to every user.
    command = tmux.run("display", "-p", "-t", f"={SESSION}:=worker", "#{pane_start_command}")
    assert "worker" in command and "finished" not in command
    wait_status("worker", state.IDLE)
    wait_status("supervisor", state.IDLE)


@pytest.mark.agent_api(
    "inprocess", reason="in server mode the server, not the agent's lado mcp, runs the spawn's tmux"
)
def test_a_spawn_from_an_agent_without_tmux_on_its_path_leaves_no_ghost_worker(
    repo, tmp_path, monkeypatch
):
    from lado import agent_env

    # The supervisor's environment, and so its LADO MCP server's, has git but no tmux.
    tools = tmp_path / "no-tmux"
    tools.mkdir()
    (tools / "git").symlink_to(shutil.which("git"))
    layers = agent_env.layers

    def without_tmux(project=None):
        found = layers(project)
        return found._replace(shell={**found.shell, "PATH": str(tools)})

    monkeypatch.setattr(agent_env, "layers", without_tmux)
    start(repo)
    runtime.send_message(SESSION, "human", "supervisor", "spawn sleep 0")
    # The tool's error, which comes once the spawn is undone, names the cause.
    wait_for(
        lambda: (
            f"tmux is not installed or not on PATH ({tools})"
            in tmux.run("capture-pane", "-p", "-J", "-t", f"={SESSION}:=supervisor")
        ),
        "spawn_worker's error",
    )
    assert [a.name for a in state.list_agents(SESSION)] == ["supervisor"]
    assert ("worker", state.FINISHED) in [(e.agent, e.kind) for e in state.list_events(SESSION)]
    assert runtime.session_worktrees(str(repo), SESSION) == {}
    assert runtime.git(str(repo), "branch", "--list", f"lado/{SESSION}/*") == ""
    # Its undo's own tmux call failed the same way, and every other step ran.
    note = "undo of the spawn of worker: close its window failed: TmuxMissing"
    assert note in (state.home() / "loop.log").read_text()


def test_worker_report_is_one_line_and_its_body_is_read_once(repo):
    start(repo)
    report = "send supervisor DONE: work.txt added | Status: DONE\\nFiles: work.txt\\nChecks: ok"
    runtime.spawn_worker(SESSION, report, name="w1")
    line = "[from w1] DONE: work.txt added (#2, 3 lines: call read_messages)"  # 1: its task
    wait_for(lambda: line in inputs("supervisor"), "the report")
    wait_for(lambda: message_states("supervisor") == [state.DELIVERED], "delivery")
    wait_status("supervisor", state.IDLE)
    supervisor_runs("read")
    [message] = seen("supervisor")["read"]
    assert (message["id"], message["from"], message["summary"]) == (2, "w1", "DONE: work.txt added")
    assert message["body"] == "Status: DONE\nFiles: work.txt\nChecks: ok"
    assert message_states("supervisor")[0] == state.READ
    supervisor_runs("read")
    assert seen("supervisor")["read"] == []
    wait_status("w1", state.IDLE)
    runtime.send_message(SESSION, "supervisor", "w1", "hello w1")
    wait_for(lambda: message_states("w1") == [state.READ, state.DELIVERED], "delivery")
    wait_status("w1", state.IDLE)
    # `lado log` of real events: spawns, statuses, messages both ways, a body indented.
    result = lado_cli("log", SESSION, "--agent", "w1")
    assert result.returncode == 0, result.stderr
    log = result.stdout.splitlines()
    at = log.index(next(x for x in log if "w1 → supervisor [read] DONE: work.txt added" in x))
    assert log[at + 1 : at + 4] == ["    Status: DONE", "    Files: work.txt", "    Checks: ok"]
    lines = [line.split(" ", 1)[1] for line in log if line[:1] != " "]
    assert lines[0] == "w1: spawned (role worker, kit default, provider fake)"
    assert "w1: busy" in lines
    assert "w1: idle" in lines
    assert "supervisor → w1 [delivered] hello w1" in lines


def test_a_worker_keeps_a_file_of_its_worktree_as_an_artifact_and_attaches_it(repo):
    """Its `lado mcp` reads the relative path in the worker's folder, and the supervisor
    gets the artifact with the report."""
    start(repo)
    worker = runtime.spawn_worker(SESSION, "sleep 0", name="w1")
    wait_status("w1", state.IDLE)
    Path(worker.cwd, "out").mkdir()
    Path(worker.cwd, "out", "report.md").write_text("# Report\nall green\n")
    runtime.send_message(SESSION, "supervisor", "w1", "artifact_write report out/report.md")
    wait_for(lambda: "artifact_write" in seen("w1"), "the artifact written")
    assert seen("w1")["artifact_write"] == {
        "name": "report",
        "status": "created",
        "size": 19,
        "media_type": "text/markdown",
    }
    wait_status("w1", state.IDLE)
    runtime.send_message(SESSION, "supervisor", "w1", "send supervisor done --artifacts report")
    line = "[from w1] done (#4, 1 artifact: call read_messages)"  # 1: its task
    wait_for(lambda: got_line("supervisor", line), "the report with its artifact")
    wait_for(lambda: message_states("supervisor") == [state.DELIVERED], "delivery")
    supervisor_runs("read")
    [message] = seen("supervisor")["read"]
    assert message["artifacts"] == [
        {
            "name": "report",
            "title": None,
            "media_type": "text/markdown",
            "size": 19,
            "changed": False,
        }
    ]
    supervisor_runs("artifact_read report")
    assert seen("supervisor")["artifact_read"]["content"] == "# Report\nall green\n"
    [(_, record)] = artifacts.store().list(SESSION)
    assert artifacts.content(record) == b"# Report\nall green\n"


def test_a_worker_cannot_attach_a_file_of_lados_folder(repo):
    """The worker's `lado mcp` runs elsewhere, yet a path into LADO_HOME is refused with the
    rule, and nothing is written."""
    start(repo)
    runtime.spawn_worker(SESSION, "sleep 0", name="w1")
    wait_status("w1", state.IDLE)
    db = state.home() / "lado.db"
    runtime.send_message(SESSION, "supervisor", "w1", f"artifact_write db {db}")
    wait_for(lambda: "artifact_write_error" in seen("w1"), "the refusal")
    [error] = seen("w1")["artifact_write_error"]
    assert f"{db} is outside your folders" in error
    assert f"never from LADO's own folder ({state.home()})" in error
    assert "into your temporary folder first" in error
    assert artifacts.store().list(SESSION) == []


def test_supervisor_runs_waits_for_a_command_typed_with_queued_messages(repo):
    """The helper's own race: messages queued while the agent is busy are typed together,
    one line each, so the command is a line of the input, not all of it."""
    start(repo)
    runtime.send_message(SESSION, "human", "supervisor", "pause")
    wait_status("supervisor", state.BUSY)
    runtime.send_message(SESSION, "human", "supervisor", "sleep 0")  # queued

    def release_once_queued() -> None:  # while the helper waits for its command
        wait_for(lambda: len(message_states("supervisor")) == 3, "the helper's command")
        release("supervisor", 1)

    threading.Thread(target=release_once_queued, daemon=True).start()
    supervisor_runs("sleep 0.1")  # queued too, typed with the one before
    assert inputs("supervisor")[-1] == f"{human('sleep 0')}\n{human('sleep 0.1')}"


def test_the_model_a_cli_names_reaches_lado_db_list_agents_and_the_api(repo, monkeypatch):
    """The fake agent names its model and effort in its session-start hook, as Claude Code's
    SessionStart and Codex's hooks do: its record, its list_agents and the UI's API say
    them, with the CLI as their source."""
    from lado.server import models

    monkeypatch.setenv("FAKE_AGENT_MODEL", "fake-large")
    monkeypatch.setenv("FAKE_AGENT_EFFORT", "high")
    start(repo)
    runtime.spawn_worker(SESSION, "agents", name="w1")
    wait_for(lambda: "agents" in seen("w1"), "w1's list_agents")
    agent = state.get_agent(SESSION, "w1")
    assert (agent.model, agent.model_source, agent.effort, agent.effort_source) == (
        "fake-large",
        "cli",
        "high",
        "cli",
    )
    listed = {a["name"]: a for a in seen("w1")["agents"]}
    assert (listed["w1"]["model"], listed["w1"]["effort"]) == ("fake-large", "high")
    assert listed["supervisor"]["model_source"] == "cli"
    info = models.agent_info(agent)
    assert (info.model.name, info.model.words, info.effort.name) == (
        "fake-large",
        "CLI default",
        "high",
    )


def test_agent_that_switches_conversation_keeps_running(repo):
    """Like Claude Code's /resume: the conversation ends, the process goes on with another."""
    start(repo)
    tmux.send_text(SESSION, "supervisor", "switch")  # typed by the human
    wait_status("supervisor", state.STARTING)
    assert runtime.send_message(SESSION, "human", "supervisor", "hello").startswith("queued")
    release("supervisor", 1)  # it picked another conversation
    wait_for(lambda: message_states("supervisor") == [state.DELIVERED], "delivery")
    wait_status("supervisor", state.IDLE)
    assert human("hello") in inputs("supervisor")[-1].splitlines()
    statuses = [e.detail for e in state.list_events(SESSION) if e.kind == "status"]
    assert state.STOPPED not in statuses


def swallowed_report() -> None:
    """A dialog in the idle supervisor's window swallows a report typed into it. Its tests
    move time themselves (later) and take the production_retry_delays: the session loop
    must not type the report again before they do."""
    tmux.send_text(SESSION, "supervisor", "dialog")  # opened by the human, say
    assert runtime.send_message(SESSION, "w1", "supervisor", "report") == "sent"
    wait_for(lambda: "swallowed" in tmux.capture(SESSION, "supervisor"), "the dialog")
    assert message_states("supervisor") == [state.SENT]


def later(seconds: float) -> None:
    """As if `seconds` had passed since anything was typed or any hook ran, and since the
    test's `lado server` started (server.json's `started`, which holds back retyping:
    runtime._hold_until)."""
    with state.connect() as db:
        db.execute("UPDATE messages SET sent_at = sent_at - ?", (seconds,))
        db.execute("UPDATE agents SET seen_at = seen_at - ?", (seconds,))
    info = server_run.running()
    if info is not None and "started" in info:
        path = server_run.info_path()
        record = json.loads(path.read_text())
        record["started"] -= seconds
        path.write_text(json.dumps(record))


def test_a_swallowed_message_is_typed_again_with_the_next_one(repo, production_retry_delays):
    start(repo)
    swallowed_report()
    # Queued first: whichever sweep finds the report due (this send's or the loop's) types
    # it with the queue.
    assert runtime.send_message(SESSION, "w1", "supervisor", "ping").startswith("queued")
    later(runtime.RETRY_DELAYS[0])
    wait_for(lambda: message_states("supervisor") == [state.DELIVERED] * 2, "delivery")
    assert inputs("supervisor") == ["[from w1] report\n[from w1] ping"]


def test_a_swallowed_message_is_typed_again_after_a_hook_of_its_agent(
    repo, production_retry_delays
):
    start(repo)
    swallowed_report()
    tmux.send_text(SESSION, "supervisor", "sleep 0")  # the human goes on
    wait_for(lambda: inputs("supervisor") == ["sleep 0"], "the human's input")
    wait_status("supervisor", state.IDLE)
    # Due only once its hooks ran: no sweep pastes it again while the human types.
    later(runtime.RETRY_DELAYS[0])
    wait_for(lambda: message_states("supervisor") == [state.DELIVERED], "delivery")
    assert inputs("supervisor") == ["sleep 0", "[from w1] report"]


def test_nothing_is_typed_into_an_agent_that_asks_the_human(repo, production_retry_delays):
    start(repo)
    swallowed_report()
    tmux.send_text(SESSION, "supervisor", "ask")
    wait_status("supervisor", state.WAITING)
    later(runtime.RETRY_DELAYS[-1] * 10)
    assert runtime.send_message(SESSION, "w1", "supervisor", "ping").startswith("queued")
    tmux.send_text(SESSION, "supervisor", "yes")  # the human answers
    wait_for(lambda: state.DELIVERED in message_states("supervisor"), "delivery")
    assert inputs("supervisor")[:2] == ["ask", {"answer": "yes"}]


def holding(agent: str, n: int) -> None:
    """Wait until the agent holds its turn for the n-th time (fake agent's `hold`)."""
    wait_for(lambda: f"holding {n}" in tmux.capture(SESSION, agent), f"{agent} holding {n}")


def run_hook(agent: str, event: str, key: str) -> None:
    """Run the agent's hook as its CLI would on its own, e.g. an async hook that comes late."""
    config = json.loads((state.home() / "agents" / SESSION / agent / "fake.json").read_text())
    payload = json.dumps({"key": key})
    instance = state.get_agent(SESSION, agent).instance
    env = {**os.environ, agent_token.VARIABLE: agent_token.mint(SESSION, agent, instance)}
    subprocess.run(config["hooks"][event], input=payload, text=True, env=env, check=True)


def waiting_agents() -> list[str]:
    return [w.agent.name for w in state.waiting_items(SESSION) if w.agent]


def test_only_the_answer_to_its_request_ends_an_agent_s_wait(repo):
    start(repo)
    tmux.send_text(SESSION, "supervisor", "wait k1\nresume k2\nhold\nresume k1\nhold")
    holding("supervisor", 1)
    # Another request's answer, e.g. a subagent's tool: the human is still needed.
    assert status("supervisor") == state.WAITING
    assert waiting_agents() == ["supervisor"]
    assert lado_cli("ls").stdout.splitlines()[1].split()[3] == state.WAITING
    tmux.send_text(SESSION, "supervisor", "go on")
    holding("supervisor", 2)
    assert status("supervisor") == state.BUSY  # answered, and still in its turn
    assert waiting_agents() == []
    tmux.send_text(SESSION, "supervisor", "go on")
    wait_status("supervisor", state.IDLE)
    run_hook("supervisor", "resumed", "k1")  # late: after the turn's end
    assert status("supervisor") == state.IDLE


@pytest.mark.parametrize("provider", ["fake", "fake-paste"])
def test_an_agent_whose_work_runs_on_after_its_turn_is_background_and_takes_messages(
    repo, provider
):
    start(repo, provider)
    # From LADO: the human's message would get a reminder, typed in at once too.
    assert runtime.send_message(SESSION, "lado", "supervisor", "background") == "sent"
    wait_status("supervisor", state.BACKGROUND)
    assert lado_cli("ls").stdout.splitlines()[1].split()[3] == state.BACKGROUND
    # Typed in at once and confirmed, as for an idle agent.
    assert runtime.send_message(SESSION, "lado", "supervisor", "sleep 0") == "sent"
    wait_for(lambda: message_states("supervisor") == [state.DELIVERED] * 2, "delivery")
    # That turn ends with no work left running: idle.
    wait_status("supervisor", state.IDLE)
    assert inputs("supervisor") == ["[from lado] background", "[from lado] sleep 0"]
    statuses = [
        e.detail
        for e in state.list_events(SESSION)
        if e.agent == "supervisor" and e.kind == state.STATUS
    ]
    assert statuses[-4:] == [state.BUSY, state.BACKGROUND, state.BUSY, state.IDLE]


def test_an_answer_returns_an_agent_that_waited_from_background_to_background(repo):
    start(repo)
    runtime.send_message(SESSION, "lado", "supervisor", "background")  # no reminder
    wait_status("supervisor", state.BACKGROUND)
    run_hook("supervisor", "waiting", "k1")  # e.g. a background subagent's dialog
    assert status("supervisor") == state.WAITING
    run_hook("supervisor", "resumed", "k1")
    assert status("supervisor") == state.BACKGROUND


def test_an_agent_waiting_after_failed_messages_gets_them_when_its_turn_ends(
    repo, production_retry_delays
):
    start(repo)
    swallowed_report()
    for attempt in range(2, 2 + len(runtime.RETRY_DELAYS)):  # every paste is swallowed
        tmux.send_text(SESSION, "supervisor", "dialog")
        later(runtime.RETRY_DELAYS[-1])
        runtime.sweep(SESSION)
        wait_for(
            lambda n=attempt: tmux.capture(SESSION, "supervisor").count("swallowed") == n,
            f"paste {attempt} swallowed",
        )
    later(runtime.RETRY_DELAYS[-1])
    runtime.sweep(SESSION)
    assert message_states("supervisor")[0] == state.FAILED
    assert status("supervisor") == state.WAITING
    # The human answered the dialog; the agent works and a tool of it ends.
    run_hook("supervisor", "resumed", "x")
    assert status("supervisor") == state.BUSY
    assert message_states("supervisor")[0] == state.PENDING  # back in the queue, not typed
    assert inputs("supervisor") == []
    tmux.send_text(SESSION, "supervisor", "sleep 0")  # its turn, which ends
    wait_for(lambda: got_line("supervisor", "[from w1] report"), "the report at the turn's end")
    assert inputs("supervisor")[0] == "sleep 0"


def test_stop_kills_agents_and_keeps_worktrees(repo):
    start(repo)
    worker = runtime.spawn_worker(SESSION, "sleep 0", name="w1")
    wait_status("w1", state.IDLE)
    result = subprocess.run(
        [sys.executable, "-m", "lado.cli", "stop", SESSION],
        capture_output=True,
        text=True,
        env=os.environ,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert f"kept worktree {worker.cwd}" in result.stdout
    assert not tmux.has_session(SESSION)
    assert state.get_session(SESSION).stopped_at
    assert state.list_agents(SESSION) == []
    assert Path(worker.cwd, ".git").exists()


def windows() -> list[str]:
    return tmux.run("list-windows", "-t", f"={SESSION}", "-F", "#{window_name}").split()


def lado_cli(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "lado.cli", *args],
        capture_output=True,
        text=True,
        env=os.environ,
        check=False,
    )


def database() -> bytes:
    return agent_helpers.database()


def test_cli_refuses_to_migrate_under_running_sessions_and_stop_all_migrates(repo):
    """A command refuses to migrate, so does the stop of one of two sessions; `lado stop
    --all` kills both, waits for their loops, migrates and marks them stopped."""
    start(repo)
    runtime.start_session(str(repo), "other", None, "fake")
    agent_helpers.wait_for(
        lambda: state.get_agent("other", "supervisor").status == state.IDLE,
        "other's supervisor to be idle",
        "other",
    )
    agent_helpers.previous_schema()  # as an older LADO, running these sessions, left it
    before = database()
    result = lado_cli("ls")
    assert result.returncode == 1
    assert f'under the running sessions: "{SESSION}", "other"' in result.stderr
    assert "`lado stop --all`" in result.stderr
    assert database() == before
    assert state.pending_migration() == (state.SCHEMA_VERSION - 1, [SESSION, "other"])
    result = lado_cli("stop", SESSION)
    assert result.returncode == 1
    assert "`lado stop --all`" in result.stderr and '"other"' in result.stderr
    assert tmux.has_session(SESSION) and tmux.has_session("other")
    assert database() == before
    result = lado_cli("stop", "--all")
    assert result.returncode == 0, result.stderr
    assert f'Stopped session "{SESSION}"' in result.stdout
    assert 'Stopped session "other"' in result.stdout
    assert not tmux.has_session(SESSION) and not tmux.has_session("other")
    assert state.pending_migration() is None
    assert all(state.get_session(s).stopped_at for s in (SESSION, "other"))


def doctor_line(name: str) -> str | None:
    out = lado_cli("doctor").stdout
    assert "upgraded under a running session" not in out
    return next((line for line in out.splitlines() if f"] {name}: " in line), None)


def test_doctor_on_an_older_schema_says_what_upgrades_it_and_changes_nothing(repo):
    """lado doctor never migrates: on an older lado.db it says `lado ls` or `lado start`
    upgrades it, or names the session running in tmux that keeps it from that."""
    start(repo)
    runtime.start_session(str(repo), "gone", None, "fake")
    agent_helpers.wait_for(
        lambda: state.get_agent("gone", "supervisor").status == state.IDLE,
        "gone's supervisor to be idle",
        "gone",
    )
    tmux.kill_session("gone")  # its tmux died without `lado stop`
    agent_helpers.previous_schema()
    before = database()
    older, known = state.SCHEMA_VERSION - 1, state.SCHEMA_VERSION
    assert doctor_line("lado.db") == (
        f'[warn] lado.db: schema {older}, this LADO knows {known}, and the sessions "{SESSION}" '
        "run on it"
    )
    assert database() == before
    tmux.kill_session(SESSION)
    assert doctor_line("lado.db") == (
        f"[info] lado.db: schema {older}, this LADO knows {known}: lado ls or lado start "
        "upgrades it (its backup goes to backups/)"
    )
    assert database() == before
    assert not (state.home() / "backups").exists()


def test_a_running_agent_on_an_older_schema_changes_nothing_and_is_told_why(repo):
    """LADO upgraded in place under a running session: its agent's hooks, its `lado mcp`
    and its session loop run the new code, and none of them migrates."""
    start(repo)
    # Its loop runs: in `server` mode the server's keeper takes the session within a second
    # of its start, and takes none of a database of another schema.
    wait_for(lambda: loop.running(SESSION), "the session's loop")
    agent_helpers.previous_schema()
    before = database()
    upgraded = "LADO was upgraded under a running session"
    # The human types into the agent's window: its hooks run, and it calls a tool.
    tmux.send_text(SESSION, "supervisor", "read")
    wait_for(
        lambda: upgraded in tmux.capture(SESSION, "supervisor").replace("\n", ""),
        "the tool's error in the agent's window",
    )
    hooks_log = state.home() / "hooks.log"
    wait_for(lambda: hooks_log.exists() and upgraded in hooks_log.read_text(), "hooks.log")
    loop_log = state.home() / "loop.log"
    wait_for(lambda: f"{SESSION}: loop ended: " in loop_log.read_text(), "the loop's end")
    assert upgraded in loop_log.read_text().splitlines()[-1]
    assert database() == before
    assert "500 internal error" not in hooks_log.read_text()
    assert _journaled() == []


def supervisor_runs(command: str) -> None:
    """Have the supervisor run `command` and wait until its turn is over. LADO may type it
    together with messages queued before (one line each): it is one line of an input."""
    before = len(inputs("supervisor"))
    runtime.send_message(SESSION, "human", "supervisor", command)
    wait_for(lambda: got_line("supervisor", human(command), before), command)
    wait_status("supervisor", state.IDLE)


def worker_commits() -> state.Agent:
    """Spawn w1 and commit a file on its branch, as the worker would, once it has done its
    task: it has read it, and is idle after that. Idle alone is no proof: its session start
    makes it idle before its queue, the task, is handed over."""
    worker = runtime.spawn_worker(SESSION, "sleep 0", name="w1")
    wait_for(
        lambda: not agent_helpers.unreceived(SESSION, "w1") and status("w1") == state.IDLE,
        "w1 to be idle with its task read",
    )
    Path(worker.cwd, "work.txt").write_text("done\n")
    runtime.git(worker.cwd, "add", "work.txt")
    runtime.git(worker.cwd, "commit", "-q", "-m", "work")
    return worker


def test_supervisor_finishes_a_merged_worker(repo):
    start(repo)
    worker = worker_commits()
    runtime.git(str(repo), "merge", "-q", "--ff-only", worker.branch)
    supervisor_runs("finish w1")
    assert state.get_agent(SESSION, "w1") is None
    assert windows() == ["supervisor"]
    assert not Path(worker.cwd).exists()
    assert runtime.git(str(repo), "branch", "--list", worker.branch) == ""
    assert (repo / "work.txt").read_text() == "done\n"
    result = lado_cli("log", SESSION, "--agent", "w1")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1].endswith(" w1: finished (merged)"), result.stdout
    agents = [line.split()[0] for line in lado_cli("ls").stdout.splitlines()[1:]]
    assert agents == ["supervisor"]  # not the line with the repo: its path can hold "w1"


def test_supervisor_discards_a_worker_s_unmerged_and_uncommitted_work(repo):
    start(repo)
    worker = worker_commits()
    Path(worker.cwd, "draft.txt").write_text("not committed\n")
    supervisor_runs("finish w1 discard")
    assert state.get_agent(SESSION, "w1") is None
    assert windows() == ["supervisor"]
    assert not Path(worker.cwd).exists()
    assert runtime.git(str(repo), "branch", "--list", worker.branch) == ""
    assert not (repo / "work.txt").exists()
    finished = [e for e in state.list_events(SESSION) if e.kind == state.FINISHED]
    assert [(e.agent, e.detail) for e in finished] == [("w1", "discarded")]


def test_unmerged_worker_is_finished_only_with_discard(repo):
    start(repo)
    worker = worker_commits()
    supervisor_runs("finish w1")
    # The tool's result as the agent printed it, its lines wrapped at the window's width.
    screen = "".join(tmux.capture(SESSION, "supervisor").splitlines())
    assert "is not merged into main" in screen
    assert windows() == ["supervisor", "w1"]
    wait_status("w1", state.IDLE)
    result = lado_cli("finish", SESSION, "w1", "--discard")
    assert result.returncode == 0, result.stderr
    assert windows() == ["supervisor"]
    assert not Path(worker.cwd).exists()
    assert runtime.git(str(repo), "branch", "--list", worker.branch) == ""
    assert state.list_events(SESSION)[-1].detail == "discarded"
    assert state.get_agent(SESSION, "w1") is None
    assert not (state.home() / "hooks.log").exists()
