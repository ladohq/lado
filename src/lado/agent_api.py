"""The server half of an agent's hook: what LADO does for `lado hook` with its state.

The client half (lado.agent_client, lado.hooks.main) calls `hook_event` with what the CLI
sent and, for a read-only agent, its repository's fingerprint, and `hook_done` once it
printed the answer or failed. Both run in the hook's own process for now.

`hook_event` checks the agent token before any read of state (lado.agent_token), drops a
hook of an earlier launch, parses the event and runs lado.hooks.handle. A hook must never
break the agent: errors are logged and journaled, never raised.
"""

import contextlib
import traceback

from lado import agent_client, agent_token, hooks, providers, state, telemetry
from lado.agent_client import Answer, HookCall


def _refused(token: str | None, call: HookCall) -> bool:
    env = {agent_client.TOKEN_VARIABLE: token} if token else {}
    return agent_token.refusal("hook", env, call.session, call.agent, call.instance) is not None


def hook_event(token: str | None, call: HookCall) -> Answer | None:
    """The answer the client prints for `call`, or None. An error is logged and the hook
    goes on; messages it handed over for its output before the error are sent, not
    delivered, and wait to be typed in by the sweep's rule (runtime._plan). A hook whose
    agent token is not of this launch reads and changes nothing (lado.agent_token)."""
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
        provider_name = current.provider
        provider = providers.get(current.provider)
        neutral = provider.parse_event(event, call.payload)
        where = neutral.kind if neutral else event
        by = hooks.deadline(provider, event, call.began)
        output = (
            hooks.handle(provider, neutral, session, agent, by, call.snapshot) if neutral else None
        )
        return Answer(output, provider_name, where) if output else None
    except state.SchemaError as exc:
        # E.g. LADO upgraded in place under the running session: the database stays as it is.
        hooks._log(f"{event} {session}/{agent}: {exc}")
    except Exception as exc:
        _failed(call, provider_name, where, exc)
    return None


def hook_done(
    token: str | None, call: HookCall, answer: Answer | None, failure: BaseException | None
) -> None:
    """The client printed `answer` (`failure` None): mark what it handed over printed when
    the CLI takes it so. Or the client failed: logged, journaled, and what the answer
    handed over waits to be typed in. Never raises: an error of its own is logged."""
    try:
        if not (state.home_path() / "lado.db").exists():
            return
        # The caller's token again, as for any call of the server half. Without a token
        # there is nothing to check: hook_event wrote its "no agent token" line, and a
        # second check would write it twice.
        if token and _refused(token, call):
            return
        if failure is not None:
            where = answer.where if answer else call.native
            _failed(call, answer.provider if answer else None, where, failure)
        elif answer and providers.get(answer.provider).capabilities.output_taken_when_printed:
            _mark_printed(call.native, call.session, call.agent, call.started)
    except Exception:
        with contextlib.suppress(Exception):  # a hook must never break the agent
            hooks._log(f"{call.native} {call.session}/{call.agent}\n{traceback.format_exc()}")


def _failed(call: HookCall, provider: str | None, where: str, exc: BaseException) -> None:
    session, agent = call.session, call.agent
    trace = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    hooks._log(f"{call.native} {session}/{agent}\n{trace}")
    telemetry.record(f"hook:{where}", exc, provider, session, agent)
    # What it took for its output was never printed.
    with contextlib.suppress(Exception):  # logged above; the sweep's rule still holds
        state.output_not_taken(session, agent, since=call.started)


def _mark_printed(event: str, session: str, agent: str, started: float) -> None:
    """Mark what this hook handed over for its output printed, after the print: a hook
    killed in between leaves it unmarked, and it may come twice, never not at all. An error
    is logged and leaves it unmarked; it is never output_not_taken, as the CLI has it."""
    try:
        state.output_printed(session, agent, since=started)
    except Exception:
        hooks._log(
            f"{event} {session}/{agent}: marking the output printed\n{traceback.format_exc()}"
        )
