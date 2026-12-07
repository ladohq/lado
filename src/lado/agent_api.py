"""The server half of an agent's hook and of its `lado mcp`: what LADO does for them with
its state.

The client half (lado.agent_client, lado.hooks.main) calls `hook_event` with what the CLI
sent and, for a read-only agent, its repository's fingerprint, and `hook_done` once it
printed the answer or failed. The front of `lado mcp` (lado.mcp_stdio) calls `mcp_refusal`
at its start, `mcp_tool_set` for its answer cache, in `server` mode `mcp_answer` for the
SDK's answers to the protocol's housekeeping, and `mcp_ready`. They run in the
client's own process, or in `lado server` behind the Agent API's entry
(lado.server.agent_socket).

Each call checks the agent token before any read of state (lado.agent_token). `hook_event`
drops a hook of an earlier launch, parses the event, runs its waits (lado.hooks.prepare)
and then lado.hooks.handle in one transaction (lado.state.transaction). A hook must never
break the agent: errors are logged and journaled, never raised.

lado.hooks and lado.providers are imported by the hook's calls only: `lado mcp` loads this
module before it answers its client, and they would cost its start 25 ms.
"""

import contextlib
import functools
import json
import sqlite3
import threading
import traceback
from dataclasses import dataclass, field

from lado import agent_client, agent_token, state, telemetry
from lado.agent_client import Answer, HookCall, McpCall

SUPERVISOR = "supervisor"  # the lead's agent name (lado.runtime.SUPERVISOR)


def tool_set(me: state.Agent | None) -> str:
    """Which tools the agent's server has (lado.mcp_server.build): none of the agent's own
    without its row, a worker's, or the supervisor's, each read-only or not."""
    if me is None:
        return "none"
    if me.name == SUPERVISOR:
        return "read-only-supervisor" if me.read_only else "supervisor"
    return "read-only" if me.read_only else "worker"


class NotProcessed(Exception):
    """In the server, a hook event that failed outside its own handling (its transaction's
    begin or commit, a read before it, a wait of `hooks.prepare`): nothing of it is kept,
    not even its id, so its client may send it again (`503 event not processed`)."""


def _refusal(where: str, token: str | None, call: HookCall | McpCall, mark=None) -> str | None:
    env = {agent_client.TOKEN_VARIABLE: token} if token else {}
    return agent_token.refusal(where, env, call.session, call.agent, call.instance, mark)


def _refused(token: str | None, call: HookCall) -> bool:
    """Whether a hook's token is refused; one whose launch's key is gone marks the launch
    (mark_refused). A refused `lado mcp` marks nothing: its refusal names the way out."""

    def mark() -> bool | None:
        from lado import runtime  # only for a key gone: a hook's import costs time

        return mark_refused(call.session, call.agent, call.instance, runtime.KEY_GONE)

    return _refusal("hook", token, call, mark) is not None


def _marked(call: HookCall) -> bool:
    """Whether `call`'s launch is marked refused (mark_refused): its hooks change nothing
    until its next launch, even once its key can be read again, so that what failed and was
    told failed never comes back. Logged; one look at the agent's events."""
    from lado import hooks

    try:
        if state.refused_reason(call.session, call.agent) is None:
            return False
    except state.SchemaError:
        return False  # LADO upgraded under the session: what follows says so
    hooks._log(f"{call.native} {call.session}/{call.agent}: launch marked refused; ignored")
    return True


def mark_refused(
    session: str, agent: str, instance: str, reason: str, in_server: bool = False
) -> bool | None:
    """Mark `session`'s `agent`'s launch `instance` refused for `reason`, once (lado.state.
    mark_refused): its messages fail, and after the commit their senders are told, through
    the session's tmux socket in the server (`_socket`). True when marked now, False when it
    was marked before, None when it is not marked: no lado.db, a row of another launch or an
    error, which is logged and journaled (`agent-api:mark`) and never raised: a hook must
    never break the agent."""
    from lado import hooks, runtime

    try:
        if not (state.home_path() / "lado.db").exists():
            return None
        notice = runtime.refused_notice(agent, reason)
        marked = state.mark_refused(session, agent, instance, notice)
        if marked is None:
            return None
        if not marked.added:
            return False
        hooks._log(f"{session}/{agent}: launch {instance} marked refused: {reason}")
        with _socket(session, in_server):
            for message in marked.failed:
                runtime._report_failure(session, message, runtime.REFUSES.format(agent=agent))
        return True
    except Exception as exc:
        with contextlib.suppress(Exception):
            hooks._log(f"{session}/{agent}: marking the launch refused\n{traceback.format_exc()}")
            telemetry.record("agent-api:mark", exc, None, session, agent)
        return None


