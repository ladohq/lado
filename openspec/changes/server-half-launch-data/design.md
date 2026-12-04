## Context

A hook's server half (`agent_api.hook_event`) runs in the hook's own process by default and
in `lado server` with `LADO_AGENT_API=server` (`server/agent_socket._hook_event`). `lado
mcp`'s server calls (`mcp_refusal`, `mcp_tool_set`, `mcp_ready`) likewise. One server serves
every session of its `LADO_HOME`, so its own environment is no session's
(`docs/design/agent-api.md`, decision 8). The code at `414b5f4d`:

- `providers/base.without_keys(text, keys=())` scrubs `os.environ`'s `LADO_MODEL_KEY_*`
  values and `keys`. Hook-time callers pass no `keys`: `claude._refusal` (`claude.py:203`,
  `:205`), Claude's `StopFailure` details (`:499`), `opencode_family.turn_error` (`:119`).
  Codex's `_failed_event` (`codex.py:814`) gets `keys` from the session loop
  (`runtime._server_keys`: `provider.launched_on(agent)`, then `model_settings.server_key`).
- `claude._refusal` returns None unless `os.environ` has `LADO_MODEL_SERVER` (`claude.py:200`).
  The launch writes the same id into the agent's `settings.json` (`_server_settings`), which
  `Claude.launched_on` reads back.
- `tmux.socket()` is `LADO_TMUX_SOCKET` or `lado` (`tmux.py:70`). The hook's hand-over types
  through `state.after_commit(lambda: tmux.send_text(...))` (`runtime.py:2569`), and the hook's
  sweep (`hooks.py:389` → `runtime._deliver`) types too. The sessions table records no
  socket.
- `agent_socket._serve` takes the identity from the token's claims (`_hook_call`,
  `McpCall(*claims)`); the client sends no session, agent or launch. The default mode's
  `agent_token.refusal` compares claims with the hook's arguments or `lado mcp`'s
  environment and refuses with "another launch".
- `_hook_event` calls `state.stored_request` before `agent_api.hook_event`; a
  `state.SchemaError` there reaches `_serve`'s generic handler: 500, a trace in
  `server.log`, a journal line.
- `telemetry.record` decides whether to queue an error by `telemetry.state()`, which reads
  `os.environ`'s `DO_NOT_TRACK`/`LADO_TELEMETRY`. A client's error sent to `POST /errors`
  already follows the server's choice.

`state.SCHEMA_VERSION` is 46.

## Goals / Non-Goals

Goals: in `server` mode the hook's server half takes the agent's model server, the keys to
scrub and the session's tmux socket from what LADO recorded, never from `lado server`'s
environment; every Agent API request names its agent and a mismatch with the token is
refused; a schema error on a hook's route is told as in one process; the tests pinned to the
default mode for these gaps run in both modes. The default mode behaves as before.

Non-goals: the rest of the session's environment for the tools that start agents (S12
writes it into the record made here); the server's start on demand; the queue; the agent's
environment without LADO's variables. See the proposal's Out of scope.

## Decisions

