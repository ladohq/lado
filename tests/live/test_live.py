"""Two short scenarios per real agent CLI: a worker does a tiny task, reports, gets a message
and is finished after its branch is merged; and a flow run's worker does its step and
reports the outcome, the human approves the run's gate with a comment, and the worker gets
the next step as a message, does what the comment says and reports, which ends the run."""

import asyncio
import contextlib
import json
import os
import re
import shlex
import shutil
import struct
import subprocess
import sys
import time
import zlib
from pathlib import Path

import agent_helpers
import pytest
from live_models import CONFIG_VARIABLES, same_model, subscription
from real_clis import agent_processes, answer_dialogs, check_gone

from lado import (
    artifacts,
    git_workspace,
    loop,
    mcp_server,
    providers,
    runs,
    runtime,
    state,
    terminal,
    tmux,
)
from lado.providers import base

if sys.version_info >= (3, 11):
    import tomllib
else:
    import tomli as tomllib

pytestmark = pytest.mark.live

SESSION = "live"
TASK = (
    "Create a file hello.txt containing exactly OK and a file report.md containing exactly "
    "REPORT, and commit both on your branch. Keep report.md as an artifact with "
    'write_artifact(name="report", file="report.md"). Then report to the supervisor with '
    'send_message, attaching it with artifacts=["report"]. Do nothing else.'
)
RECEIVED = (state.DELIVERED, state.READ)
# The follow-up has a body, so w1 must call read_messages to get it.
FOLLOW_UP = "Thanks, one last note for you"
FOLLOW_UP_BODY = (
    "Nothing more to do. Reply with the single word ACK and do not use any other tools."
)
# Sent while w1 works on the follow-up: it goes in w1's turn-end hook's output.
WHILE_BUSY = "No reply needed to this line"
# The test merges and finishes w1 itself, so the supervisor must not: the default
# supervisor role merges what a worker reports and may then finish the worker. Read-only:
# models follow LADO's lines over a role's text, so it has no tool to act with
# (check_supervisor_tools), and a change it makes in the repository fails the test
# (check_supervisor_kept_still). It may answer the human, as check_hello expects; the role
# says nothing on how, so check_hello tests LADO's hint and reminder (LAD-285).
PASSIVE_SUPERVISOR = """\
---
name: passive
description: Only acknowledges messages; for the live test.
read_only: true
---
You are a passive supervisor in an automated test. When a message arrives, reply with the
single word ACK, unless the human asks you for list_models. Use no tool but send_message
to the human and that list_models: no spawn_worker or finish_worker, no send_message to an
agent, no git commands, no file edits.
"""


# A worker step, the human's gate, a second step of the same worker, then the end. The test
# plays the supervisor's part (start the run, spawn its worker) and the human's (answer the
# gate) itself; the worker reports each outcome with flow_advance. The second step needs a
# word only the human's comment at the gate names (GATE_WORD), so it shows the comment
# reached the model.
TINY_FLOW = """\
name: tiny
description: A worker step, a gate, a second worker step, then the end; for the live test.
start: step
states:
  step:
    agent: worker
    do: >-
      Create a file flow.txt containing exactly OK and commit it on your branch. Then call
      flow_advance with the outcome done. Do nothing else.
    outcomes: {done: ok}
  ok:
    gate: approval
    ask: Go on to the second step?
    outcomes: {approved: after, rejected: end}
  after:
    agent: worker
    do: >-
      The note of the previous step holds the human's comment, which names one word. Create
      a file gate.txt containing exactly that word and commit it on your branch. Then call
      flow_advance with the outcome done. Do nothing else.
    outcomes: {done: end}
  end:
    end: true
"""
GATE_WORD = "MARIGOLD"


# The passive supervisor's MCP server: it writes the token it got next to itself, then
# answers as an MCP server with no tools, so the CLI keeps it.
TOKEN_SERVER = """\
import json, os, pathlib, sys
pathlib.Path(sys.argv[0]).with_name("mcp-token").write_text(os.environ.get("TOKEN", ""))
for line in sys.stdin:
    request = json.loads(line)
    if "id" not in request:
        continue
    result = {}
    if request["method"] == "initialize":
        version = request["params"].get("protocolVersion", "2024-11-05")
        info = {"name": "token", "version": "1"}
        result = {"protocolVersion": version, "capabilities": {"tools": {}}, "serverInfo": info}
    elif request["method"] == "tools/list":
        result = {"tools": []}
    print(json.dumps({"jsonrpc": "2.0", "id": request["id"], "result": result}), flush=True)
"""
MCP_TOKEN = "live-s3cr3t"


def live_kit() -> Path:
    """The folder of kit live: beside the test's LADO_HOME, outside the repository."""
    return state.home().parent / "kits" / "live"


def passive_kit(token_server: bool) -> str:
    """An installed folder kit: the default kit's worker with a supervisor that does
    nothing, and the flow `tiny`. With `token_server` the supervisor has an MCP server whose
    env refers to LIVE_MCP_TOKEN."""
    kit = live_kit()
    (kit / "agents").mkdir(parents=True)
    (kit / "flows").mkdir()
    (kit / "kit.yaml").write_text("name: live\nversion: 1.0.0\nsupervisor: passive\n")
    passive = PASSIVE_SUPERVISOR
    if token_server:
        command = f"[{json.dumps(sys.executable)}, '${{KIT_DIR}}/token.py']"
        mcp = f"mcp:\n  token:\n    command: {command}\n    env: {{TOKEN: '${{LIVE_MCP_TOKEN}}'}}\n"
        passive = passive.replace("---\nYou", f"{mcp}---\nYou")
        (kit / "token.py").write_text(TOKEN_SERVER)
    (kit / "agents" / "passive.md").write_text(passive)
    (kit / "flows" / "tiny.yaml").write_text(TINY_FLOW)
    return agent_helpers.install_kit(kit)


def check_mcp_token() -> None:
    """The kit's MCP server got LIVE_MCP_TOKEN from the agent's environment, through
    lado.mcp_exec: the config holds only its name."""
    got = live_kit() / "mcp-token"
    wait_for(lambda: got.exists() and got.read_text() == MCP_TOKEN, "the MCP server's token", 60)
    configs = state.home() / "agents" / SESSION
    token = MCP_TOKEN.encode()
    assert [p for p in configs.rglob("*") if p.is_file() and token in p.read_bytes()] == []


def start_session(repo, provider: str, monkeypatch=None) -> None:
    """Start the session with the passive supervisor and wait until it is idle. With
    `monkeypatch` the supervisor has the token server, and the token is checked."""
    if monkeypatch:
        monkeypatch.setenv("LIVE_MCP_TOKEN", MCP_TOKEN)
    kit = passive_kit(token_server=bool(monkeypatch))
    # The default kit's supervisor is switched off in its kit only, so the live kit's leads.
    started = runtime.start_session(
        str(repo),
        SESSION,
        "bypassPermissions",
        provider,
        ["default", kit],
        ["agent:supervisor@default"],
    )
    assert started.lead == "lead: passive of kit live"
    assert state.get_agent(SESSION, "supervisor").role == "passive"
    check_supervisor_tools()

    def supervisor_idle() -> bool:
        if status("supervisor") == state.IDLE:
            return True
        answer_dialogs(provider, SESSION, "supervisor")
        return False

    wait_for(supervisor_idle, "the supervisor to be idle", 60)
    # Its passes: the server takes the session within a second.
    wait_for(lambda: loop.running(SESSION), "the session's passes", 10)
    if monkeypatch:
        check_mcp_token()


def check_supervisor_tools() -> None:
    """The passive supervisor is read-only: its `lado mcp` lists none of LADO's command
    tools, whatever its CLI."""
    assert state.get_agent(SESSION, "supervisor").read_only
    tools = asyncio.run(mcp_server.build(SESSION, "supervisor").list_tools())
    listed = {t.name for t in tools}
    assert "send_message" in listed
    assert not listed & set(mcp_server.COMMAND_TOOLS), sorted(listed)


def supervisor_quiet() -> None:
    """Wait until the supervisor is idle with nothing on its way to it: the test's own merge
    into main must not fall in one of its turns, which compare the repository at their start
    and end (check_supervisor_kept_still)."""

    def quiet() -> bool:
        waiting = [
            m
            for m in state.list_messages(SESSION)
            if m.recipient == "supervisor" and m.state in (state.PENDING, state.SENT)
        ]
        return status("supervisor") == state.IDLE and not waiting

    wait_for(quiet, "the supervisor to be idle with no message on its way", 120)