def answer_body(answer: Answer | None) -> dict:
    """The body of `POST /hook/event`'s answer, as the server sends it and keeps it."""
    if answer is None:
        return {"answer": None}
    said = {"output": answer.output, "provider": answer.provider, "where": answer.where}
    return {"answer": {**said, "messages": list(answer.messages)}}


def hook_event(
    token: str | None, call: HookCall, in_server: bool = False, queued: bool = False
) -> Answer | None:
    """The answer the client prints for `call`, or None. An error is logged and the hook
    goes on; messages it handed over for its output before the error are sent, not
    delivered, and wait to be typed in by the sweep's rule (runtime._plan). A hook whose
    agent token is not of this launch reads and changes nothing (lado.agent_token).
    `in_server` (`lado server`, whose environment is no agent's): the launch's data comes
    from what LADO recorded (`_launch`), and the event's id and its answer (`answer_body`)
    are the last write of its transaction, so that they commit with its effects or not at
    all; a failure outside the event's handling raises NotProcessed there, journaled.
    `queued`: an event the server read from the launch's queue (lado.agent_queue), whose
    output nobody prints: it waits for nothing (hooks.prepare) and its turn's end has the
    queue typed in."""
    from lado import hooks, providers, tmux

    event, session, agent = call.native, call.session, call.agent
    provider_name, where = None, event  # for the journal: the neutral event once known
    try:
        if not (state.home_path() / "lado.db").exists():
            # LADO_HOME deleted, e.g. right after `lado stop`, before this dying agent's
            # session-end hook: no agent to tell, and a connection or a log line would
            # make it again.
            return None
        if _refused(token, call):
            return None
        current = state.get_agent(session, agent)
        if current is None or current.instance != call.instance:
            return None  # an earlier launch of this agent, e.g. exiting after `lado stop`
        if _marked(call):
            return None
        provider_name = current.provider
        # In the server, every tmux command of the event, its typing after the commit
        # included, goes to the session's socket (tmux.using).
        with _socket(session, in_server):
            provider = providers.get(current.provider)
            neutral = provider.parse_event(
                event, call.payload, _launch(provider, current, in_server)
            )
            if neutral is None:
                return None
            where = neutral.kind
            by = hooks.deadline(provider, event, call.began)
            try:
                snapshot = hooks.prepare(
                    provider, neutral, current, by, call.snapshot, call.wait_until, queued
                )
            except Exception as exc:  # another schema and no socket keep their rules below
                if in_server and not isinstance(exc, (state.SchemaError, tmux.NoSocket)):
                    raise _not_processed(call, provider_name, exc) from exc
                raise
            # One transaction for the event's writes (G4): a death before its commit keeps none
            # of them, and tmux and the agent's files follow the commit (state.after_commit).
            # An error is caught inside it: what the event did before it commits, as with one
            # transaction per write.
            handed: list[int] = []  # the ids of the messages its output hands over
            with state.transaction():
                try:
                    output = hooks.handle(
                        provider,
                        neutral,
                        session,
                        agent,
                        by,
                        snapshot,
                        call.started,
                        handed,
                        answered=not queued,
                    )
                except tmux.NoSocket as exc:
                    hooks._log(f"{event} {session}/{agent}: {exc}")
                    output = None
                except Exception as exc:
                    _failed(call, provider_name, where, exc)
                    output = None
                answer = Answer(output, provider_name, where, tuple(handed)) if output else None
                if in_server:
                    state.store_request(
                        session,
                        agent,
                        call.instance,
                        call.event_id,
                        state.HOOK_REQUEST,
                        json.dumps(answer_body(answer)),
                    )
            return answer
    except (state.SchemaError, tmux.NoSocket) as exc:
        # E.g. LADO upgraded in place under the running session: the database stays as it is.
        # Or a session started before its socket was recorded: the session loop types what
        # this hook handed over (runtime._plan).
        hooks._log(f"{event} {session}/{agent}: {exc}")
    except NotProcessed:
        raise
    except sqlite3.Error as exc:
        if in_server:  # outside handle, which catches its own: nothing of the event is kept
            raise _not_processed(call, provider_name, exc) from exc
        _failed(call, provider_name, where, exc)
    except Exception as exc:
        _failed(call, provider_name, where, exc)
    return None