- **D1. The launch context of a hook event.** `providers/base.HookLaunch`, a frozen
  dataclass: `server: str | None` (the id of the model server the launch runs on, None for
  none or unknown) and `keys: Callable[[], tuple[str, ...]]` (the keys to scrub, read only
  when called). `Provider.parse_event(native, payload, launch)` gets it; `without_keys(text,
  keys)` reads no environment and takes the keys from its caller. `claude._refusal(failure,
  launch)` tests `launch.server`; Claude's details and `opencode_family.turn_error(error,
  keys)` scrub with `launch.keys()`. Codex ignores the context in `parse_event`; its
  `failed_turn` path keeps its `keys` callable.
  - Options: (a) **a context argument**; (b) a module-level "current launch" that
    `without_keys` and `_refusal` read, set by the server half: no signature change, but a
    hidden global that the session loop's path would also need set; (c) scrub after
    `parse_event` in `agent_api`, over the event's fields: Claude's refusal still needs the
    server before it parses. Reason: (a) is explicit, testable per provider, and the same
    shape as `failed_turn(agent, keys)`.
- **D2. Who builds the context.** `agent_api.hook_event(token, call, in_server=False)`
  (the parameter `store` renamed: the server's call both stores the event and acts on
  recorded data).
  - In the agent's process (`in_server=False`): `server = os.environ.get(MODEL_SERVER)`,
    keys = the values of `os.environ`'s `LADO_MODEL_KEY_*`, exactly as today. Default mode
    unchanged, including a key changed in Settings under a running agent.
  - In the server (`in_server=True`): `server = provider.launched_on(agent)`, keys =
    `model_settings.kept_keys()`, the kept key of every LADO model server, a key file LADO
    refuses to read skipped (as `runtime._server_keys` does), read at most once per event
    and only when called.
  - Options for the server's keys: (a) **every kept key**; (b) the launch's server alone
    (`launched_on`, `on_server(agent.model)`): Kilo and OpenCode get the keys of every
    server with models for their CLI, and the model in the agent's row may lag the CLI's.
    Scrubbing a key that is not in the text costs nothing. (a) is a superset of what the
    launch had, but for a key changed since the launch (the human's answer: accepted and
    documented).
  - `runtime._server_keys` (the session loop) stays as it is.
- **D3. The session's record.** Schema 46 → 47: `sessions.environment TEXT NOT NULL
  DEFAULT '{}'`, a JSON object of variable → value that LADO's server-side work needs for
  the session. Today it holds `LADO_TMUX_SOCKET` with the effective socket (`tmux.socket()`
  of the starting process, the default `lado` written out), so an absent key always means
  "not recorded". `state.Session.environment: dict[str, str]`; `add_session` and
  `resume_session` (`_set_settings`) write it, so every start and resume records the socket
  the session's windows run on. `MIGRATIONS[46]` adds the column; rows get `'{}'`.
  `tests/agent_helpers.previous_schema` drops it. The way back is the migration's copy, as
  for every step (`lado update <0.50.x>`).
  - Options: (a) **a JSON column on sessions**, which S12 extends with its variables; (b) a
    column `tmux_socket`: S12 would need another column or record; (c) a file per session
    under `LADO_HOME`: no migration, but a second store to keep and remove with the session
    (`lado forget`). Reason: (a) is one record, transactional, removed with its row, and
    extensible without a schema step. Secrets do not go there now; whether S12's layers
    may is S12's decision.
- **D4. The socket of a hook in the server.** `tmux.using(socket: str | None)`, a context
  manager over a `contextvars.ContextVar`: `tmux.socket()` returns the bound value when one
  is bound in the current thread's context, else the environment's, as today. Bound `None`
  means "this session has no recorded socket": `socket()` raises `tmux.NoSocket`, a
  `TmuxError` whose text names the session, `lado stop` and `lado start`.
  `agent_api.hook_event` with `in_server=True` binds the session's recorded socket around
  the whole event, its `after_commit` typing and the sweep it runs included; the default
  mode binds nothing. A `NoSocket` while typing writes one `hooks.log` line, journals
  nothing, and leaves what was handed over unconfirmed, so the session loop's sweep types it
  after `HOOK_OUTPUT_WAIT`.
  - Options: (a) **a context variable**; (b) a `socket` argument through every tmux call of
    the hook's path (`send_text`, `_deliver`, `_sweep_sent`, `hand_over`, captures): many
    signatures for one fact; (c) one tmux server per `LADO_HOME`, ignoring
    `LADO_TMUX_SOCKET` for sessions: a behaviour change for tests and users who keep
    sessions apart by socket. Reason: (a) is thread-local by construction (the entry runs a
    thread per connection), changes no signature, and S11/S12's tools bind it the same way.
- **D5. The request names its agent.** Every Agent API request carries `Lado-Session`,
  `Lado-Agent` and `Lado-Instance`, each the value percent-encoded as UTF-8
  (`urllib.parse.quote(value, safe="")`): session and agent names may hold any character of
  a folder's name. The hook client sends its arguments' values, the front of `lado mcp`
  its environment's (`LADO_INSTANCE` "" when unset), `POST /errors` the values of the call
  it reports. The entry, after the token's signature (step 4) and before the body: a missing
  or undecodable header is 400 naming it; values that differ from the claims are 401
  "another launch", by the same comparison as the default mode
  (`agent_token.matches(claims, session, agent, instance)`, shared by `refusal`), logged in
  `hooks.log` under the request's session and agent and journaled as `<where>:token`, as the
  default mode does. The route's call keeps the claims as its identity.
  - Options: (a) **headers on every route**; (b) fields in the JSON body: `GET /mcp/tools`
    has no body, and the hook's body is the CLI's event; (c) the client decodes the token
    and compares it itself: the refusal would not reach the server's journal, and a client
    could skip it. Reason: one rule for every route, checked where the logs and the journal
    are.
  - No Agent API version bump: version 1 has not been released (0.51.0 is unreleased), so no
    client without the headers exists.
- **D6. A schema error on the hook's routes.** `_hook_event` and `_hook_done` catch
  `state.SchemaError` and answer as the server half does in one process: `hooks.log` gets
  `<native> <session>/<agent>: <the error's text>` (which says LADO was upgraded under a
  running session), the answer is `{"answer": null}` (`{}` for `/hook/done`), nothing is
  stored or journaled. `_serve`'s generic handler also passes a `SchemaError` of any other
  route through the same line, so no route answers 500 for it (error-journal spec: a
  `SchemaError` is never journaled).
