"""MCP server that gives agents LADO tools. Each agent's CLI starts one over stdio, whose
process is lado.mcp_stdio's: it loads this module, and with it the MCP SDK, meanwhile.

The calling agent is identified by LADO_SESSION and LADO_AGENT, which lado.runtime writes
into that agent's MCP config.
"""

import datetime
import io
import json
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from typing import BinaryIO

import anyio
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from mcp.server.mcpserver.utilities.types import Image
from mcp.server.stdio import stdio_server
from mcp.shared.message import SessionMessage
from mcp.types import CallToolResult
from mcp_types import jsonrpc_message_adapter
from pydantic import ValidationError

from lado import (
    agent_api,
    artifacts,
    mcp_stdio,
    model_settings,
    runs,
    runtime,
    state,
    telemetry,
    tmux,
)


@contextmanager
def _reasons() -> Iterator[None]:
    """Pass LADO's errors on to the agent. The MCP server shows the agent only "Error
    executing tool" for other exceptions, so it would not learn why or what to do."""
    try:
        yield
    except (*runtime.REFUSALS, tmux.TmuxError) as exc:
        # Any tmux failure too: "Error executing tool" would leave the agent nothing to act on.
        raise ToolError(runtime.refusal_reason(exc)) from exc


# The supervisor's tools that start, end or move agents and runs: a read-only supervisor
# (kits.AgentDef.read_only) is not given them.
COMMAND_TOOLS = ("spawn_worker", "finish_worker", "flow_start", "flow_cancel", "start_session")


def carried(early: list[state.Message], late: list[state.Message]) -> str:
    """The lines a tool's result carries: of what read_messages took before it ran
    (`early`) those it does not return with their bodies, then what was taken after
    (`late`); '' for none."""
    return runtime.mid_turn_text([m for m in early if not m.to_read] + late)


def with_lines(text: str, lines: str) -> str:
    """A tool's error text with the lines it carries."""
    return f"{text}\n\n{lines}"


def carries(message: dict) -> bool:
    """Whether a tool call's JSON-RPC answer can carry lines: a CallToolResult, whose error
    has its text first. Another answer (a JSON-RPC error, an input request) carries none,
    and the queue waits."""
    result = message.get("result")
    if not isinstance(result, dict) or not isinstance(result.get("content"), list):
        return False
    content = result["content"]
    return not result.get("isError") or bool(content and content[0].get("type") == "text")


def carry(message: dict, lines: str) -> dict:
    """A tool call's JSON-RPC answer (`carries`) with the lines of the caller's queue (''
    for none) after the tool's own content, or in its error: the one way a message reaches
    an agent in the middle of its turn, with any provider. The lines are a text block for a
    CLI that shows the model the result's content (OpenCode, Kilo), and `lado_messages` in
    its structured content for one that shows only that when there is one (Claude Code,
    Codex)."""
    if not lines or not carries(message):
        return message
    result = message["result"]
    content = result["content"]
    if result.get("isError"):
        first = {**content[0], "text": with_lines(content[0].get("text", ""), lines)}
        return {**message, "result": {**result, "content": [first, *content[1:]]}}
    carrying = {**result, "content": [*content, {"type": "text", "text": lines}]}
    if result.get("structuredContent") is not None:
        carrying["structuredContent"] = {**result["structuredContent"], "lado_messages": lines}
    return {**message, "result": carrying}


