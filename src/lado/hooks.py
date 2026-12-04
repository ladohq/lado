"""Agent hooks: how LADO learns what each agent is doing.

An agent CLI runs a hook (lado.hook_entry) at points in an agent's lifecycle (configured
per agent by its provider). The provider translates its native event into a neutral one; this
module keeps statuses and the inbox. A hook must never break the agent, so errors are
logged, not raised.

The hook's client half is lado.hook_entry with lado.agent_client; `handle` and what it calls
are the logic of its server half (lado.agent_api), which checks the token and the launch
first.
"""

import json
import os
import time

from lado import agent_client, fingerprint, providers, runtime, state, telemetry
from lado.runtime import format_message

# How long a session-start hook holds the agent's first turn for LADO's MCP server.
MCP_READY_TIMEOUT = 20.0
MCP_READY_POLL = 0.02  # seconds between two looks; each look is one small query

# A read-only agent's fingerprint of its turn's start (lado.fingerprint), in its config
# folder, which goes with the agent: {"state": "open" | "continued" | "closed",
# "fingerprint": ...}. Open from the turn's start until its end, whose fingerprint it then
# holds, closed; continued when the queue went in the turn-end hook's output, so that end
# starts the next turn.
OPEN_STATES = ("open", "continued")
BASELINE = "read-only-baseline.json"
# The time a fingerprint may take, the client's rule (lado.agent_client), for the hooks of an
# agent launched without the client's arguments: the server half takes it then.
STARTUP_RESERVE = agent_client.STARTUP_RESERVE
QUEUE_RESERVE = agent_client.QUEUE_RESERVE
budget = agent_client.budget
# LADO's one reminder for a message from the human the agent's turn did not answer in the
# chat (state.check_replies). "Else do nothing" keeps needless replies to a thanks rare: the
# text measured in the experiment of LAD-274.
REPLY_REMINDER = (
    "your answer to the human's message #{id} went only to your terminal, which the human"
    ' does not see. If it needs an answer, use send_message(to="human") or ask_human; else'
    " do nothing."
)
# LADO's one reminder of the messages whose text the agent's turn left unread
# (state.check_unread), as many named as fit one line (unread_reminder).
UNREAD_REMINDER = (
    "you have not read {messages}: call read_messages to get {its} text; if it asks nothing"
    " of you, do nothing."
)


def unread_reminder(unread: list[state.Message]) -> str:
    """UNREAD_REMINDER for `unread`, naming as many as fit state.SUMMARY_LIMIT and counting
    the rest: read_messages returns them all anyway."""
    names = [f"#{m.id} from {m.sender}" for m in unread]
    one = len(names) == 1
    for shown in range(len(names), 0, -1):
        rest = len(names) - shown
        listed = ", ".join(names[:shown]) + (f", … ({rest} more)" if rest else "")
        text = UNREAD_REMINDER.format(
            messages=f"{'message' if one else 'messages'} {listed}", its="its" if one else "their"
        )
        if len(text) <= state.SUMMARY_LIMIT:
            return text
    return runtime.cut_summary(text)


def deadline(provider: providers.Provider, native: str, started: float) -> float | None:
    """When (time.monotonic) a hook of `native` started at `started` must be done with its
    fingerprint; None when the CLI waits for it with no limit."""
    return agent_client.deadline(provider.hook_limit(native), started)


def _wait_for_mcp(session: str, agent: state.Agent, until: float | None = None) -> None:
    """Return when the agent's CLI has listed the tools of this launch's LADO MCP server
    (lado.mcp_server records it), or after MCP_READY_TIMEOUT, or at `until` (time.monotonic)
    when that comes first: the hook's deadline in the server (HookCall.wait_until)."""
    deadline = time.monotonic() + MCP_READY_TIMEOUT
    cut = until is not None and until < deadline
    if cut:
        deadline = until
    while not state.has_event(session, agent.name, state.MCP_READY, agent.instance):
        if time.monotonic() >= deadline:
            within = "the hook's deadline" if cut else f"{MCP_READY_TIMEOUT}s"
            _log(
                f"{session}/{agent.name}: LADO's MCP server listed no tools within "
                f"{within}; the first turn starts without them"
            )
            return
        time.sleep(MCP_READY_POLL)


def _log(text: str) -> None:
    telemetry.bounded_append(state.home() / "hooks.log", f"{text}\n")


def _baseline_path(me: state.Agent):
    return providers.base.config_path(me) / BASELINE


def _read_baseline(me: state.Agent) -> dict | None:
    try:
        return json.loads(_baseline_path(me).read_text())
    except (OSError, ValueError):
        return None