- **D7. Telemetry of a hook's error in the server.** It follows the server's choice
  (`telemetry.state()` of `lado server`'s environment and `consent.json`), as `POST /errors`
  already does; written in `docs/design/agent-api.md`. No code change (the human's answer).
- **D8. Reads of the process's environment left on the server's path.** Found by grep of
  the hook's and `lado mcp`'s server path at `414b5f4d`; named in the pull request with
  their owner, not fixed here:
  - `runtime.RETRY_DELAYS`, `HOOK_OUTPUT_WAIT`, `HOOK_OUTPUT_BACKSTOP`, `RESUME_DELAYS`,
    `loop.INTERVAL`: read at import, set only by tests before the server starts → the
    session's passes in the server.
  - `providers/base.agent_env` (`LADO_AGENT_API`, the launch's variables, `TMPDIR`),
    `codex` `spec.environ or os.environ`, `gui_session` place, `runtime.check_repo`'s
    `PATH`: launches and starts, not the hook's path → the tools that start agents.
  - `tmux.clean_env()`: the environment of the `tmux` client process itself; the command
    goes to the socket named, so it does not change where text is typed → nothing.
  The developer greps again on the branch; a new find on the hook's path is fixed here when
  under 30 lines, else named with an owner.
- **D9. Tests.** Each requirement at its lowest layer:
  - providers' context (D1): unit tests per provider, a canary key in the text and none in
    `os.environ`, red first;
  - schema 47 (D3): `tests/test_state.py` migration and record tests, red first;
  - `tmux.using` (D4): unit tests in `tests/test_tmux.py` (bound, unbound, `None`, another
    thread unaffected);
  - the entry (D5, D6): `tests/test_agent_socket.py`, red first;
  - end to end with the fake agent and a real server, both modes: the three refusal tests
    and the two token tests unpinned, the older-schema test unpinned, a new test of a
    session on its own socket (red first in `server` mode), a new test of a hook with
    another agent's token.

## Risks / Trade-offs

- **A key changed under a running agent** is not scrubbed in the server (D2). Mitigation:
  documented; the session loop's Codex path has the same limit today.
- **A session started before the upgrade** has no recorded socket (D3); in `server` mode its
  messages are typed by the session loop up to `HOOK_OUTPUT_WAIT` later, with one
  `hooks.log` line naming the way out. `lado update` restarts every session, so it records
  one.
- **Hook time.** The default mode adds the construction of a small object per event and
  nothing else; the plan measures 20 runs before and after (threshold 10 %).
- **The headers' cost** is three short header lines per request.

## Migration Plan

Schema 46 → 47 adds a column with a default; `lado update` backs up `lado.db.schema-46`
first, and `lado update <earlier release>` restores it. No data is rewritten.

## Open Questions

None: the human answered the design's questions (the artifact `design`).