class _Server(MCPServer):
    """Records once that the agent's CLI listed the tools: the agent's session-start hook
    waits for it, so that its first turn has them (lado.hooks). With `carry` False (in
    `lado server`, lado.agent_api.mcp_call) it takes no queue: the caller takes it with the
    call's answer."""

    def __init__(self, session: str, agent: str, instance: str, carry: bool = True):
        super().__init__("lado", instructions=mcp_stdio.instructions(session, agent))
        self._lado_agent = (session, agent)
        self._lado_instance = instance  # "" when started without one: nothing to record
        self._lado_read_only: str | None = None  # the role of a read-only agent
        self._lado_carry = carry

    async def list_tools(self):
        tools = await super().list_tools()
        if self._lado_instance:
            session, agent = self._lado_agent
            # On another schema nothing is recorded; each tool call then says why.
            with suppress(state.SchemaError):
                state.add_event(session, agent, state.MCP_READY, self._lado_instance)
            self._lado_instance = ""
        return tools

    async def call_tool(self, name, arguments, context=None):
        """Carry the caller's queue (runtime.take_mid_turn) in every tool's result (`carry`).
        Taken after the tool ran, but by read_messages before, so that it returns a waiting
        message's body at once; its result then has the lines of those without one only."""
        early = self._lado_take() if name == "read_messages" else []
        try:
            result = await self._lado_call(name, arguments, context)
        except Exception as error:  # a ToolError, or an MCPError the library passes on
            text = runtime.mid_turn_text(early + self._lado_take())
            if not text:
                raise
            raise ToolError(with_lines(str(error), text)) from error
        if not isinstance(result, CallToolResult):
            # No content to carry lines (an input request): the queue waits for the next
            # call. read_messages, which took it before, always gives a CallToolResult.
            return result
        text = carried(early, self._lado_take())
        if not text:
            return result
        answer = {"result": result.model_dump(by_alias=True, exclude_none=True)}
        return CallToolResult.model_validate(carry(answer, text)["result"])

    def _lado_take(self) -> list[state.Message]:
        if not self._lado_carry:
            return []
        # On another schema nothing is taken; the tool's own error says why.
        with suppress(state.SchemaError):
            return runtime.take_mid_turn(*self._lado_agent)
        return []

    async def _lado_call(self, name, arguments, context):
        """Refuse arguments the tool does not have. The MCP library drops them without a
        word, so an agent with a stale tool schema, or a typo, would never learn that its
        argument was not used."""
        tool = self._tool_manager.get_tool(name)
        if tool is None and self._lado_read_only and name in COMMAND_TOOLS:
            # Not registered for it (build): the library would only say it is unknown.
            raise ToolError(f"role {self._lado_read_only} is read-only: {name} is not available")
        if tool:
            accepted = list(tool.parameters.get("properties", {}))
            unknown = ", ".join(f'"{a}"' for a in sorted(set(arguments) - set(accepted)))
            if unknown:
                raise ToolError(
                    f"{name} has no argument {unknown}; it accepts: {', '.join(accepted) or 'none'}"
                )
        try:
            return await super().call_tool(name, arguments, context)
        except ToolError as error:
            # Every tool opens lado.db: another schema (e.g. LADO upgraded in place under
            # the running session) is told to the agent as it is, whichever tool it was.
            if isinstance(error.__cause__, state.SchemaError):
                raise ToolError(str(error.__cause__)) from error.__cause__
            # The SDK's wrapper of an exception none of LADO's refusals (_reasons): an
            # unexpected error, journaled; the agent gets the SDK's error as before.
            if isinstance(error, UnexpectedToolError) and error.__cause__ is not None:
                session, agent = self._lado_agent
                telemetry.record(f"mcp:{name}", error.__cause__, session=session, agent=agent)
            raise