def _write_baseline(me: state.Agent, kind: str, taken: fingerprint.Fingerprint | None) -> None:
    """After the event's transaction commits: a file, which a rollback would not undo."""
    state.after_commit(lambda: _put_baseline(me, kind, taken))


def _put_baseline(me: state.Agent, kind: str, taken: fingerprint.Fingerprint | None) -> None:
    path = _baseline_path(me)
    if not path.parent.is_dir():
        return  # the agent's config folder is gone with the agent
    temporary = path.with_name(f"{BASELINE}.{os.getpid()}")
    temporary.write_text(json.dumps({"state": kind, "fingerprint": taken}))
    os.replace(temporary, path)


def _fingerprint(
    session: str,
    me: state.Agent,
    by: float | None,
    snapshot: agent_client.Snapshot | None,
) -> fingerprint.Fingerprint | None:
    """The fingerprint of the read-only agent's repository now: the client's `snapshot`, or
    taken here without one (a hook of an agent launched without the client's arguments);
    None, told as repo_check_failed, when it could not be taken in time."""
    if snapshot is None:
        snapshot = agent_client.snapshot(me.cwd, state.get_session(session).repo, by)
    if "fingerprint" in snapshot:
        return snapshot["fingerprint"]
    reason = snapshot["failed"]
    _log(f"{session}/{me.name}: could not check {me.name}'s repository: {reason}")
    runtime.repo_check_failed(session, me.name, reason)
    return None


def _compare(session: str, me: state.Agent, now, end_seen: bool) -> None:
    """Tell the changes since the open baseline of its turn's start, if there is one."""
    baseline = _read_baseline(me)
    if baseline is None:
        _log(f"{session}/{me.name}: no fingerprint of its turn's start; nothing to compare")
    elif baseline.get("state") in OPEN_STATES and baseline.get("fingerprint"):
        if changes := fingerprint.diff(baseline["fingerprint"], now):
            runtime.repo_changed(session, me.name, changes, end_seen)


def _turn_start(
    session: str, me: state.Agent, by: float | None, snapshot: agent_client.Snapshot | None
) -> None:
    """A read-only agent's turn starts: its fingerprint is the turn's open baseline. One
    still open means the previous turn ended with no turn-end hook (e.g. the human's Esc in
    Claude Code): compared first, as far as now. A continued one is replaced: the turn
    that goes on from the hook's output runs this hook too (OpenCode's and Kilo's
    chat.message for promptAsync), and its end was seen."""
    now = _fingerprint(session, me, by, snapshot)
    if now is None:
        _write_baseline(me, "closed", None)  # nothing to compare this turn with
        return
    baseline = _read_baseline(me)
    if baseline and baseline.get("state") == "open":
        _compare(session, me, now, end_seen=False)
    _write_baseline(me, "open", now)


def _turn_end(
    session: str, me: state.Agent, by: float | None, snapshot: agent_client.Snapshot | None
) -> fingerprint.Fingerprint | None:
    """A read-only agent's turn ends: compared with its start, then closed with this
    fingerprint; before the agent is idle, so before any queue is handed over (_idle)."""
    now = _fingerprint(session, me, by, snapshot)
    if now is not None:
        _compare(session, me, now, end_seen=True)
    _write_baseline(me, "closed", now)
    return now


def _not_ready(session: str, agent: state.Agent | None) -> bool:
    """A session start makes this agent ready: it is starting, or its CLI asks the human first
    and waits from its start (state.block), so this hook says the human answered. Any other
    wait stays: a compaction starts a session too."""
    if agent is None:
        return False
    if agent.status == state.STARTING:
        return True
    return agent.status == state.WAITING and agent.name in state.block_reasons(session)