def _not_processed(call: HookCall, provider: str | None, exc: Exception) -> NotProcessed:
    """The NotProcessed of `call`'s event, after its line in hooks.log and the journal."""
    from lado import hooks

    trace = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    hooks._log(f"{call.native} {call.session}/{call.agent}: event not processed\n{trace}")
    telemetry.record("server:agent-api", exc, provider, call.session, call.agent)
    return NotProcessed(str(exc))


def _socket(session: str, in_server: bool):
    """The tmux socket and timings of an event's commands: the agent's environment's in its
    process; in the server the ones `session` recorded at its start
    (runtime.session_environment), and tmux.NoSocket for a session started before LADO
    recorded a socket."""
    from lado import runtime

    if not in_server:
        return contextlib.nullcontext()
    return runtime.session_environment(session)


def _launch(provider, agent: state.Agent, in_server: bool):
    """What the event's server half knows of `agent`'s launch (providers.base.HookLaunch). In
    the agent's process: its environment, as the launch gave it. In the server: the model
    server from the launch's files (Provider.launched_on) and the kept key of every model
    server, read once and only for an error; a key changed in Settings since the launch is
    not among them (docs/design/agent-api.md)."""
    from lado.providers import base

    if not in_server:
        return base.HookLaunch.environment()
    from lado import model_settings  # its import costs the hook in the agent's process 11 ms

    return base.HookLaunch(
        provider.launched_on(agent), functools.cache(lambda: model_settings.kept_keys())
    )


def hook_done(
    token: str | None, call: HookCall, answer: Answer | None, failure: BaseException | None
) -> None:
    """The client printed `answer` (`failure` None): mark the messages it handed over
    (Answer.messages) printed when the CLI takes it so. Or the client failed: logged,
    journaled, and those messages wait to be typed in. An answer without ids (kept by the
    server before they were) stands for what was handed over since the hook's start. Never
    raises: an error of its own is logged."""
    from lado import hooks, providers

    try:
        if not (state.home_path() / "lado.db").exists():
            return
        # The caller's token again, as for any call of the server half. Without a token
        # there is nothing to check: hook_event wrote its "no agent token" line, and a
        # second check would write it twice.
        if token and _refused(token, call):
            return
        if _marked(call):
            return
        ids = (answer.messages or None) if answer else None
        if failure is not None:
            where = answer.where if answer else call.native
            _failed(call, answer.provider if answer else None, where, failure, ids)
        elif answer and providers.get(answer.provider).capabilities.output_taken_when_printed:
            _mark_printed(call.native, call.session, call.agent, call.started, ids)
    except Exception:
        with contextlib.suppress(Exception):  # a hook must never break the agent
            hooks._log(f"{call.native} {call.session}/{call.agent}\n{traceback.format_exc()}")


def _failed(
    call: HookCall,
    provider: str | None,
    where: str,
    exc: BaseException,
    ids: tuple[int, ...] | None = None,
) -> None:
    from lado import hooks

    session, agent = call.session, call.agent
    trace = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    hooks._log(f"{call.native} {session}/{agent}\n{trace}")
    telemetry.record(f"hook:{where}", exc, provider, session, agent)
    # What it took for its output was never printed.
    with contextlib.suppress(Exception):  # logged above; the sweep's rule still holds
        state.output_not_taken(session, agent, since=call.started, ids=ids)