def build(session: str, agent: str, instance: str = "", carry: bool = True) -> MCPServer:
    server = _Server(session, agent, instance, carry)

    @server.tool()
    def list_agents() -> list[dict]:
        """List the agents in this session: role, provider, status (with since when and for
        how many seconds; why it waits when LADO could not deliver it messages, or why it
        stopped), branch and worktree, and the model and effort it runs on (null while
        unknown), each with its source (`cli`: the CLI's own choice; `cli-config`: the
        user's config of the CLI) and the source's detail."""
        since = state.status_since(session)
        now = datetime.datetime.now(datetime.timezone.utc)
        reasons = runtime.status_reasons(session)
        agents = []
        for a in state.list_agents(session):
            when = since.get(a.name)
            took = max(0, int((now - when).total_seconds())) if when else None
            agents.append(
                {
                    "name": a.name,
                    "role": a.role,
                    "provider": a.provider,
                    "status": a.status,
                    "status_since": when.isoformat() if when else None,
                    "status_for_seconds": took,
                    "status_reason": reasons.get(a.name),
                    "branch": a.branch,
                    "worktree": a.cwd,
                    "run": a.run,
                    "task": (a.task or "")[:200],
                    "model": model_settings.model_name(a),
                    "model_source": a.model_source,
                    "model_detail": a.model_detail,
                    "effort": a.effort,
                    "effort_source": a.effort_source,
                    "effort_detail": a.effort_detail,
                }
            )
        return agents

    @server.tool()
    def flow_advance(
        run: str,
        outcome: str,
        note_summary: str | None = None,
        note_body: str | None = None,
        artifacts: list[str] | None = None,
    ) -> dict:
        """Report the outcome of the flow step you were given; the run moves on to the next
        state and LADO tells whoever acts there.

        Only the agent acting in the run's current step can advance it. `outcome` is one of
        the step's outcomes. `note_summary` (one line) and `note_body` go to the next step,
        with the `artifacts` attached (names as in write_artifact; each as it is now).
        `notices` are what LADO tells you about the move you made (e.g. that the next step
        needs a worker), instead of a message.
        """
        with _reasons():
            notices = []
            advanced = runs.advance(
                session, agent, run, outcome, note_summary, note_body, notices, artifacts
            )
            return {**runs.describe(advanced), "notices": notices}

    @server.tool()
    def flow_status(run: str | None = None) -> list[dict]:
        """Flow runs: state, status, who acts, allowed outcomes, visits per state. A worker
        sees its own run; the supervisor every open run. With `run`, that one run with its
        task, worktree and branch."""
        with _reasons():
            return runs.status(session, agent, run)

    @server.tool()
    def send_message(
        to: str, summary: str, body: str | None = None, artifacts: list[str] | None = None
    ) -> str:
        """Send a message to another agent in this session, e.g. to="supervisor", or to the
        human with to="human" (they read it in LADO's UI).

        `summary` is one line (at most 200 characters) and is all the recipient sees at
        first; put the details in `body`, which it reads with read_messages, and attach
        `artifacts` (names as in write_artifact; each as it is now). It is delivered right
        away if the agent is idle or background (its turn ended while work it started still
        runs), otherwise with the result of its next `lado` tool call or as soon as it is
        idle (when its current turn ends, or once it has started). It is refused while a
        message from that agent waits for you unreceived: read it, then send again.
        """
        with _reasons():
            return runtime.send_message(session, agent, to, summary, body, artifacts)

    @server.tool()
    def ask_human(
        question: str,
        details: str | None = None,
        choices: list[str] | None = None,
        free_answer: bool = True,
        artifacts: list[str] | None = None,
    ) -> str:
        """Ask the human a question in LADO's UI, e.g. a decision with your recommendation.

        `question` is one line; `details` the rest; `artifacts` (names as in write_artifact)
        are shown with it. `choices` (at most 6, each one short line) are buttons; with
        `free_answer` the human may also answer in their own words. Several questions are one
        call each, not one card with a list in `details`: the human sees your open questions
        together in one card and answers them in one go, and the answers come together.
        It does not wait: the answer, or that the human dismissed the question, comes as a
        message from human: "Answer to #<id>: <the choice, or the first line of the own
        answer>", its body the comment on a choice or the whole own answer when it is longer
        than that line; or "Dismissed #<id>", its body the human's comment when they wrote
        one. Files the human attached come as the message's artifacts.
        """
        with _reasons():
            return runtime.ask_human(
                session, agent, question, details, choices, free_answer, artifacts
            )

    @server.tool()
    async def read_messages() -> list[dict]:
        """Read the bodies and artifacts of the messages you got that you have not read yet,
        oldest first.

        A message with a body or artifacts arrives as one line ending in "call
        read_messages". Each is returned once; with nothing unread the list is empty.
        `artifacts` names each attached artifact (read it with read_artifact) and whether
        it `changed` since it was attached.
        """
        # Async, so on the thread that runs the SDK's loop rather than a worker's: in
        # `lado server` inside the call's transaction there (lado.agent_api.mcp_call).
        with _reasons():
            me = state.get_agent(session, agent)
            run = me.run if me else None
            return [
                {
                    "id": m.id,
                    "from": m.sender,
                    "summary": m.title,
                    "body": m.body,
                    "artifacts": artifacts.read_attachments(state.message_attachments(m.id), run)
                    if m.attachments
                    else [],
                    "time": f"{m.created_at} UTC",
                }
                for m in state.read_messages(session, agent)
            ]

    @server.tool()
    def write_artifact(
        name: str,
        content: str | None = None,
        file: str | None = None,
        media_type: str | None = None,
        summary: str | None = None,
        title: str | None = None,
    ) -> dict:
        """Write an artifact: a named document of this session that LADO keeps and shows the
        human (a design, plan, review, report, an image, an HTML mockup, any file). Each
        write is a new version; everyone reads the latest.

        `name`: 1-64 characters of a-z, 0-9, "-", "_" and ".", e.g. "design" or
        "mockup.html". A bare name is in your run's scope if you work for a flow run, else
        in the session's; "<run>/<name>" names a run's artifact. Give exactly one of
        `content` (text) or `file` (a path relative to your working folder, or absolute; its
        bytes are copied, the path is not kept). A file is taken only from the folder LADO
        started you in or your temporary folder ($TMPDIR), never from LADO's own folder: for
        a file from elsewhere, such as a skill's template, copy it into your temporary folder
        first. `media_type` defaults to the file's or the name's extension, else
        text/markdown for content. `summary` (one line) says what changed; `title` (one
        line) names the artifact. Returns its full name, "created" or "unchanged" (the same
        content as before), size and media type.
        """
        with _reasons():
            written = artifacts.write(
                session, agent, name, content, file, media_type, summary, title
            )
        return {
            "name": written.full_name,
            "status": written.status,
            "size": written.size,
            "media_type": written.media_type,
        }

    @server.tool()
    def read_artifact(
        name: str, from_line: int | None = None, to_line: int | None = None
    ) -> dict | list[dict | Image]:
        """Read the latest content of an artifact, by its name (as in write_artifact) or
        full name: "<run>/<name>" for a run's, "/<name>" for the session's. A text artifact:
        at most 100000 characters at a time; when `cut` is true, read on with `from_line`
        (and `to_line`); `lines` is the total. A PNG, JPEG, GIF or WebP image comes back as
        an image, with its size in bytes and pixels; another binary (a PDF), or an image
        too large to show, gives its media type and size and why."""
        with _reasons():
            read = artifacts.read(session, agent, name, from_line, to_line)
        if isinstance(read, artifacts.Shown):
            image_format = read.facts["media_type"].removeprefix("image/")
            return [read.facts, Image(data=read.data, format=image_format)]
        return read

    @server.tool()
    def list_artifacts(run: str | None = None) -> list[dict]:
        """The artifacts of your scope (your run's, else the session's), or of `run`'s: full
        name, title, media type, size, author, time and the latest summary."""
        with _reasons():
            return artifacts.listed(session, agent, run)

    try:
        me = state.get_agent(session, agent)
    except state.SchemaError:
        me = None  # the shared tools only; each call says why it cannot work
    tools = agent_api.tool_set(me)
    if me and me.read_only:
        server._lado_read_only = me.role
    # The lead's own view on each question to the human; a read-only lead's too: it changes
    # nothing but the card.
    if tools in ("supervisor", "read-only-supervisor"):

        @server.tool()
        def recommend(
            text: str,
            gate: int | None = None,
            question: int | None = None,
            choice: str | None = None,
            disagrees: bool = False,
        ) -> str:
            """Give your recommendation on an open gate or another agent's open question to
            the human, when LADO asks for it ("recommend on gate #N" / "question #N"): one
            of `gate` or `question`. The human sees it on that card.

            `text` (Markdown) is your own short view: what you would choose and why, the
            risks, what to check; no retelling. `choice` is the option you recommend, if
            any; set `disagrees` when you disagree with the agent whose report led to the
            gate, or who asks. A later call replaces it until the human answers.
            """
            with _reasons():
                return runtime.recommend(session, agent, text, gate, question, choice, disagrees)

        @server.tool()
        def list_models(provider: str | None = None) -> dict:
            """The models of each installed agent CLI, the session's first, or of `provider`
            alone, for spawn_worker's `model`: `starts_on` is what a worker of it starts on with
            no `model`, `builtin` its own models, `external` the human's on model servers, each
            with why it cannot start (`blocked`), `note` why a CLI has no full list. It asks no
            server: spawn_worker checks the one that matters.

            Leave `model` out unless the human or the task names one. When a model is refused,
            tell the human the reason and ask: never pick another by yourself. It holds for that
            one spawn.
            """
            with _reasons():
                return runtime.list_models(session, provider)

    # COMMAND_TOOLS, the supervisor's.
    if tools == "supervisor":

        @server.tool()
        def spawn_worker(
            task: str | None = None,
            name: str | None = None,
            provider: str | None = None,
            role: str | None = None,
            without: list[str] | None = None,
            run: str | None = None,
            model: str | None = None,
        ) -> dict:
            """Start a new worker agent on `task` in its own git worktree and branch.

            `role` is one of the session's worker roles, required unless the session has
            one. Without `name`, the worker is named after its role: "developer", else
            "developer-2", …. `without` switches off skills or MCP servers for this worker,
            e.g. ["skill:x", "mcp:y"], or only those of one kit: ["skill:x@kit"].
            `provider` is the agent CLI to run it with: "claude", "codex", "kilo" or "opencode"
            (default: the session's). The worker reports back with send_message when it is done
            or blocked, or with flow_advance when it finished a step of a run.

            With `run`, the worker works for that flow run, in the run's worktree and branch.
            If the run's current step waits for a worker, the step is its task: leave out
            `task` (and `role`, which then defaults to the step's role).

            `model` is a name from list_models, which picks the worker's CLI when `provider` is
            left out; "" is the CLI's own settings. Leave it out unless the human or the task
            names one: the worker then starts on the session's model. It holds for that one
            spawn, so give it again for a next worker or after a resume. Whatever the worker
            starts on is checked first: when a model is refused, no worker exists; tell the human
            the reason and ask: never pick another by yourself.
            """
            warnings: list[str] = []
            with _reasons():
                if not run and (not task or not task.strip()):
                    raise runtime.LadoError("task is missing; give the worker a task")
                # In `lado server`: the session's layers, once for the call.
                with runtime.acting_layers(session):
                    if run:
                        worker = runs.spawn_worker(
                            session, run, role, task, name, provider, without, warnings, model
                        )
                    else:
                        worker = runtime.spawn_worker(
                            session,
                            task,
                            name,
                            provider,
                            role,
                            without,
                            warnings=warnings,
                            model=model,
                        )
            return {
                "name": worker.name,
                "role": worker.role,
                "branch": worker.branch,
                "worktree": worker.cwd,
                "run": worker.run,
                "warnings": warnings,
            }

        @server.tool()
        def flow_start(
            flow: str, task: str, name: str | None = None, human_language: str | None = None
        ) -> dict:
            """Start a run of a flow from the kits on `task`. Flows are optional: use one
            when its description fits the task.

            The run is named <flow>/<name> (default: from the task's first words) and gets
            its own git worktree and branch from your current HEAD, shared by its workers.
            LADO then sends each step to the agent that acts in it, or asks you to
            spawn_worker(role=..., run=...) when the step needs a worker: `notices` says so
            when the first step does.

            `human_language` is the language the human writes in, e.g. "ru": every step is
            told to write its notes in it, since the human reads them at gates.
            """
            with _reasons():
                notices = []
                # In `lado server`: the session's layers, once for the call, every git on them.
                with runtime.git_environment(runtime.running_session(session)):
                    started = runs.start(session, flow, task, name, notices, human_language)
                return {**runs.describe(started), "notices": notices}

        @server.tool()
        def flow_cancel(run: str, reason: str) -> dict:
            """Cancel an open flow run: its workers are finished, its worktree and branch
            are kept for you to merge or remove."""
            with _reasons():
                finished = runs.cancel(session, run, reason)
                cancelled = state.get_run(session, run)
            return {
                "run": run,
                "finished_workers": [f.worker.name for f in finished],
                "kept": {"worktree": cancelled.worktree, "branch": cancelled.branch},
            }

        @server.tool()
        def finish_worker(name: str, discard: bool = False) -> dict:
            """End a worker once its branch is merged into your current branch: close its
            window, remove its worktree and branch. Its messages and events stay in the log.

            It refuses while the branch is not merged or the worktree has uncommitted changes.
            `discard=True` ends the worker anyway and throws that work away. Messages it has
            not received yet are dropped; the result counts them. A worktree or branch that
            is gone already does not stop it: the result names it under `already_gone`.

            A worker of a flow run only has its window closed while its run is open or other
            workers of the run remain: the worktree and branch belong to the run.
            """
            with _reasons():
                finished = runtime.finish_worker(session, name, discard)
            worker = finished.worker
            removed, gone = {"window": worker.name}, {}
            if finished.removed_worktree:
                paths = {runtime.WORKTREE: worker.cwd, runtime.BRANCH: worker.branch}
                for what, path in paths.items():
                    (gone if what in finished.gone else removed)[what] = path
            return {
                "name": worker.name,
                "finished": finished.how,
                "removed": removed,
                **({"already_gone": gone} if gone else {}),
                "dropped_messages": finished.dropped,
            }

        @server.tool()
        def start_session(name: str, question: int) -> dict:
            """Start a new, independent LADO session `name` in this repository, with this
            session's kits, provider, permission mode and without, once the human approved
            it: `question` is the id of your ask_human question with the brief attached,
            answered with the choice "Start session <name>". Its supervisor gets the
            attached artifacts, copied, as its task; nothing comes back to this session.

            `warnings` names what the new session's agent waits for in its terminal (e.g.
            its CLI's folder trust): tell the human."""
            # The name first: a second call of it is refused before it resolves anything. In
            # `lado server`: the session's layers, once for the call; the new session is in
            # its project, so they are its own.
            with _reasons(), runtime.claiming_session(name), runtime.acting_layers(session):
                started = runtime.start_approved_session(session, agent, name, question)
            return {
                "session": started.session.name,
                "repo": started.session.repo,
                "lead": started.lead,
                "provider": started.chosen.line() if started.chosen else None,
                "warnings": started.warnings,
            }

    return server