def prepare(
    provider: providers.Provider,
    event: providers.Event,
    me: state.Agent,
    deadline: float | None = None,
    snapshot: agent_client.Snapshot | None = None,
    wait_until: float | None = None,
    queued: bool = False,
) -> agent_client.Snapshot | None:
    """What `event` of the agent `me` waits for before its transaction (lado.agent_api),
    never inside it: the write lock it takes holds every other session's hooks meanwhile. A
    session start of a CLI that holds its first turn waits for LADO's MCP server (to
    `wait_until` at most, the hook's deadline in the server); a read-only agent's turn hook
    without the client's `snapshot` takes the fingerprint here, by `deadline`
    (hooks.deadline). Returns the snapshot `handle` takes. A `queued` event (lado.agent_queue)
    holds nothing up and was not taken in its repository's state: it waits for nothing and
    takes no fingerprint."""
    if queued:
        if (
            event.kind in (providers.PROMPT_SUBMIT, providers.TURN_END)
            and snapshot is None
            and me.read_only
        ):
            return {"failed": "its hook's event waited in the queue without a fingerprint"}
        return snapshot
    if event.kind == providers.SESSION_START and provider.capabilities.hold_first_turn:
        # Claude Code starts the first turn when its session-start hooks are done, whether
        # its MCP servers are connected or not, and defers the tools of a server that
        # connects later behind its tool search, alwaysLoad or not. A weak model then may
        # not find flow_advance or send_message. So the hook waits for LADO's server. Not
        # for a note that `handle` drops.
        if not (event.note and not _not_ready(me.session, me)):
            _wait_for_mcp(me.session, me, wait_until)
    elif event.kind in (providers.PROMPT_SUBMIT, providers.TURN_END) and snapshot is None:
        if me.read_only:
            repo = state.get_session(me.session).repo
            snapshot = agent_client.snapshot(me.cwd, repo, deadline)
    return snapshot


def handle(
    provider: providers.Provider,
    event: providers.Event,
    session: str,
    agent: str,
    deadline: float | None = None,
    snapshot: agent_client.Snapshot | None = None,
    at: float | None = None,
    handed: list[int] | None = None,
    answered: bool = True,
) -> str | None:
    """Update the agent's status for `event`. Returns the hook output to print, if any; the
    ids of the messages in it go into `handed` when given (runtime.hand_over). `answered`
    False: nobody prints its output (a queued event, lado.agent_queue), so a turn's end has
    its queue typed in.
    `snapshot`: a read-only agent's fingerprint the client half took (lado.agent_client) or
    `prepare`; without it, it is taken here by `deadline` (hooks.deadline), when the CLI
    stops waiting for the hook. Its waits are `prepare`'s, before it: in lado.agent_api it
    runs in the event's transaction (state.transaction). `at`: when the hook began
    (time.time(), HookCall.started), which orders a turn's end against the latest turn's
    start; None orders nothing."""
    if event.kind == providers.HOOK_ERROR:
        # Not a sign that the agent took anything: no hook followed the hand-over it is
        # about, so sweep types those messages in (runtime._plan).
        _log(f"{session}/{agent}: {event.error}")
        return None
    # A note belongs to a start that makes the agent ready. Any later one says nothing of the
    # agent, and as a hook it would pass for a sign after what was typed in (runtime._plan).
    if event.note and not _not_ready(session, state.get_agent(session, agent)):
        return None
    if event.kind == providers.TURN_END and _late(session, agent, at):
        return None
    # First of all: the agent is alive, so what a dialog swallowed can go to it again.
    first = state.seen(session, agent)
    if first and event.kind != providers.SESSION_START:
        runtime.heard_at_start(session, agent)  # its CLI did not hold it after all
    if event.model or event.effort is not None:
        state.report_model(session, agent, event.model, event.effort, provider.same_model)
    if event.kind == providers.SESSION_START:
        typed_alone = event.ready and state.restart_typed(session, agent)
        current = state.get_agent(session, agent)  # its wait for LADO's MCP server: prepare
        # Messages that went nowhere made it wait, and state.seen has just brought them back: a
        # CLI that says it takes input now gets them. A dialog's wait, with its key, stays.
        lost = (
            current and event.ready and current.status == state.WAITING and not current.waiting_for
        )
        if _not_ready(session, current) or lost or typed_alone:
            # Ready: its first input (a worker's task, a resumed supervisor's messages from
            # LADO) is in its queue.
            if event.note:
                runtime.start_note(session, agent, event.note)
            _idle(provider, session, agent)
    elif event.kind == providers.PROMPT_SUBMIT:
        if at is not None:
            state.set_turn_at(session, agent, at)
        state.set_status(session, agent, state.BUSY)
        state.confirm_sent(session, agent, event.prompt, format_message)
        me = state.get_agent(session, agent)
        if me and me.read_only:
            _turn_start(session, me, deadline, snapshot)
    elif event.kind == providers.WAITING:
        state.wait(session, agent, event.key)
    elif event.kind == providers.RESUMED:
        # Busy again; its queue waits for the turn's end, as for any busy agent.
        state.resume(session, agent, event.key)
    elif event.kind == providers.TURN_END:
        # A turn that went on from the previous turn-end hook's output got the messages in
        # it: only those, as another Stop hook of the user's may have made it go on too. A
        # turn's end that does not say so did not take them: they wait to be typed in.
        if event.continued:
            state.confirm_channel(session, agent, state.HOOK_OUTPUT)
        else:
            state.output_not_taken(session, agent)
        # The human's messages this turn got: did it write to the human? If not, one
        # reminder each, which the inbox hands over below. Before the inbox is handed over,
        # so what the next turn gets is checked when that one ends. A turn that ended on an
        # error decides nothing: the next clean turn does.
        if not event.error:
            for unanswered in state.check_replies(session, agent):
                state.queue_message(
                    session, state.LADO, agent, REPLY_REMINDER.format(id=unanswered)
                )
            # Messages it got with a text it never read: one reminder for them all, once
            # each. Not those handed over below: it has not had its turn with them yet.
            unread = state.check_unread(session, agent)
            if unread:
                state.queue_message(session, state.LADO, agent, unread_reminder(unread))
        # Before the agent is idle: a resume planned for it holds while it stays idle, and
        # is dropped when the queue makes it busy now (state.schedule_resume).
        if event.error:
            runtime.turn_failed(
                session, agent, event.error, event.transient, event.background, event.details
            )
        else:
            state.reset_resumes(session, agent)
        me = state.get_agent(session, agent)
        # The lead's turn got requests for its recommendation and gave none: said so on
        # their cards. Not when LADO resumes it after a temporary error: its turn goes on.
        # Before the queue is handed over, so a request it gets now is not counted.
        if agent == runtime.SUPERVISOR and me and me.resume_at is None:
            state.recommendations_missed(session)
        ended = _turn_end(session, me, deadline, snapshot) if me and me.read_only else None
        output = _idle(provider, session, agent, event, handed, answered)
        if output and ended is not None:
            # The queue went in this hook's output: this end is the start of the turn that
            # goes on from it, which runs no prompt-submit hook in Claude Code and Codex.
            _write_baseline(me, "continued", ended)
        return output
    elif event.kind == providers.CONVERSATION_END:
        # Not ready while the next conversation loads: messages wait in the queue.
        state.set_status(session, agent, state.STARTING)
    elif event.kind == providers.CONVERSATION_START:
        # Ready again, as after the session's start.
        _idle(provider, session, agent)
    elif event.kind == providers.SESSION_END:
        runtime.agent_ended(session, agent, "its CLI exited")
    return None