def _mark_printed(
    event: str, session: str, agent: str, started: float, ids: tuple[int, ...] | None
) -> None:
    """Mark what this hook handed over for its output printed (`ids`, else since its
    `started`), after the print: a hook killed in between leaves it unmarked, and it may
    come twice, never not at all. An error is logged and leaves it unmarked; it is never
    output_not_taken, as the CLI has it."""
    from lado import hooks

    try:
        state.output_printed(session, agent, since=started, ids=ids)
    except state.SchemaError as exc:  # LADO upgraded under the running session, as hook_event
        hooks._log(f"{event} {session}/{agent}: {exc}")
    except Exception:
        hooks._log(
            f"{event} {session}/{agent}: marking the output printed\n{traceback.format_exc()}"
        )


def mcp_refusal(token: str | None, call: McpCall) -> str | None:
    """Why `lado mcp` must not serve `call` by `token`, or None to go on; a refusal is
    logged and journaled (lado.agent_token.refusal)."""
    return _refusal("mcp", token, call)


def _later_refusal(token: str | None, call: McpCall) -> str | None:
    """`mcp_refusal` for a call after the start's. Without a token there is nothing to
    check: the start's wrote the "no agent token" line, and another would write it again."""
    return mcp_refusal(token, call) if token else None


def mcp_tool_set(token: str | None, call: McpCall) -> str:
    """The tool set of `call`'s agent row (`tool_set`); `none` without a row or for a
    database of another schema, as lado.mcp_server.build has it. A refused token reads no
    row: agent_client.Refused."""
    if (why := _later_refusal(token, call)) is not None:
        raise agent_client.Refused(why)
    try:
        me = state.get_agent(call.session, call.agent)
    except state.SchemaError:
        me = None
    return tool_set(me)


@dataclass
class _Built:
    """The SDK server of an agent's launch and tool set (`launch`), built once under `lock`,
    which also keeps its answers one at a time."""

    launch: tuple[str, str]
    lock: threading.Lock = field(default_factory=threading.Lock)
    server: object = None


# The SDK servers `mcp_answer` built, by session and agent: one launch's each, replaced by the
# next launch's, and dropped once the agent is gone. `_built_lock` guards the mapping alone,
# never a build or an answer: a session's that hangs holds up no other's.
_built: dict[tuple[str, str], _Built] = {}
_built_lock = threading.Lock()


def mcp_answer(
    token: str | None, call: McpCall, request: dict, initialize: dict | None
) -> list[dict]:
    """The messages LADO's MCP SDK sends for the client's housekeeping `request` (one of
    agent_client.HOUSEKEEPING), with the client's `initialize` params for a handshake client
    (lado.mcp_server.answer), on the SDK server of `call`'s agent's tool set, kept for its
    launch. A refused token reads no row: agent_client.Refused."""
    from lado import mcp_server  # the SDK: the server's, never `lado mcp`'s at its start

    tools = mcp_tool_set(token, call)
    key, launch = (call.session, call.agent), (call.instance, tools)
    with _built_lock:
        built = _built.get(key)
        fresh = built is None or built.launch != launch
        if fresh:
            built = _built[key] = _Built(launch)
    if fresh:
        _drop_gone(key)
    with built.lock:
        if built.server is None:
            built.server = mcp_server.build(call.session, call.agent)
        return mcp_server.answer(built.server, request, initialize)


def _drop_gone(but: tuple[str, str]) -> None:
    """Drop the SDK servers of agents whose row is gone or of another launch now."""
    with _built_lock:
        kept = [(key, built) for key, built in _built.items() if key != but]
    for key, built in kept:
        try:
            me = state.get_agent(*key)
        except state.SchemaError:
            continue
        if me is None or me.instance != built.launch[0]:
            with _built_lock:
                if _built.get(key) is built:
                    del _built[key]


def mcp_ready(token: str | None, call: McpCall) -> None:
    """Record that `call`'s launch listed LADO's tools; nothing without a launch, for a
    refused token or a database of another schema (each tool call then says why,
    lado.mcp_server)."""
    if not call.instance or _later_refusal(token, call) is not None:
        return
    with contextlib.suppress(state.SchemaError):
        state.add_event(call.session, call.agent, state.MCP_READY, call.instance)