# The id of the client's initialize replayed before a handshake client's request (`answer`).
OPENING = "lado-opening"
ANSWER_WITHIN = 10.0  # seconds the SDK may take to answer one request (`answer`)
ACKNOWLEDGED = "notifications/subscriptions/acknowledged"


def answer(
    server: MCPServer,
    request: dict,
    initialize: dict | None,
    limited: bool = True,
) -> list[dict]:
    """The JSON-RPC messages `server`'s SDK sends for the client's `request`, as it writes
    them over stdio (`serve`): up to its result or error, or for `subscriptions/listen` up to
    its acknowledgment. A session of its own: after an `initialize` of the client's params
    `initialize` and `notifications/initialized`, whose answer is not among them, for a
    handshake client; for a 2026-07-28 request (None), the request alone. TimeoutError when
    the SDK has not answered within ANSWER_WITHIN (`limited`; else no limit);
    agent_api.Unreadable for a request the SDK cannot read."""
    opening = []
    if initialize is not None:
        opening = [
            {"jsonrpc": "2.0", "id": OPENING, "method": "initialize", "params": initialize},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
        ]
    try:
        lines = [  # as the SDK's stdio transport reads a line
            jsonrpc_message_adapter.validate_json(json.dumps(m), by_name=False)
            for m in [*opening, request]
        ]
    except ValidationError as error:
        raise agent_api.Unreadable(str(error)) from None
    id, listen = request.get("id"), request.get("method") == "subscriptions/listen"

    async def run() -> list[dict]:
        to_sdk, sdk_in = anyio.create_memory_object_stream(len(lines))
        sdk_out, from_sdk = anyio.create_memory_object_stream()
        lowlevel = server._lowlevel_server  # as `serve` runs it
        said = []
        with anyio.fail_after(ANSWER_WITHIN if limited else None):
            async with anyio.create_task_group() as group:
                group.start_soon(
                    lowlevel.run, sdk_in, sdk_out, lowlevel.create_initialization_options()
                )
                for line in lines:
                    await to_sdk.send(SessionMessage(line))
                async for sent in from_sdk:
                    message = json.loads(
                        sent.message.model_dump_json(by_alias=True, exclude_unset=True)
                    )
                    if opening and message.get("id") == OPENING:
                        continue
                    said.append(message)
                    if message.get("id") == id or (
                        listen and message.get("method") == ACKNOWLEDGED
                    ):
                        break
                # Before the cancel: the SDK's last write for a request it still holds (a
                # listen) then fails at once, instead of a second's wait and a warning.
                from_sdk.close()
                group.cancel_scope.cancel()
        return said

    return anyio.run(run)