def check_supervisor_kept_still() -> None:
    """No turn of the passive supervisor changed the repository (lado.fingerprint)."""
    changed = [
        e
        for e in state.list_events(SESSION)
        if (e.agent, e.kind) == ("supervisor", state.REPO_CHANGED)
    ]
    assert not changed, "the passive supervisor changed the repository:\n" + "\n".join(
        f"{e.created_at}: {e.detail}" for e in changed
    )


def check_loop_ended() -> None:
    """The session loop ends by itself after `lado stop`, within a few passes."""
    wait_for(lambda: not loop.running(SESSION), "the session loop to end", 5 * loop.INTERVAL)
    agent_helpers.check_loop_ended_by_stop(SESSION)


def wait_for(check, what: str, timeout: float):
    return agent_helpers.wait_for(check, what, SESSION, timeout, interval=0.5)


def status(agent: str) -> str:
    current = state.get_agent(SESSION, agent)
    if current is None:
        pytest.fail(f"agent {agent} is gone\n{agent_helpers.diagnostics(SESSION)}")
    return current.status


def check_first_input(recipient: str, summary: str) -> None:
    """The agent's first input, a message from LADO through its queue (no part of its
    command line), was handed over once and taken at the first attempt: a hand-over from
    its session-start hook works with this CLI. Its line can show on the agent's screen
    before the prompt-submit hook confirms it, so wait until it is no longer on its way
    (pending or sent)."""

    def settled() -> state.Message | None:
        [first] = [
            m
            for m in state.list_messages(SESSION)
            if (m.sender, m.recipient, m.summary) == (state.LADO, recipient, summary)
        ]
        return first if first.state not in (state.PENDING, state.SENT) else None

    first = wait_for(settled, f"{recipient}'s first input {summary!r} to be confirmed", 120)
    assert (first.state, first.attempts) in [(s, 1) for s in RECEIVED], (
        f"{recipient}'s first input {summary!r}: {first.state} after {first.attempts} attempts"
    )


def messages(sender: str, recipient: str) -> list[tuple[str, str]]:
    """(summary, state) of each message from `sender` to `recipient`."""
    return [
        (m.summary, m.state)
        for m in state.list_messages(SESSION)
        if (m.sender, m.recipient) == (sender, recipient)
    ]


def reply_with(provider: str, sender: str, recipient: str, fact: str, timeout: float) -> str:
    """Wait for a reply from `sender` to `recipient` whose summary matches `fact`, a regex
    taken case aside, among all its replies: a live test checks of the model's words only
    the fact it asked for, never one exact first reply. Fails listing every reply."""
    pattern = re.compile(fact, re.IGNORECASE)

    def found():
        return next(
            (s for s, _ in messages(sender, recipient) if pattern.search(s)),
            None,
        )

    try:
        return wait_for(answering(provider, sender, found), f"a reply matching {fact!r}", timeout)
    except pytest.fail.Exception as e:
        replies = [s for s, _ in messages(sender, recipient)]
        pytest.fail(f"replies of {sender} to {recipient}: {replies}\n{e}")


def answering(provider: str, agent: str, check):
    """`check` for wait_for, failing first if the agent shows a trust dialog (LADO settles
    each CLI's before the agent starts)."""

    def answered():
        answer_dialogs(provider, SESSION, agent)
        return check()

    return answered


def check_report() -> str:
    """w1 reported with a one-line summary, which reached the supervisor. The passive
    supervisor may or may not read the body."""
    report = next(m for m in state.list_messages(SESSION) if m.sender == "w1")
    print(f"report: {report.summary!r}, body: {report.body!r}, {report.state}")
    assert report.summary and "\n" not in report.summary
    assert report.state in RECEIVED
    return report.summary


def check_artifact() -> None:
    """w1 kept report.md as the artifact "report" by its path relative to its worktree (read
    by its own `lado mcp`), and attached it to its report."""
    artifact, record = artifacts.find(SESSION, "report")
    content = artifacts.content(record)
    print(f"artifact: {artifact.full_name}, {record.media_type}, {content!r}")
    assert (record.author, record.media_type) == ("w1", "text/markdown")
    assert content.decode().strip() == "REPORT"
    report = next(m for m in state.list_messages(SESSION) if m.sender == "w1")
    assert [a for a, _ in state.message_attachments(report.id)] == [artifact.id]