def _late(session: str, agent: str, at: float | None) -> bool:
    """Whether a turn's end whose hook began `at` comes from before the agent's latest turn
    start (state.set_turn_at): its CLI did not wait for the hook (Claude Code's StopFailure,
    the plugin's session.idle of Kilo and OpenCode), and the next prompt's hook reached LADO
    first. Such an end says nothing of the running turn: logged, and nothing else changes.
    Without either time, nothing is late."""
    if at is None:
        return False
    me = state.get_agent(session, agent)
    if me is None or me.turn_at is None or at >= me.turn_at:
        return False
    _log(
        f"{session}/{agent}: a turn's end from before its latest turn's start "
        f"({me.turn_at - at:.3f} s earlier); ignored"
    )
    return True


def _idle(
    provider: providers.Provider,
    session: str,
    agent: str,
    turn_end: providers.Event | None = None,
    handed: list[int] | None = None,
    answered: bool = True,
) -> str | None:
    """The agent is idle, or `background` at a turn's end with work it started still running
    (Event.background): either takes input, so hand over its queue. Every switch to them
    goes through here, in this order:

    1. At a turn's end (`turn_end`) that went on from the previous turn-end hook's output
       (Event.continued), handle has confirmed the messages in that output already; at
       one that did not, it has left them to be typed in (state.output_not_taken).
    2. Mark idle and take the queue in one transaction (runtime.hand_over with `become`):
       the session loop never sees the agent idle with the queue this hook takes. What 1
       confirmed does not keep the next batch back, so a chain of turns that go on from
       the hook's output gets each new batch at once. lado.runtime.send_message queues
       first and takes second, so a message sent at any time is handed over by exactly one
       of us. At a turn's end a provider that can carries the queue on in the hook's output
       (returned) unless its CLI ignores that output; otherwise the messages are typed in.
    3. Sweep what was handed over and never confirmed (runtime.sweep).

    If the hook fails after 2, or the CLI does not take its output, the messages stay sent
    and sweep deals with them (runtime._plan)."""
    background = turn_end is not None and turn_end.background
    by_output = (
        answered
        and turn_end is not None
        and not turn_end.output_ignored
        and provider.capabilities.deliver_on_turn_end
    )
    text = runtime.hand_over(
        session,
        agent,
        state.HOOK_OUTPUT if by_output else state.TYPED,
        become=state.BACKGROUND if background else state.IDLE,
        handed=handed if by_output else None,
    )
    runtime.sweep(session, agent)
    return provider.continue_output(text) if by_output and text else None