def call(server: MCPServer, request: dict, initialize: dict | None) -> dict:
    """The JSON-RPC answer `server`'s SDK gives the client's `tools/call` `request`, as
    `answer` makes it, with no limit of time: a tool cut there would go on in its worker
    thread with its answer lost. A tool's notifications before it are not kept."""
    said = answer(server, request, initialize, limited=False)
    return next(m for m in said if m.get("id") == request.get("id") and "method" not in m)


def serve(server: MCPServer, stdin: BinaryIO, stdout: BinaryIO) -> None:
    """Run `server` as MCPServer.run("stdio") does, but on these streams: the process's own
    are lado.mcp_stdio's, which passes the client's lines on. Ends at the end of `stdin`,
    and closes both."""

    async def run() -> None:
        with (
            io.TextIOWrapper(stdin, encoding="utf-8", errors="replace") as text_in,
            io.TextIOWrapper(stdout, encoding="utf-8") as text_out,
        ):
            async with stdio_server(anyio.wrap_file(text_in), anyio.wrap_file(text_out)) as (
                read,
                write,
            ):
                # The SDK's private server (mcp<3; tests/test_mcp_stdio.py fails when it goes).
                lowlevel = server._lowlevel_server
                await lowlevel.run(read, write, lowlevel.create_initialization_options())

    anyio.run(run)
