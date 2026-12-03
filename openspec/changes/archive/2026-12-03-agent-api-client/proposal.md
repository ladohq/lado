Task: LAD-353

## Why

The Agent API's entry listens in `lado server` (`server/agent_socket.py`), but no client
uses it: an agent's hook and its `lado mcp` still call the server half (`agent_api`) in
their own process, which opens `lado.db`, the tmux server and the key files itself. This
change builds the client's side of the protocol (`openspec/specs/agent-api`): a transport
over the Unix socket behind the switch `LADO_AGENT_API=server`, the retry budgets per
event class, and the client's errors in the server's journal. It is the first path through
the server end to end; the default stays `inprocess`, where agents behave as before.

Root cause of the hook's cost, which this change also cuts: every hook process imports
`lado.cli` (its whole parser and the modules it loads) before `hooks.main` runs, though the
client half needs only `agent_client`. The record (`docs/design/agent-api.md`, decision 9)
measured it: 85-96 ms for a whole `lado hook` against 22-27 ms for the client alone.

A fact the client's deadline leans on is wrong today: Claude Code waits for its
`SessionEnd` hook 1.5 s when the hook sets no `timeout` (`docs/design/agents.md`, Notes,
finding 1), while `claude.hook_limit("SessionEnd")` says 600 s. A notification's one
attempt of 2 s would be killed by the CLI before its own deadline.

Options weighed for the transport (`design.md` D1):

- A (taken): `http.client` on an `AF_UNIX` socket inside `agent_client`, one module for
  both modes, chosen per call by `LADO_AGENT_API`. No dependency; the hook and `lado mcp`
  share one implementation of the headers, budgets and refusals. Long-term cost: a small
  HTTP client of our own that grows with the later routes (`/mcp/call`, `/operations`).
- B: a separate client module per mode (`agent_client_http.py`). Two copies of the call
  signatures to keep in step; the mode would be chosen by import, which the lazy-import
  tests cannot see.
- C: an HTTP library (`httpx`, `requests`). A dependency in every hook process, and an
  import that costs more than the client it replaces; refused by the spec ("the client SHALL
  use the standard library only").

Options weighed for the light entry (`design.md` D6):

- A (taken): a new module `lado/hook_entry.py`, `hooks.main` moved there; `hook_argv` runs
  it with `interpreter.run_module`, as `mcp_server` already runs `lado.mcp_stdio`.
- B: a fast path at the top of `lado.cli` that skips its imports for `hook`. The parser and
  the module's top-level imports still load; the lazy-import test could not hold the line.
- C: one entry for the hook and `lado mcp` (`lado.agent_entry hook|mcp`). `lado mcp` is
  already lean (`lado.mcp_stdio`); a second name for it is a change of every agent's MCP
  config for nothing.

## What Changes

- **The switch.** `LADO_AGENT_API` (`inprocess` when unset, or `server`) is read by the
  launch from LADO's own environment and given to each agent with
  `LADO_AGENT_API_ADDRESS`, the socket's path, in `server` mode. An unknown value refuses
  the launch, naming the variable and its two values. A client in `server` mode never falls
  back to `inprocess`.
- **The transport.** `agent_client` speaks HTTP/1.1 over the socket with
  `Authorization: Bearer <token>`, `Lado-Api-Version`, `Lado-Event-Id` (128 random bits per
  hook run, the same in every attempt), `Lado-Age` (seconds since the hook began, monotonic),
  `Lado-Wait` (the request's timeout). The hook's routes `/hook/event`, `/hook/done`, the
  front's `/mcp/tools`, `/mcp/ready`, and `/errors`.
- **Retry budgets by class.** "Needs an answer": retries with the same id while the server
  is unreachable, backoff 0.1 s doubling to 1 s, until the CLI's limit from the hook's age
  less the reserves or 10 s, whichever is first; then prints nothing and exits 0.
  "Notification": one attempt within 2 s, or the CLI's limit less the reserves where
  shorter; never retried. 400, 401, 404, 409 and 413 are logged, never retried or queued.
  **G1:** a 5xx other than 503 is the server's own failure (it journaled the trace): logged,
  never retried, never queued, for both classes. Until the on-disk queue exists, what would
  be queued is logged as lost.
- **The front of `lado mcp`** in `server` mode asks the server for its tool set (which also
  tells a refused token) and records `mcp_ready` through it, retrying an unreachable server
  for at most 10 s; at its start it then exits with "LADO server is unreachable" on stderr.
  Tool calls still run in the front's own process (their own part).
- **The server's side.** `POST /errors` writes a client's unexpected error to the server's
  `errors.jsonl`, the client's LADO version beside the server's, session and agent from
  the token. A stopping server answers every request 503 until its socket closes.
- **The light entry.** `lado/hook_entry.py` holds the hook's client (`hooks.main` leaves
  `hooks.py`) and imports `agent_client` and the standard library only; `base.hook_argv`
  writes it, with the event's class (`--class`) and the CLI's limit (`--limit`) for every
  hook, not only a read-only agent's turn hooks. `lado hook` through `lado.cli` keeps
  working for agents launched before, until their session restarts.
- **Claude Code's `SessionEnd`** gets an explicit `timeout` of 4 s, so its limit is true and
  a notification's 2 s attempt fits; the smoke test of that wait checks the new bound with a
  wider window.
- **The hook's time** is measured in both modes on Linux and macOS (median of 20, before
  and after) and recorded in the pull request as the baseline of the isolation test.
