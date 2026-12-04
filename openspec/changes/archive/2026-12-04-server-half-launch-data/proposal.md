Task: LAD-370

## Why

With `LADO_AGENT_API=server` a hook's server half runs in `lado server`, one process for
every session of its `LADO_HOME`. Parts of it still read the process's own environment as
if they ran in the agent's hook, and the server's environment is nobody's
(`docs/design/agent-api.md`, decision 8). The integration suite in both modes (LAD-357)
found five gaps and pinned their tests to the default mode:

- **A model server's key reaches the human.** `providers/base.without_keys` scrubs the
  values of `LADO_MODEL_KEY_*` from `os.environ`. The server has none, so a key that a model
  server repeats in its refusal reaches the chat's line, the message's body, `lado.db` and
  the journal. Callers at hook time: `claude._refusal`, Claude's `StopFailure` details,
  `opencode_family.turn_error`.
- **Claude's 402 is lost.** `claude._refusal` reads `LADO_MODEL_SERVER` from `os.environ` to
  tell an agent on a model server from one on Claude Code's own login. In the server it is
  unset, so a refusal is taken for a temporary error and resumed instead of told.
- **Messages typed on the wrong tmux server.** `tmux.socket()` reads `LADO_TMUX_SOCKET`. The
  hook's hand-over (`runtime.send_text`) and the sweep it runs (`runtime._deliver`) type on
  the server's socket, not the session's.
- **Another agent's token is served.** The server takes the identity from the token's
  claims and never compares it with the hook's arguments or `lado mcp`'s `LADO_SESSION`,
  `LADO_AGENT`, `LADO_INSTANCE`: the client does not send them. The agent-token spec's
  "wrong token" requirements fail in `server` mode, for `lado mcp` and for hooks.
- **"500 internal error" instead of the reason.** `server/agent_socket._hook_event` reads
  `state.stored_request` before `agent_api.hook_event`, so a database of another schema
  raises `SchemaError` outside the server half's own handler; the client logs "500 internal
  error" and the journal gets an error the error-journal spec forbids.

The root cause of the first three is one: the hook's server half takes the launch's data
from the process it runs in. The fourth is the protocol: a request names no identity to
check. The fifth is an order of calls in the entry.

Options weighed for where the server finds the launch's data (`design.md` D1-D4):

- A (taken): the server half gets a small launch context from its caller. In the agent's
  process it is the agent's environment, as today. In the server it is what LADO recorded:
  the model server from the launch's files (`Provider.launched_on`, already used by the
  session loop), the keys from LADO's kept keys (`model_settings.server_key`, already used
  by the session loop for Codex), the tmux socket from a new record of the session in
  `lado.db`. Long-term cost: one schema step now; the record is the one S12's tools extend.
- B: the client sends what it sees in its environment (the server's id, the socket, the
  keys). Fewer files to read, but a key would travel in a request, which the epic forbids,
  and the client's word would decide where the server types.
- C: the server reads the agent's environment from the agent's process or tmux. Not
  portable (no `/proc` on macOS), and not available for agents in containers (M2b).

## What Changes

- **The launch's data, never the server's environment.** `Provider.parse_event` gets the
  launch's model server and a way to get the keys to scrub; `without_keys` reads no
  environment. In the server the keys are LADO's kept keys of every model server, read only
  when an event carries an error's text. Claude's refusal reads the server from the
  launch's settings.
- **The session's record.** Schema 46 → 47: `sessions.environment`, a JSON object of the
  variables LADO's server-side work needs for the session, today `LADO_TMUX_SOCKET`; written
  at every start and resume. In the server, a hook types on that socket; a session without
  it gets nothing typed by the hook, one `hooks.log` line, and the session loop's sweep
  types the message later.
- **The request names its agent.** Every Agent API request carries `Lado-Session`,
  `Lado-Agent`, `Lado-Instance`; the entry refuses 401 "another launch" when they differ
  from the token's claims, logged and journaled as the default mode logs it.
- **A schema error through the server** is answered as in one process: nothing printed,
  `hooks.log` says LADO was upgraded under a running session, no journal line.
- **The pinned tests run in both modes**: the three refusal tests, the older-schema test,
  the other-launch test of `lado mcp`; new tests for a session on its own socket and for
  another agent's token on a hook.
- **Telemetry**: a hook's error in the server follows the server's choice of sending, as
  the client's errors already do; written into the docs.
- Docs: `docs/design/agent-api.md` (decision 8 built for hooks; the entry's checks; the
  telemetry choice), `docs/design/modules.md`, `docs/testing.md` if a fixture changes.
  No CHANGELOG line: server mode is a switch not yet released (0.51.0 unreleased).

## Scope

In: the hook's server half and `lado mcp`'s server calls in `server` mode; the session's
record of the tmux socket; the identity headers; the schema error on the hook's route; the
grep of the hook's and `lado mcp`'s server path for reads of the process's environment,
each fixed or named in the pull request with the step that owns it.

Out of scope:

- The rest of the session's environment (layers, `LADO_ENV_DIR`, `LADO_REPOS`,
  `LADO_AGENT_ENV`) for the tools that start agents: S12 writes it into the same record.
- The server's start on demand and update/uninstall in `server` mode: S8.
- The on-disk queue: S6.
- The agent's environment without LADO's variables: M2b.
- The session loop's import-time delays (`runtime.RETRY_DELAYS`, `HOOK_OUTPUT_WAIT`,
  `HOOK_OUTPUT_BACKSTOP`, `RESUME_DELAYS`, `loop.INTERVAL`): only tests set them, before the
  server starts; the passes move into the server in S9, which owns them.
- A key changed in Settings under a running agent: in the server the old key is not
  scrubbed, as in the session loop's Codex path today; closing it would make the client
  scrub its payload, a second place for one rule (the human's answer, question 3).
- A version bump of the Agent API: no client of version 1 has been released.

## Capabilities

### Modified Capabilities

- `agent-api`: the request names its agent and the entry compares it with the token; the
  server half acts on the launch's data; the session's record; a schema error through the
  server.
- `agent-token`: the two "wrong token" requirements hold in both modes.
- `provider-refusals`: the key and Claude's server read from the launch in both modes.

## Impact

- Code: `src/lado/providers/base.py`, `claude.py`, `opencode_family.py`, `codex.py`
  (signature only), `src/lado/agent_api.py`, `src/lado/agent_client.py`,
  `src/lado/server/agent_socket.py`, `src/lado/tmux.py`, `src/lado/state.py` (schema 47),
  `src/lado/runtime.py` (`start_session` records the socket), `src/lado/model_settings.py`
  (the kept keys of every server).
- Tests: `tests/test_state.py`, `tests/agent_helpers.previous_schema`,
  `tests/test_agent_socket.py`, provider unit tests, `tests/integration/test_provider_refusals.py`,
  `test_agents.py`, `test_mcp_start.py`, a new integration test of a session on its own
  socket.
- Schema 47 inside 0.51.0 (unreleased minor); no new dependency; no CHANGELOG line.