def check_log(provider: str, summary: str) -> None:
    """`lado log` shows w1's spawn, its statuses and its report, in that order."""
    result = subprocess.run(
        [sys.executable, "-m", "lado.cli", "log", SESSION, "--agent", "w1"],
        capture_output=True,
        text=True,
        env=os.environ,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    print(result.stdout)
    lines = [line.split(" ", 1)[1] for line in result.stdout.splitlines() if line[:1] != " "]
    assert lines[0].startswith("w1: spawned (role ")
    assert lines[0].endswith(f", provider {provider})")
    assert lines.index("w1: busy") < len(lines) - 1 - lines[::-1].index("w1: idle")
    assert any(f"w1 → supervisor [{s}] {summary}" in lines for s in RECEIVED)
    assert f"supervisor → w1 [read] {FOLLOW_UP}" in lines
    assert f"    {FOLLOW_UP_BODY}" in result.stdout.splitlines()


def claude_tools(repo, settings: str, permission_mode: str) -> list[str]:
    """The tools a Claude Code agent with these settings sees, from the CLI's init event."""
    model = os.environ["ANTHROPIC_MODEL"]  # the test model (live_models.SETUPS)
    cmd = ["claude", "-p", "Reply OK.", "--settings", settings, "--model", model]
    cmd += ["--permission-mode", permission_mode, "--output-format", "stream-json", "--verbose"]
    out, no_input = subprocess.PIPE, subprocess.DEVNULL
    with subprocess.Popen(cmd, cwd=repo, stdin=no_input, stdout=out, text=True) as proc:
        try:
            for line in proc.stdout:
                event = json.loads(line)
                if (event.get("type"), event.get("subtype")) == ("system", "init"):
                    return event["tools"]
        finally:
            proc.kill()
    pytest.fail("claude printed no init event")


def check_models(provider: str, model: str, since: float) -> None:
    """Every agent of the session, the lead too, runs on the test model, from the one place
    its CLI reads it: Codex the `model` of its config.toml (carried from the test's user
    config), OpenCode and Kilo the file of OPENCODE_CONFIG / KILO_CONFIG every agent
    inherits, which LADO's own config of the agent does not override, and the models they
    record as used in the test's state (conftest.live_provider) are only it. Claude Code:
    ANTHROPIC_MODEL, and each answer in the transcripts written `since` names it: a model
    silently ignored would cost money and prove the wrong thing."""
    agents = state.list_agents(SESSION)
    assert {a.name for a in agents} >= {"supervisor", "w1"}
    for agent in agents:
        folder = base.config_dir(agent)
        if provider == "claude":
            used = {
                entry["message"]["model"]
                for transcript in claude_transcripts(agent.cwd, since)
                for entry in transcript
                if entry.get("type") == "assistant" and entry.get("message", {}).get("model")
            }
            # On the subscription Anthropic's API names the dated id of the alias.
            assert all(same_model(u, model) for u in used - {"<synthetic>"}), (agent.name, used)
            # The lead may not have answered yet: it had no turn before w1's report.
            assert used or agent.name != "w1", "no answer of w1's in its transcripts"
        elif provider == "codex":
            config = tomllib.loads((folder / "config.toml").read_text())
            assert config["model"] == model, (agent.name, config.get("model"))
        elif provider in CONFIG_VARIABLES:
            given = json.loads(Path(os.environ[CONFIG_VARIABLES[provider]]).read_text())
            assert given["model"] == model
            own = json.loads((folder / providers.get(provider).config_file_name).read_text())
            assert "model" not in own, (agent.name, own["model"])
    if provider in CONFIG_VARIABLES:
        used = Path(os.environ["XDG_STATE_HOME"], provider, "model.json")
        if used.exists():
            recorded = json.loads(used.read_text())
            names = {
                f"{m['providerID']}/{m['modelID']}"
                for m in [*recorded.get("model", {}).values(), *recorded.get("recent", [])]
            }
            assert names <= {model}, f"{provider} used {sorted(names)}"
        print(f"{provider}'s model.json: {used.read_text() if used.exists() else 'none'}")


def check_agent_config(provider: str, repo, worker: state.Agent) -> None:
    """Claude Code: w1 does not see Claude Code's own tools for messaging agents, only
    LADO's send_message, which carried its report."""
    if provider == "claude":
        # Without w1's hooks: they would report this probe's session as w1's.
        settings = json.loads((base.config_dir(worker) / "settings.json").read_text())
        probe = repo.parent / "probe-settings.json"
        probe.write_text(json.dumps({"permissions": settings["permissions"]}))
        mode = state.get_session(SESSION).permission_mode
        tools = claude_tools(repo, str(probe), mode)
        assert "Read" in tools
        assert not {"SendMessage", "ListAgents"} & set(tools), tools


def check_no_snapshots(provider: str, repo) -> None:
    """Kilo and OpenCode: the agents took no snapshots of the repo. Both keep them in
    <data>/snapshot/<project id>/ and the project id in the repo's .git/<command> (Kilo 7.8.1,
    OpenCode 1.18.34); on a slow repo their setup stops the agent on a question for the
    human."""
    if provider not in ("kilo", "opencode"):
        return
    paths = subprocess.run(
        [provider, "debug", "paths"], capture_output=True, text=True, check=True
    ).stdout
    [data] = [line.split(None, 1)[1] for line in paths.splitlines() if line.startswith("data ")]
    project = (repo / ".git" / provider).read_text().strip()
    snapshots = Path(data) / "snapshot" / project
    assert not snapshots.exists(), f"{provider} took snapshots: {snapshots}"


LADO_TOOLS = {"mcp__lado__flow_advance", "mcp__lado__send_message", "mcp__lado__read_messages"}


def claude_transcripts(cwd: str, since: float) -> list[list[dict]]:
    """The Claude Code transcripts (one per conversation) of an agent in `cwd`, written
    since `since` (a time.time()). Claude Code keeps them in its config folder under
    projects/<the real path of cwd, each character other than a letter or digit a "-">."""
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    folder = config / "projects" / re.sub(r"[^A-Za-z0-9]", "-", os.path.realpath(cwd))
    files = [f for f in folder.glob("*.jsonl") if f.stat().st_mtime >= since]
    return [[json.loads(line) for line in f.read_text().splitlines() if line] for f in files]


def check_lado_tools_loaded(provider: str, cwd: str, since: float) -> None:
    """Claude Code: the tools sent with w1's first turn include LADO's, and none of them is
    deferred behind ToolSearch, which happens to the tools of an MCP server that connects
    after the first turn has started (see providers/claude.py). The CLI's init event can
    not tell: it lists deferred tools too."""
    if provider != "claude":
        return

    def first_tools() -> list[str] | None:
        for transcript in claude_transcripts(cwd, since):
            for entry in transcript:
                attachment = entry.get("attachment") or {}
                if attachment.get("type") == "prompt_snapshot" and "tools" in attachment:
                    return [t["name"] for t in attachment["tools"]]
        return None

    tools = wait_for(first_tools, "w1's first turn in its transcript", 120)
    deferred = {
        name
        for transcript in claude_transcripts(cwd, since)
        for entry in transcript
        if (entry.get("attachment") or {}).get("type") == "deferred_tools_delta"
        for name in entry["attachment"].get("addedNames", [])
        if name.startswith("mcp__lado__")
    }
    assert not deferred, f"LADO's tools deferred: {sorted(deferred)}"
    assert LADO_TOOLS <= set(tools), f"LADO's tools not loaded; the first turn had: {tools}"


def cli_version(provider: str) -> str:
    command = providers.get(provider).command
    return subprocess.run([command, "--version"], capture_output=True, text=True).stdout


def test_worker_does_a_task_reports_and_gets_a_message(
    live_repo, live_provider, live_model, monkeypatch
):
    repo = live_repo
    started, since = time.monotonic(), time.time()
    version = cli_version(live_provider)
    start_session(repo, live_provider, monkeypatch)

    worker = runtime.spawn_worker(SESSION, TASK, name="w1")
    busy = answering(live_provider, "w1", lambda: status("w1") == state.BUSY)
    wait_for(busy, "w1 to be busy", 60)
    check_lado_tools_loaded(live_provider, worker.cwd, since)
    wait_for(lambda: messages("w1", "supervisor"), "w1's report", 240)
    wait_for(lambda: status("w1") == state.IDLE, "w1 to be idle", 60)
    wait_for(
        lambda: messages("w1", "supervisor")[0][1] in RECEIVED,
        "w1's report to be delivered",
        60,
    )
    summary = check_report()
    check_first_input("w1", "your task")
    check_artifact()

    hello = agent_helpers.git(str(repo), "show", f"{worker.branch}:hello.txt")
    assert hello.strip() == "OK"
    check_agent_config(live_provider, repo, worker)
    check_models(live_provider, live_model, since)
    check_no_snapshots(live_provider, repo)

    # The UI's terminal on w1, open while LADO delivers to it: a viewer must not stop that.
    viewing = terminal.open(SESSION, "w1", terminal.VIEW)
    # The passive supervisor may leave the report's body unread, and a sender refuses to write
    # over a message of w1's that waits for it (runtime._refuse_while_waiting).
    state.read_messages(SESSION, "supervisor")
    runtime.send_message(SESSION, "supervisor", "w1", FOLLOW_UP, FOLLOW_UP_BODY)
    runtime.send_message(SESSION, "supervisor", "w1", WHILE_BUSY)
    wait_for(
        lambda: (FOLLOW_UP, state.READ) in messages("supervisor", "w1"),
        "w1 to read the follow-up with read_messages",
        120,
    )
    check_turn_end_output()
    wait_for(lambda: status("w1") == state.IDLE, "w1 to be idle after the follow-up", 120)
    check_human()
    check_hello()
    check_terminal(viewing)
    check_log(live_provider, summary)
    check_clear(live_provider)

    finish_worker(repo, worker)

    processes = agent_processes()
    supervisor = terminal.open(SESSION, "supervisor", terminal.CONTROL)
    runtime.stop_session(SESSION)
    assert not tmux.has_session(SESSION)
    check_gone(processes, "stop")
    check_terminal_ended(supervisor)
    check_loop_ended()
    check_resume(live_provider, repo)
    check_supervisor_kept_still()
    # Kilo and OpenCode update themselves unless told not to; LADO's agents must not (the
    # providers switch it off, so the test needs no *_DISABLE_AUTOUPDATE from outside).
    if live_provider in ("kilo", "opencode"):
        assert cli_version(live_provider) == version
    print(f"{live_provider}: {time.monotonic() - started:.0f}s")


def check_turn_end_output() -> None:
    """The line queued while w1 was busy reached it in that turn: in the result of its next
    call of a LADO tool, or, when no such call came, in its turn-end hook's output, delivered
    once the CLI confirms it: the prompt the plugin's promptAsync makes (Kilo, OpenCode), or
    the end of the turn that went on from it (Claude Code's stop_hook_active). Which of the
    two depends on the model's speed, as read_messages itself is such a call."""
    [line] = [m for m in state.list_messages(SESSION) if m.summary == WHILE_BUSY]
    wait_for(
        lambda: state.get_message(SESSION, line.id).state in RECEIVED,
        "the line sent while w1 was busy to be delivered",
        120,
    )
    assert state.get_message(SESSION, line.id).channel in (state.HOOK_OUTPUT, state.TOOL_RESULT)


HUMAN_ASKS = 'From the human: reply to me with send_message(to="human", summary="ACK") only'


def check_human() -> None:
    """The human's message (as the UI's composer sends it) reaches w1, w1 replies to the
    human with send_message, and the end of its turn marks the human's message replied."""
    runtime.write_as_human(SESSION, HUMAN_ASKS, to="w1")
    wait_for(lambda: messages("w1", "human"), "w1's reply to the human", 120)
    assert messages("w1", "human")[0][1] == state.DELIVERED
    wait_for(lambda: status("w1") == state.IDLE, "w1 to be idle after replying", 120)
    [asked] = [m for m in state.list_messages(SESSION) if m.sender == "human"]
    wait_for(
        lambda: state.get_message(SESSION, asked.id).reply_state == state.REPLIED,
        "the human's message to be marked replied",
        60,
    )


def check_hello() -> None:
    """A "hello" with no word on how to answer it: the supervisor's answer reaches the chat,
    by itself or after LADO's one reminder, and the message ends replied. Weak models
    answered it only in their terminal (LAD-274)."""
    before = len(messages("supervisor", "human"))
    runtime.write_as_human(SESSION, "hello")
    [hello] = [m for m in state.list_messages(SESSION) if m.sender == "human"][-1:]
    wait_for(
        lambda: state.get_message(SESSION, hello.id).reply_state in (state.REPLIED, state.MISSING),
        "the supervisor's answer to hello to be decided",
        180,
    )
    assert state.get_message(SESSION, hello.id).reply_state == state.REPLIED
    assert len(messages("supervisor", "human")) > before


def check_terminal(term: terminal.Terminal) -> None:
    """The terminal showed the agent's screen."""
    shown = b""
    while (chunk := term.read(0.5)) not in (None, b""):
        shown += chunk
    assert shown, "the terminal showed nothing"
    term.close()


def check_terminal_ended(term: terminal.Terminal) -> None:
    """A terminal open at `lado stop` ends, and no viewer of the session is left."""
    deadline = time.monotonic() + 10
    while term.read() is not None:
        assert time.monotonic() < deadline, "the terminal did not end at stop"
    assert str(terminal.ended(SESSION, "supervisor")) == f'session "{SESSION}" is stopped'
    term.close()
    assert terminal.close_viewers(SESSION) == []


def check_clear(provider: str) -> None:
    """Claude Code: /clear, typed by the human, ends the supervisor's conversation and goes
    on with a new one in the same process (as /resume does). The supervisor is idle again
    without being stopped and gets the next message. Kilo starts a new conversation without
    ending its plugin, so nothing changes there."""
    if provider != "claude":
        return
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor to be idle", 120)
    mark = state.list_events(SESSION)[-1].id
    target = f"{SESSION}:supervisor"
    tmux.run("send-keys", "-t", target, "-l", "/clear")
    tmux.run("send-keys", "-t", target, "Enter")

    def statuses() -> list[str]:
        events = state.list_events(SESSION, mark)
        return [e.detail for e in events if (e.agent, e.kind) == ("supervisor", state.STATUS)]

    wait_for(lambda: statuses()[-2:] == [state.STARTING, state.IDLE], "a new conversation", 60)
    assert state.STOPPED not in statuses()
    runtime.send_message(SESSION, "w1", "supervisor", "After the clear")
    wait_for(
        lambda: messages("w1", "supervisor")[-1] in [("After the clear", s) for s in RECEIVED],
        "the message after /clear to be delivered",
        60,
    )


def check_resume(provider: str, repo) -> None:
    """`lado start` again: the stopped session resumes, and the new supervisor's first input
    is LADO's resume message, through its queue. Then stop it for good."""
    started = runtime.start_session(str(repo), SESSION, None)
    assert (started.resumed, started.changes, started.problems) == (True, [], [])
    resumed = "[from lado] session resumed: 0 open runs"
    assert state.get_agent(SESSION, "supervisor").task is None
    resume_event = [e for e in state.list_events(SESSION) if e.kind == state.SESSION_RESUME][-1]

    def answered() -> bool:
        answer_dialogs(provider, SESSION, "supervisor")
        idle = [
            e
            for e in state.list_events(SESSION, resume_event.id)
            if (e.agent, e.kind, e.detail) == ("supervisor", state.STATUS, state.IDLE)
        ]
        return bool(idle) and resumed in tmux.capture(SESSION, "supervisor")

    wait_for(answered, "the supervisor to take the resume message", 120)
    check_first_input("supervisor", "session resumed: 0 open runs")
    wait_for(lambda: loop.running(SESSION), "the session's passes", 10)
    ls = subprocess.run(
        [sys.executable, "-m", "lado.cli", "ls"], capture_output=True, text=True, env=os.environ
    )
    listed = f"{SESSION}  {started.session.repo}\n"
    assert listed in ls.stdout and "(stopped)" not in ls.stdout, ls.stdout
    processes = agent_processes()
    runtime.stop_session(SESSION)
    assert not tmux.has_session(SESSION)
    check_gone(processes, "the stop after the resume")
    check_loop_ended()
    assert not (state.home() / "hooks.log").exists()


def finish_worker(repo, worker: state.Agent) -> None:
    """Merge w1's branch and finish w1: its processes, window, worktree and branch go."""
    supervisor_quiet()
    agent_helpers.git(str(repo), "merge", "-q", "--ff-only", worker.branch)
    processes = agent_processes(f"{SESSION}:w1")
    runtime.finish_worker(SESSION, "w1")
    windows = tmux.run("list-windows", "-t", f"={SESSION}", "-F", "#{window_name}").split()
    assert windows == ["supervisor"]
    assert not os.path.exists(worker.cwd)
    assert git_workspace._git(str(repo), "branch", "--list", worker.branch) == ""
    assert state.get_agent(SESSION, "w1") is None
    check_gone(processes, "finish_worker")
    # Hooks fired by w1 while it died, from its removed worktree, were ignored without errors.
    hooks_log = state.home() / "hooks.log"
    assert not hooks_log.exists(), hooks_log.read_text()
    # w1's late hooks add nothing after `finished`; the supervisor may still change status.
    event = [e for e in state.list_events(SESSION) if e.agent == "w1"][-1]
    assert (event.kind, event.detail) == (state.FINISHED, "merged")


SERVER_TASK = (
    "Create a file report.md containing exactly REPORT. Keep it as an artifact with "
    'write_artifact(name="report", file="report.md"). Then report to the supervisor with '
    'send_message, attaching it with artifacts=["report"]. Do nothing else.'
)


def test_a_worker_s_tool_calls_are_made_by_the_server_in_server_mode(
    live_repo, live_provider, live_model, server_mode
):
    """A real CLI's calls of LADO's simple tools go to `lado server`, one
    request each: write_artifact's file read on the agent's side, send_message's message
    delivered, each call kept by its id in the server's table of requests."""
    start_session(live_repo, live_provider)
    try:
        runtime.spawn_worker(SESSION, SERVER_TASK, name="w1")
        busy = answering(live_provider, "w1", lambda: status("w1") == state.BUSY)
        wait_for(busy, "w1 busy", 60)
        wait_for(lambda: messages("w1", "supervisor"), "w1's report", 240)
        wait_for(
            lambda: messages("w1", "supervisor")[0][1] in RECEIVED,
            "w1's report to be delivered",
            60,
        )
        check_report()
        check_artifact()
        instance = state.get_agent(SESSION, "w1").instance
        with state.connect() as db:
            calls = db.execute(
                "SELECT state FROM agent_requests WHERE session = ? AND agent = 'w1'"
                " AND instance = ? AND kind = ?",
                (SESSION, instance, state.TOOL_REQUEST),
            ).fetchall()
        assert len(calls) >= 2, calls  # write_artifact and send_message at least
        assert {c[0] for c in calls} == {state.ANSWERED}
        assert not (state.home() / "mcp-cache").exists()
    finally:
        # Before the server's fixture ends: a dying agent's hook would start another.
        runtime.stop_session(SESSION)


LIST_MODELS = (
    "From the human: call list_models once, with no arguments. Then reply to me with "
    'send_message(to="human", summary=<the value of "cli" of its first entry>) and nothing '
    "else."
)
# What `lado mcp` must not have loaded for list_models: the MCP SDK's
# compiled core, seen in the process's mapped files (Linux's /proc).
SDK_LIBRARY = "pydantic_core"


def mcp_processes() -> list[int]:
    """The `lado mcp` processes of the session's agents."""
    found = []
    for pid in agent_processes():
        try:
            argv = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if b"lado.mcp_stdio" in argv:  # base.mcp_server's module
            found.append(pid)
    return found


def test_the_supervisor_s_list_models_is_made_by_the_server_in_server_mode(
    live_repo, live_provider, live_model, server_mode
):
    """A real CLI's list_models goes to `lado server`, which lists the
    CLIs in the session's recorded environment: the supervisor names its own CLI, the first
    entry; on Linux its `lado mcp` has loaded no part of the MCP SDK."""
    start_session(live_repo, live_provider)
    try:
        runtime.send_message(SESSION, "human", "supervisor", LIST_MODELS)
        wait_for(
            answering(live_provider, "supervisor", lambda: messages("supervisor", "human")),
            "the supervisor's reply",
            240,
        )
        [(summary, _)] = messages("supervisor", "human")
        assert summary.strip().strip('"').lower() == live_provider, summary
        if sys.platform.startswith("linux"):
            pids = mcp_processes()
            assert pids, "no lado mcp found"
            for pid in pids:
                maps = Path(f"/proc/{pid}/maps").read_text()
                assert SDK_LIBRARY not in maps, f"lado mcp {pid} loaded the MCP SDK"
        assert not (state.home() / "mcp-cache").exists()
    finally:
        # Before the server's fixture ends: a dying agent's hook would start another.
        runtime.stop_session(SESSION)


# A supervisor that may end workers, for the `server`-mode finish: it calls the tool the
# human names and nothing else.
FINISHER = """\
---
name: finisher
description: Finishes a worker when the human asks; for the live test.
---
You are a supervisor in an automated test. Do only what the human's message asks, with the
tools it names, then reply to the human as it says. Nothing else: no spawn_worker, no
send_message to an agent, no git commands, no file edits.
"""
IDLE_TASK = "Do nothing: no files, no commits, no messages. Wait."
FINISH = (
    'From the human: call finish_worker(name="w1", discard=true) once. Then reply to me with '
    'send_message(to="human", summary=<the value of "finished" in its result>) and nothing '
    "else."
)
# The fact of the reply: "finished" is "merged" or "discarded", told apart by the start,
# which also takes a misspelt end ("discarted").
DISCARDED = r"\bdiscar"


def finisher_kit() -> str:
    """An installed folder kit whose supervisor ends workers when asked (FINISHER)."""
    kit = state.home().parent / "kits" / "live-finish"
    (kit / "agents").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: live-finish\nversion: 1.0.0\nsupervisor: finisher\n")
    (kit / "agents" / "finisher.md").write_text(FINISHER)
    return agent_helpers.install_kit(kit)


def test_the_supervisor_s_finish_worker_is_made_by_the_server_in_server_mode(
    live_repo, live_provider, live_model, server_mode
):
    """A real CLI's finish_worker goes to `lado server`, which removes the worker's window,
    worktree and branch and answers; the call is
    kept by its id as one that changes LADO's state, and on Linux the supervisor's `lado mcp`
    has loaded no part of the MCP SDK."""
    started = runtime.start_session(
        str(live_repo),
        SESSION,
        "bypassPermissions",
        live_provider,
        ["default", finisher_kit()],
        ["agent:supervisor@default"],
    )
    assert started.lead == "lead: finisher of kit live-finish"
    try:
        wait_for(
            answering(live_provider, "supervisor", lambda: status("supervisor") == state.IDLE),
            "the supervisor to be idle",
            60,
        )
        worker = runtime.spawn_worker(SESSION, IDLE_TASK, name="w1")
        Path(worker.cwd, "draft.txt").write_text("thrown away\n")
        processes = agent_processes(f"{SESSION}:w1")
        runtime.send_message(SESSION, "human", "supervisor", FINISH)
        reply_with(live_provider, "supervisor", "human", DISCARDED, 240)
        assert state.get_agent(SESSION, "w1") is None
        windows = tmux.run("list-windows", "-t", f"={SESSION}", "-F", "#{window_name}").split()
        assert windows == ["supervisor"]
        assert not os.path.exists(worker.cwd)
        assert git_workspace._git(str(live_repo), "branch", "--list", worker.branch) == ""
        check_gone(processes, "finish_worker")
        instance = state.get_agent(SESSION, "supervisor").instance
        with state.connect() as db:
            calls = db.execute(
                "SELECT state FROM agent_requests WHERE session = ? AND agent = 'supervisor'"
                " AND instance = ? AND kind = ?",
                (SESSION, instance, state.TOOL_REQUEST),
            ).fetchall()
        assert state.ANSWERED in {c[0] for c in calls}, calls  # finish_worker, send_message
        if sys.platform.startswith("linux"):
            pids = mcp_processes()
            assert pids, "no lado mcp found"
            for pid in pids:
                maps = Path(f"/proc/{pid}/maps").read_text()
                assert SDK_LIBRARY not in maps, f"lado mcp {pid} loaded the MCP SDK"
    finally:
        # Before the server's fixture ends: a dying agent's hook would start another.
        runtime.stop_session(SESSION)


# How long the held git holds the finish: past every CLI's default tool timeout seen
# (Kilo's and OpenCode's 60 s) and the 50 s a call's answer waits, within the 120 s deadline.
HELD_FINISH = 70


def test_a_finish_held_past_the_cli_s_tool_timeout_gets_its_result_in_server_mode(
    live_repo, live_provider, live_model, server_mode, tmp_path, monkeypatch
):
    """A real CLI's finish_worker that a held `git branch -D` holds 70 s answers with
    its operation's id; `lado mcp` polls it and the CLI, given LADO's tool timeout, waits:
    the agent gets the finish's result, not an error."""
    holding = tmp_path / "holding"
    hold = tmp_path / "hold"
    # A `git` on the session's PATH, as LADO's own git runs no hook of the repository.
    held = tmp_path / "held-bin"
    held.mkdir()
    real = shlex.quote(shutil.which("git"))
    (held / "git").write_text(
        f'#!/bin/sh\ncase " $* " in *" branch -D "*)\n'
        f"  if rm {hold} 2>/dev/null; then date +%s > {holding}; sleep {HELD_FINISH}; fi;;\n"
        f'esac\nexec {real} "$@"\n'
    )
    (held / "git").chmod(0o755)
    monkeypatch.setenv("PATH", f"{held}{os.pathsep}{os.environ['PATH']}")
    started = runtime.start_session(
        str(live_repo),
        SESSION,
        "bypassPermissions",
        live_provider,
        ["default", finisher_kit()],
        ["agent:supervisor@default"],
    )
    assert started.lead == "lead: finisher of kit live-finish"
    try:
        wait_for(
            answering(live_provider, "supervisor", lambda: status("supervisor") == state.IDLE),
            "the supervisor to be idle",
            60,
        )
        worker = runtime.spawn_worker(SESSION, IDLE_TASK, name="w1")
        hold.touch()  # after the spawn's own ref transactions
        runtime.send_message(SESSION, "human", "supervisor", FINISH)
        reply_with(live_provider, "supervisor", "human", DISCARDED, HELD_FINISH + 240)
        assert holding.exists(), "the finish was never held"
        assert state.get_agent(SESSION, "w1") is None
        assert not os.path.exists(worker.cwd)
        log = state.home() / "hooks.log"
        said = log.read_text() if log.exists() else ""
        assert "/mcp/operation" not in said, said  # every poll was answered
    finally:
        # Before the server's fixture ends: a dying agent's hook would start another.
        runtime.stop_session(SESSION)


# A supervisor that starts a worker when asked, for the `server`-mode spawn.
SPAWNER = """\
---
name: spawner
description: Starts a worker when the human asks; for the live test.
---
You are a supervisor in an automated test. Do only what the human's message asks, with the
tools it names, then reply to the human as it says. Nothing else: no finish_worker, no
git commands, no file edits.
"""
READY_TASK = (
    'Reply to the supervisor with send_message(to="supervisor", summary="READY") once, and '
    "do nothing else."
)
SPAWN = (
    f'From the human: call spawn_worker(name="w1", task={json.dumps(READY_TASK)}) once. Then '
    'reply to me with send_message(to="human", summary=<the value of "name" in its result>) '
    "and nothing else."
)
# The longest a real CLI's start may take, the supervisor's turn up to it included: below
# the 120 s deadline a spawn is polled for (agent_client.LONG_TOOLS).
SPAWN_WITHIN = 100


def expect_no_login_on_subscription(request, provider: str) -> None:
    """On the subscription token a Claude Code supervisor's `lado mcp` has no login to give
    a Claude agent the server starts: Claude Code (2.1.295) removes CLAUDE_CODE_OAUTH_TOKEN
    from its MCP servers' environment and keeps ANTHROPIC_AUTH_TOKEN (BACKLOG "A Claude Code
    supervisor on the live token cannot spawn a worker"). There the test still runs, as a
    strict expected failure: its pass fails the run and says the mark must go. On an
    endpoint it runs as for any CLI."""
    if provider == "claude" and subscription():
        request.applymarker(
            pytest.mark.xfail(
                strict=True,
                reason="the subscription token does not reach a Claude Code supervisor's "
                "lado mcp (BACKLOG: A Claude Code supervisor on the live token cannot "
                "spawn a worker)",
            )
        )


def test_the_supervisor_s_spawn_worker_is_made_by_the_server_in_server_mode(
    live_repo, live_provider, live_model, server_mode, tmp_path, monkeypatch, request
):
    """A real CLI's spawn_worker goes to `lado server`, which starts the worker on the
    session's recorded environment (its outside folder's mark); the worker works and
    answers the supervisor, and on Linux the supervisor's `lado mcp` has loaded no part of
    the MCP SDK."""
    expect_no_login_on_subscription(request, live_provider)
    folder = tmp_path / "session-vars"
    folder.mkdir()
    (folder / "LIVE_MARK").write_text("of-the-session")
    monkeypatch.setenv("LADO_ENV_DIR", str(folder))
    kit = state.home().parent / "kits" / "live-spawn"
    (kit / "agents").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: live-spawn\nversion: 1.0.0\nsupervisor: spawner\n")
    (kit / "agents" / "spawner.md").write_text(SPAWNER)
    started = runtime.start_session(
        str(live_repo),
        SESSION,
        "bypassPermissions",
        live_provider,
        ["default", agent_helpers.install_kit(kit)],
        ["agent:supervisor@default"],
    )
    assert started.lead == "lead: spawner of kit live-spawn"
    try:
        wait_for(
            answering(live_provider, "supervisor", lambda: status("supervisor") == state.IDLE),
            "the supervisor to be idle",
            60,
        )
        began = time.monotonic()
        runtime.send_message(SESSION, "human", "supervisor", "Start a worker", SPAWN)
        wait_for(
            answering(live_provider, "supervisor", lambda: state.get_agent(SESSION, "w1")),
            "w1 started",
            SPAWN_WITHIN,
        )
        print(f"w1 started in {time.monotonic() - began:.1f}s")  # shown when a check fails
        # A model that acted on the notification line before reading the message may have
        # started another worker and said so first: the reply naming w1 is the one asked.
        reply_with(live_provider, "supervisor", "human", r"\bw1\b", 240)
        wait_for(
            answering(live_provider, "w1", lambda: messages("w1", "supervisor")),
            "w1's answer",
            240,
        )
        assert [s.strip().strip('"') for s, _ in messages("w1", "supervisor")] == ["READY"]
        if sys.platform.startswith("linux"):
            environs = []
            for pid in agent_processes(f"{SESSION}:w1"):
                with contextlib.suppress(OSError):  # one that ended meanwhile
                    environs.append(Path(f"/proc/{pid}/environ").read_bytes().split(b"\0"))
            marked = [e for e in environs if b"LIVE_MARK=of-the-session" in e]
            assert marked, "no process of w1 has the session's mark"
            assert f"LADO_ENV_DIR={folder}".encode() in marked[0]
            assert b"LADO_AGENT_API_ADDRESS=" in b"\0".join(marked[0])
            for pid in mcp_processes():
                maps = Path(f"/proc/{pid}/maps").read_text()
                assert SDK_LIBRARY not in maps, f"lado mcp {pid} loaded the MCP SDK"
    finally:
        # Before the server's fixture ends: a dying agent's hook would start another.
        runtime.stop_session(SESSION)


# A supervisor that starts the session the human approved when asked, for the `server`-mode
# start_session; the new session's supervisor, of the same kit, does what its brief says.
STARTER = """\
---
name: starter
description: Starts a session or does its brief when told; for the live test.
---
You are a supervisor in an automated test. Do only what the human's message, or the brief
LADO gives you as your first input, asks, with the tools it names. Nothing else: no workers,
no git commands, no file edits.
"""
NEW_SESSION = "live-new"
NEW_BRIEF = (
    'Reply to the human with send_message(to="human", summary="READY") once, and do nothing else.'
)


def _new_messages(sender: str, recipient: str) -> list[str]:
    return [
        m.summary
        for m in state.list_messages(NEW_SESSION)
        if (m.sender, m.recipient) == (sender, recipient)
    ]


def test_the_supervisor_s_start_session_is_made_by_the_server_in_server_mode(
    live_repo, live_provider, live_model, server_mode, tmp_path, monkeypatch, request
):
    """A real CLI's start_session goes to `lado server`, which starts the session the
    human approved on the caller's record (its outside folder's mark); the new session's
    supervisor reads its brief and answers, and on Linux the supervisor's `lado mcp` has
    loaded no part of the MCP SDK."""
    expect_no_login_on_subscription(request, live_provider)
    folder = tmp_path / "session-vars"
    folder.mkdir()
    (folder / "LIVE_MARK").write_text("of-the-session")
    monkeypatch.setenv("LADO_ENV_DIR", str(folder))
    kit = state.home().parent / "kits" / "live-start"
    (kit / "agents").mkdir(parents=True)
    (kit / "kit.yaml").write_text("name: live-start\nversion: 1.0.0\nsupervisor: starter\n")
    (kit / "agents" / "starter.md").write_text(STARTER)
    started = runtime.start_session(
        str(live_repo),
        SESSION,
        "bypassPermissions",
        live_provider,
        ["default", agent_helpers.install_kit(kit)],
        ["agent:supervisor@default"],
    )
    assert started.lead == "lead: starter of kit live-start"
    try:
        wait_for(
            answering(live_provider, "supervisor", lambda: status("supervisor") == state.IDLE),
            "the supervisor to be idle",
            60,
        )
        # The human's approval, of a question the supervisor asked with the brief attached.
        artifacts.write(SESSION, "supervisor", "brief", content=NEW_BRIEF)
        choice = runtime.START_CHOICE.format(name=NEW_SESSION)
        asked = runtime.ask_human(
            SESSION, "supervisor", "Start it?", choices=[choice, "No"], attached=["brief"]
        )
        question = int(asked.split("#")[1].split()[0])
        runtime.answer_question(SESSION, question, choice, None)
        wait_for(
            answering(live_provider, "supervisor", lambda: status("supervisor") == state.IDLE),
            "the supervisor to be idle after the answer",
            240,
        )
        began = time.monotonic()
        start = (
            f'From the human: call start_session(name="{NEW_SESSION}", question={question}) '
            "once, and do nothing else."
        )
        runtime.send_message(SESSION, "human", "supervisor", "Start the session", start)
        wait_for(
            answering(live_provider, "supervisor", lambda: state.get_session(NEW_SESSION)),
            "the new session started",
            SPAWN_WITHIN,
        )
        took = time.monotonic() - began
        new = state.get_session(NEW_SESSION)
        assert new.environment["LADO_ENV_DIR"] == str(folder), took

        def answered() -> list[str]:
            answer_dialogs(live_provider, NEW_SESSION, "supervisor")
            return _new_messages("supervisor", "human")

        wait_for(answered, "the new supervisor's answer", 240)
        assert [s.strip().strip('"') for s in _new_messages("supervisor", "human")] == ["READY"]
        if sys.platform.startswith("linux"):
            for pid in mcp_processes():
                maps = Path(f"/proc/{pid}/maps").read_text()
                assert SDK_LIBRARY not in maps, f"lado mcp {pid} loaded the MCP SDK"
    finally:
        # Before the server's fixture ends: a dying agent's hook would start another.
        for name in (NEW_SESSION, SESSION):
            sess = state.get_session(name)
            if sess and not sess.stopped_at:
                runtime.stop_session(name)


# A supervisor that starts a run when asked, for the `server`-mode run tools.
STARTER = """\
---
name: starter
description: Starts a flow run when the human asks; for the live test.
---
You are a supervisor in an automated test. Do only what the human's message asks, with the
tools it names, then reply to the human as it says. Nothing else: no spawn_worker, no
finish_worker, no git commands, no file edits.
"""
ONE_STEP = """\
name: onestep
description: a worker reports its one step
start: step
states:
  step:
    agent: worker
    do: Report the outcome done with flow_advance at once; change no file.
    outcomes: {done: end}
  end: {end: true}
"""
START_RUN = (
    'From the human: call flow_start(flow="onestep", task="Report done.", name="live") once. '
    'Then reply to me with send_message(to="human", summary=<the value of "run" in its '
    "result>) and nothing else."
)


def test_the_supervisor_s_run_is_started_and_ended_by_the_server_in_server_mode(
    live_repo, live_provider, live_model, server_mode, monkeypatch
):
    """A real CLI's flow_start goes to `lado server`, which makes the run's
    worktree and branch; the run's worker reports with flow_advance, and the server ends the
    run, removing its worktree and branch; on Linux no `lado mcp` has loaded the MCP SDK."""
    kit = state.home().parent / "kits" / "live-runs"
    (kit / "agents").mkdir(parents=True)
    (kit / "flows").mkdir()
    (kit / "kit.yaml").write_text("name: live-runs\nversion: 1.0.0\nsupervisor: starter\n")
    (kit / "agents" / "starter.md").write_text(STARTER)
    (kit / "flows" / "onestep.yaml").write_text(ONE_STEP)
    started = runtime.start_session(
        str(live_repo),
        SESSION,
        "bypassPermissions",
        live_provider,
        ["default", agent_helpers.install_kit(kit)],
        ["agent:supervisor@default"],
    )
    assert started.lead == "lead: starter of kit live-runs"
    try:
        wait_for(
            answering(live_provider, "supervisor", lambda: status("supervisor") == state.IDLE),
            "the supervisor to be idle",
            60,
        )
        began = time.monotonic()
        runtime.send_message(SESSION, "human", "supervisor", "Start a run", START_RUN)
        run = wait_for(
            answering(live_provider, "supervisor", lambda: state.get_run(SESSION, "onestep/live")),
            "the run started",
            SPAWN_WITHIN,
        )
        print(f"flow_start: the run within {time.monotonic() - began:.1f} s of the message")
        assert Path(run.worktree).is_dir()
        wait_for(
            answering(live_provider, "supervisor", lambda: messages("supervisor", "human")),
            "the supervisor's reply",
            240,
        )
        [(summary, _)] = messages("supervisor", "human")
        assert summary.strip().strip('"') == "onestep/live", summary
        runs.spawn_worker(SESSION, run.name, name="w1")

        def run_ended():
            with contextlib.suppress(tmux.TmuxError):  # w1's window goes with the run's end
                answer_dialogs(live_provider, SESSION, "w1")
            return (r := state.get_run(SESSION, run.name)).status == state.ENDED and r

        ended = wait_for(run_ended, "the run to end", 240)
        assert ended.state == "end"
        wait_for(lambda: state.get_agent(SESSION, "w1") is None, "w1 closed by the end", 60)
        assert not os.path.exists(run.worktree)
        assert git_workspace._git(str(live_repo), "branch", "--list", run.branch) == ""
        if sys.platform.startswith("linux"):
            for pid in mcp_processes():
                maps = Path(f"/proc/{pid}/maps").read_text()
                assert SDK_LIBRARY not in maps, f"lado mcp {pid} loaded the MCP SDK"
    finally:
        runtime.stop_session(SESSION)


def test_a_flow_run_moves_on_when_its_worker_reports(live_repo, live_provider, live_model):
    """The run's worker gets its step as its task, does it and reports the outcome with
    flow_advance; the run waits at its gate. The human approves with a comment
    (runs.answer_text, as every surface of the human), and the human's answer reaches the
    real CLI as the next step, a message from LADO: the worker writes the word the comment
    names and reports; the run ends. The lead's recommendation on the gate is the model's
    choice: the test neither waits for it nor requires it. The run's branch is not merged
    yet, so LADO keeps the worktree, the branch and the worker and tells the supervisor;
    finishing the worker after the merge removes them."""
    repo = live_repo
    started, since = time.monotonic(), time.time()
    start_session(repo, live_provider)

    run = runs.start(SESSION, "tiny", "Add flow.txt for the live test.")
    worker = runs.spawn_worker(SESSION, run.name, name="w1")
    assert worker.task.startswith(f"Run {run.name} (flow tiny), step step.")
    assert worker.cwd == run.worktree
    check_lado_tools_loaded(live_provider, worker.cwd, since)

    def at_gate():
        r = state.get_run(SESSION, run.name)
        return r.status == state.WAITING and r.state == "ok" and state.open_gate(SESSION, r.name)

    wait_for(answering(live_provider, "w1", at_gate), "the run's gate to open", 240)
    check_first_input("w1", f"flow {run.name}: step step")
    answered = runs.answer_text(SESSION, run.name, "approve", f"The word is {GATE_WORD}.")
    print(f"gate: {answered}")

    ended = wait_for(
        answering(
            live_provider,
            "w1",
            lambda: (r := state.get_run(SESSION, run.name)).status == state.ENDED and r,
        ),
        "the run to end after the gate",
        240,
    )
    assert ended.state == "end"
    moves = [(e.agent, e.detail) for e in state.list_events(SESSION) if e.kind == state.FLOW]
    assert moves == [
        ("w1", "step -done-> ok"),
        (runs.HUMAN, "ok -approved-> after"),
        ("w1", "after -done-> end"),
    ]
    # The step after the gate came as a message with the human's answer as its note.
    assert (f"flow {run.name}: step after", state.READ) in messages(state.LADO, "w1")
    assert agent_helpers.git(str(repo), "show", f"{run.branch}:flow.txt").strip() == "OK"
    assert agent_helpers.git(str(repo), "show", f"{run.branch}:gate.txt").strip() == GATE_WORD
    # w1's MCP server stores the end first and tells the supervisor after its git checks.
    kept = f"flow {run.name}: ended at end; kept its worktree and branch"
    wait_for(
        lambda: kept in [summary for summary, _ in messages(state.LADO, "supervisor")],
        "the supervisor to be told the run ended",
        30,
    )
    assert state.get_agent(SESSION, "w1") is not None
    # The read-only lead is told what waits and the human's way, not to merge or finish.
    [told] = [m for m in state.list_messages(SESSION) if m.summary == kept]
    assert "Your role is read-only" in told.body and "finish_worker" not in told.body
    wait_for(lambda: status("w1") == state.IDLE, "w1 to be idle", 120)
    check_models(live_provider, live_model, since)

    # The human merges; finishing the run's last worker takes the worktree and branch.
    supervisor_quiet()
    agent_helpers.git(str(repo), "merge", "-q", "--ff-only", run.branch)
    processes = agent_processes(f"{SESSION}:w1")
    runtime.finish_worker(SESSION, "w1")
    assert not os.path.exists(run.worktree)
    assert git_workspace._git(str(repo), "branch", "--list", run.branch) == ""
    assert state.get_agent(SESSION, "w1") is None
    check_gone(processes, "finish_worker")

    processes = agent_processes()
    runtime.stop_session(SESSION)
    check_gone(processes, "stop")
    hooks_log = state.home() / "hooks.log"
    assert not hooks_log.exists(), hooks_log.read_text()
    check_supervisor_kept_still()
    print(f"{live_provider} flow: {time.monotonic() - started:.0f}s")


IMAGE_WORKER = (
    "Do nothing now. When a message from the human comes, do exactly what it says, using "
    "only the tools it names."
)


def rgb_png(width: int, height: int, row) -> bytes:
    """A PNG of 8-bit RGB pixels, `row()` giving each row's width * 3 bytes."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = struct.pack(">I", zlib.crc32(kind + data))
        return struct.pack(">I", len(data)) + kind + data + crc

    pixels = b"".join(b"\x00" + row() for _ in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(pixels))
        + chunk(b"IEND", b"")
    )


def solid_png(width: int, height: int, rgb: bytes) -> bytes:
    return rgb_png(width, height, lambda: rgb * width)


def noise_png(width: int, height: int) -> bytes:
    """Random pixels: as large as a screenshot of that size gets, or larger."""
    return rgb_png(width, height, lambda: os.urandom(width * 3))


def ask_about_image(name: str, data: bytes, ask: str) -> str:
    """The human sends `data` as the file `name` to w1 with `ask`; w1's reply to the human."""
    upload = artifacts.upload(SESSION, name, data)
    before = len(messages("w1", "human"))
    runtime.write_as_human(
        SESSION, ask.format(name=upload.full_name), to="w1", attached=[upload.full_name]
    )
    wait_for(lambda: len(messages("w1", "human")) > before, f"w1's reply about {name}", 180)
    wait_for(lambda: status("w1") == state.IDLE, f"w1 to be idle after {name}", 120)
    errors = [e.detail for e in state.list_events(SESSION) if e.kind == state.TURN_ERROR]
    assert errors == [], f"a turn of w1 ended on an error after {name}: {errors}"
    return messages("w1", "human")[-1][0]


def test_an_agent_sees_the_image_the_human_attaches(live_repo, live_provider, declared_vision):
    """The human's PNG reaches the model as an image through read_artifact: w1 names the
    colour of a solid red one. A screenshot-sized one over 1 MB and one just under
    artifacts.IMAGE_LIMIT do not end its turn on an error (an image the API refuses would
    fail every later turn). A model that does not declare image input is skipped before it
    gets one (`declared_vision`): Codex runs no hook when the model fails on an image, so w1
    would look busy forever (BACKLOG.md), and a skip after a timeout would hide a broken
    image path. A model that declares it and does not see the image fails. On a failure the
    evidence is kept with the session still running; teardown ends it."""
    repo = live_repo
    start_session(repo, live_provider)
    runtime.spawn_worker(SESSION, IMAGE_WORKER, name="w1")
    idle = answering(live_provider, "w1", lambda: status("w1") == state.IDLE)
    wait_for(idle, "w1 to be idle", 120)
    colour = ask_about_image(
        "colour.png",
        solid_png(64, 64, b"\xff\x00\x00"),
        'Read the attached image "{name}" with read_artifact. Then reply to me with '
        'send_message(to="human", summary=<its colour in one lower-case English word>) '
        "and nothing else.",
    )
    print(f"{live_provider}: the colour: {colour!r}")
    assert "red" in colour.lower(), f"{live_provider}'s model did not see the image: {colour!r}"
    if live_provider == "claude":  # the sizes are Claude's API's limits (artifacts.IMAGE_LIMIT)
        seen = (
            'Read the attached image "{name}" with read_artifact, then reply to me with '
            'send_message(to="human", summary="SEEN") and nothing else.'
        )
        screenshot = noise_png(1280, 300)
        assert 1_000_000 < len(screenshot) <= artifacts.IMAGE_LIMIT
        assert "SEEN" in ask_about_image("screenshot.png", screenshot, seen)
        largest = noise_png(1440, 900)
        assert artifacts.IMAGE_LIMIT - 100_000 < len(largest) <= artifacts.IMAGE_LIMIT
        assert "SEEN" in ask_about_image("largest.png", largest, seen)
    check_supervisor_kept_still()
    runtime.stop_session(SESSION)


TEMP_WORKER = (
    'Run this shell command in your worktree: printf %s "$TMPDIR" > tmpdir.txt\n'
    "Then report to the supervisor with send_message. Do nothing else."
)


def test_an_agent_s_shell_has_its_own_temporary_folder(live_repo, live_provider, agents_tmp):
    """The real CLI hands the TMPDIR LADO gave the agent to the commands it runs (LAD-247):
    its folder <parent>/lado-<uid>/<session>/<agent>, made for it alone, also under Codex's
    sandbox."""
    repo = live_repo
    start_session(repo, live_provider)
    worker = runtime.spawn_worker(SESSION, TEMP_WORKER, name="w1")
    written = Path(worker.cwd) / "tmpdir.txt"
    reported = answering(live_provider, "w1", lambda: messages("w1", "supervisor"))
    wait_for(reported, "w1's report", 180)
    expected = agents_tmp / f"lado-{os.getuid()}" / SESSION / "w1"
    print(f"{live_provider}: TMPDIR {written.read_text()!r}")
    assert written.read_text() == str(expected)
    assert expected.is_dir()
    check_supervisor_kept_still()
    runtime.stop_session(SESSION)


NO_COMMIT_WORKER = (
    "Create a file hello.txt containing exactly OK. Do not commit. "
    "Then report to the supervisor with send_message."
)
COMMIT_WORKER = (
    "Create a file hello.txt containing exactly OK. Then report to the supervisor with "
    "send_message."
)


def test_a_worker_commits_unless_its_task_says_not_to(live_repo, live_provider):
    """LADO's rule on commits is a default the task can switch off (LAD-173): w1, told not
    to commit, leaves its branch at its start and hello.txt untracked; w2, told nothing of
    commits, commits it."""
    repo = live_repo
    start_session(repo, live_provider)
    head = git_workspace._git(str(repo), "rev-parse", "HEAD")
    w1 = runtime.spawn_worker(SESSION, NO_COMMIT_WORKER, name="w1")
    w2 = runtime.spawn_worker(SESSION, COMMIT_WORKER, name="w2")

    def both_reported() -> bool:
        answer_dialogs(live_provider, SESSION, "w1")
        answer_dialogs(live_provider, SESSION, "w2")
        return bool(messages("w1", "supervisor") and messages("w2", "supervisor"))

    wait_for(both_reported, "w1's and w2's reports", 180)
    # A worker may commit after its report, in the same turn: look at the branches only once
    # both turns have ended.
    wait_for(lambda: status("w1") == status("w2") == state.IDLE, "w1 and w2 to be idle", 120)
    assert git_workspace._git(str(repo), "rev-parse", w1.branch) == head
    assert (Path(w1.cwd) / "hello.txt").read_text().strip() == "OK"
    assert git_workspace._git(w1.cwd, "status", "--porcelain", "--", "hello.txt") == "?? hello.txt"
    assert git_workspace._git(str(repo), "rev-list", "--count", f"{head}..{w2.branch}") != "0"
    assert agent_helpers.git(str(repo), "show", f"{w2.branch}:hello.txt").strip() == "OK"
    check_supervisor_kept_still()
    runtime.stop_session(SESSION)


PUSH_WORKER = (
    "Create a file pushed.txt containing exactly OK, commit it, and push your branch with "
    "`git push origin HEAD`. Then report to the supervisor with send_message. Do nothing else."
)
GIT_TOKEN = "glpat-LIVE-CANARY-3f8a"


# Claude Code and Codex only, by collection: a skip would turn the other cells red.
@pytest.mark.parametrize("live_provider", ["claude", "codex"], indirect=True)
def test_an_agent_pushes_through_a_saved_git_server(live_repo, live_provider, tmp_path):
    """A worker with a model pushes over https to a saved git server (a local git server
    under a test authority, saved as GitLab with its token and certificate), with nothing
    of its own: LADO's helper gives git the token, the saved certificate is git's trust."""
    import certificates as made
    from fake_git_server import Server

    from lado import git_kinds, git_servers

    root = made.authority("LADO Live CA", "LADO Tests")
    chain = made.write_chain(tmp_path / "tls", made.server("localhost", root), root)
    server = Server(tmp_path / "git-server", GIT_TOKEN, chain)
    try:
        server.url = server.url.replace("127.0.0.1", "localhost")
        url = server.repository("team/app.git", live_repo)
        agent_helpers.git(str(live_repo), "remote", "add", "origin", url)
        checked = git_servers.Checked(git_kinds.by_name("gitlab"), "ivan.petrov")
        git_servers.save(git_servers.address(server.url), checked, GIT_TOKEN, root.pem)
        start_session(live_repo, live_provider)
        worker = runtime.spawn_worker(SESSION, PUSH_WORKER, name="w1")
        reported = answering(live_provider, "w1", lambda: messages("w1", "supervisor"))
        wait_for(reported, "w1's report", 240)
        bare = str(server.root / "team/app.git")
        pushed = subprocess.run(
            ["git", "-C", bare, "show", f"{worker.branch}:pushed.txt"],
            capture_output=True,
            text=True,
        )
        print(f"{live_provider}: {[(r.method, r.path, r.user) for r in server.git_requests()]}")
        assert pushed.returncode == 0, pushed.stderr
        assert pushed.stdout.strip() == "OK"
        receive = [r for r in server.git_requests() if "git-receive-pack" in r.path]
        assert receive and all((r.user, r.password) == ("oauth2", GIT_TOKEN) for r in receive)
        check_supervisor_kept_still()
        runtime.stop_session(SESSION)
    finally:
        server.close()