- Docs: `docs/design/agent-api.md`, `docs/design/agents.md`, `docs/design/modules.md`,
  `docs/testing.md` (the switch for tests), AGENTS.md's Layout; a CHANGELOG line.

## Scope

In: the transport and its switch, the address variable, the headers, the retry budgets and
G1, the front's three calls in `server` mode, `POST /errors`, 503 while stopping, the light
entry and the new hook argv, the old argv's path, Claude Code's `SessionEnd` timeout and its
smoke test, the measurement, docs, CHANGELOG.

Out of scope:

- Event ids on the server (exactly-once processing, the stored answer) and the server's use
  of `Lado-Wait`: they need a schema step; the next part of the Agent API. Until then a
  retry after a broken answer may be processed twice, and `server` mode is for testing.
- The on-disk queue: its own part. What would be queued is logged as lost meanwhile.
- Tool calls over the socket (`POST /mcp/call`) and long operations: their own parts; the
  front's backend stays in its process.
- Starting the server from a client that finds none (the record's decision 2): with the
  automatic start of the server; until then a client in `server` mode finds the server
  unreachable and follows its class's rule.
- Marking a launch refused and the feed's notice for it: the part on refused hooks.
- Where `hooks.log` lives for a client without `LADO_HOME`: the boundary's stage; every
  client of this stage has `LADO_HOME`.
- Recording the mode with the session: the switch is a test switch until the default flips,
  read at each launch; a schema change for it is not worth it.
- A change of the OpenCode-family plugins: they run the argv LADO gives them; `make test-js`
  checks they pass it on.

## Capabilities

### Modified Capabilities

- `agent-api`: the switch and its refusal, the address variable by name, G1, 503 while the
  server stops, the client's errors through `POST /errors`, Claude Code's exit hook within
  a notification's attempt.
- `agent-hook-halves`: the two modes of the halves, the light entry, every hook argv with
  its class and limit, the previous argv through `lado.cli`.
- `hook-event-classes`: the class is written into the hook's argv and sets the client's
  budget in `server` mode; it changes nothing in-process.

## Impact

- Code: `src/lado/agent_client.py` (the transport), `src/lado/hook_entry.py` (new),
  `src/lado/hooks.py` (`main` leaves), `src/lado/cli.py` (`hook` calls the entry),
  `src/lado/mcp_stdio.py` (the start's message), `src/lado/providers/base.py`
  (`agent_env`, `hook_argv`), `src/lado/providers/claude.py` (`SessionEnd`'s timeout),
  `src/lado/telemetry.py` and a new light module for the error's form and the bounded log
  append, `src/lado/server/agent_socket.py` (`/errors`, 503), `src/lado/server/run.py` and
  `server/app.py` (stopping).
- Tests: `tests/test_agent_client.py` (new, unit, a fake server on a socket),
  `tests/test_agent_socket.py`, `tests/test_lazy_imports.py`, `tests/test_providers*.py`
  (argv), `tests/integration/` (both modes, the old argv, a client's error),
  `tests/smoke/test_hook_waits.py`, `make test-js`.
- No schema change, no new dependency. A minor release: the hook's argv, a launch variable
  and a route of the server change.
