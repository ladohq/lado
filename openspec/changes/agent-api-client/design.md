## Context

The hook (`lado.cli hook` → `hooks.main`) and the front of `lado mcp` (`lado.mcp_stdio`)
are client halves that call the server half `agent_api` through `agent_client`, in their
own process. `lado server` already listens for the Agent API on
`/tmp/lado-<uid>/api-<h>.sock` (`server/agent_socket.py`: `socket_path`, `Entry`, the routes
`POST /hook/event`, `POST /hook/done`, `GET /mcp/tools`, `POST /mcp/ready`, the checks in the
order route → version → token → signature → size → body → launch, `API_VERSION = 1`), and
writes the path to `server.json` as `agent_api`. Nothing calls it.

The protocol's earlier design (archived change `agent-api-protocol`, D1 to D16) named the
headers (D1), the status codes and what the client does with them (D4), the retry budgets
(D7: backoff 0.1 s doubling to 1 s; the 10 s cap; a notification's one attempt of 2 s), the
deadlines (D14: a request's timeout is what is left of its budget, 25 s for the
session-start hook) and `POST /errors` (D15). This change builds them on the client's side,
except what needs the server's event store or the on-disk queue.

`hook_argv` writes `--limit` only into a read-only agent's turn hooks, and no class: the
client cannot know a hook's budget without importing the providers. Claude Code's
`SessionEnd` has no `timeout` in LADO's config, so the CLI waits for it 1.5 s, while
`claude.hook_limit` gives 600 s.

## Goals / Non-Goals

Goals: the transport over the socket behind `LADO_AGENT_API=server`; the address from the
launch; the headers; the retry budgets per class and G1; the front's three calls; the
client's errors in the server's journal; 503 while the server stops; the light hook entry;
a true limit for Claude Code's `SessionEnd`; the hook's time measured in both modes.

Non-goals: the server's event store and its use of `Lado-Wait`, the on-disk queue, tool
calls and operations over the socket, the automatic start of the server, marking a launch
refused, recording the mode with the session. See the proposal's Out of scope.

## Decisions

- **D1. The transport lives in `agent_client`, chosen per call.** Each public call
  (`hook_event`, `hook_done`, `mcp_refusal`, `mcp_tool_set`, `mcp_ready`, and the new
  `report_error`) reads the mode (D2) and either imports `agent_api` as today or sends a
  request. The HTTP layer is `http.client.HTTPConnection` with a `connect` that opens an
  `AF_UNIX` socket to the address; one connection per request, closed after it (a hook makes
  one or two requests; keep-alive saves nothing a process lives for). Options: (a) **this**;
  (b) a separate module per mode; (c) an HTTP library. Reason: one place for the headers and
  budgets, the standard library only (the spec), and the lazy-import test sees the module
  both modes load.
- **D2. The switch is read from the agent's environment; the launch sets it.**
  `agent_client.mode()` reads `LADO_AGENT_API`: unset or `inprocess` → in-process, `server`
  → socket; any other value is logged to `hooks.log` and the call ends as an unreachable
  server's (no fallback). `providers/base.agent_env` copies `LADO_AGENT_API` from LADO's own
  environment when set, raises `LadoError("LADO_AGENT_API is <value>: use inprocess or
  server")` for another value (the launch fails loudly, no window opened), and in `server`
  mode adds `LADO_AGENT_API_ADDRESS`. Options for where the mode lives: (a) **the launcher's
  environment, at each launch**; (b) a column of the session (a schema step for a switch
  that lives until the default flips). Consequence: a session whose agents are launched
  from two places with different values runs mixed; the switch is set where LADO starts
  (`lado server`, `lado start`), and the docs say so.
- **D3. The address is the server's own path function, not `server.json`.**
  `agent_env` sets `LADO_AGENT_API_ADDRESS` to `agent_socket.socket_path(state.home(),
  os.getuid())` (imported at call time: `agent_socket` imports `providers.base`). Options:
  (a) read `server.json`'s `agent_api`: no address when the server is not running at the
  launch, and the agent stays without one for its life though the server starts later;
  (b) **the function the server itself binds with**: the same value as `server.json`'s,
  known before the server runs, one source of truth (the path is fixed per `LADO_HOME`,
  decision 3 of the record). The client never computes it (the spec): it only reads the
  variable.
- **D4. Headers.** Every request: `Authorization: Bearer <token>`, `Lado-Api-Version: 1`,
  `Lado-Wait: <seconds, 3 decimals>`, `Content-Type: application/json` with a body. The hook
  routes add `Lado-Age: <seconds, 3 decimals>` (now − the hook's `began`, monotonic) and
  `Lado-Event-Id: <32 lowercase hex>`, made once per hook run by `secrets.token_hex(16)` and
  kept on the `HookCall` (a new field `event_id`), so every attempt and the hook's
  `/hook/done` carry the same id. The server ignores `Lado-Event-Id` and `Lado-Wait` until
  its event store; they are sent now so that the client does not change with it.
- **D5. Budgets per class (the archived D7 and D14, made exact).**
  - The hook's deadline from its start: `limit - STARTUP_RESERVE - QUEUE_RESERVE` (0.5 s and
    1.0 s) when `--limit` is given, else none.
  - "Needs an answer": attempts while unreachable (D7) until `min(deadline, began + 10 s)`;
    backoff 0.1 s doubling to 1 s, never sleeping past that end. Each attempt's timeout
    (`Lado-Wait`) is what is left to the deadline, at most 10 s from the hook's start with no
    limit, and for the session-start hook at most 25 s (its wait for MCP runs inside the
    request). A request that times out after it was sent ends the hook: the budget is spent.
    As built, the 25 s cap holds for every call that needs an answer and has a limit: the
    client cannot tell the session-start hook from the others without the providers, and no
    other server half takes that long.
  - "Notification": one attempt whose timeout is `min(2 s, deadline - now)`; nothing left
    (≤ 0.05 s) means no attempt, logged as "no time left".
  - `/hook/done`: one attempt, timeout `min(2 s, deadline - now)`, as a notification.
  - The front of `lado mcp`: each call retries while unreachable for at most 10 s from its
    start, attempt timeout 10 s.
- **D6. The light entry: `lado/hook_entry.py`.** It holds `main` (moved from `hooks.main`,
  same behaviour) and its argument parsing with `argparse` (standard library), and is run
  as `interpreter.run_module("lado.hook_entry", <event>, --session, --agent, --instance,
  --class, [--limit], [--read-only cwd repo])`. `lado.cli hook` stays, its parser takes the
  old arguments (and `--class` when given) and calls `hook_entry.main`. `hooks.py` keeps
  `handle` and the server half's helpers; its docstring and `agent_api`'s say where the
  client is. `base.mcp_server` stays as it is: it already runs `lado.mcp_stdio`, the front's
  light entry, without `lado.cli`. Options: see the proposal. Reason: the import of
  `lado.cli` is most of a hook's time (the record's decision 9).
- **D7. Every hook argv has `--class` and the CLI's `--limit`.** `hook_argv` writes
  `--class <event_class(provider, native)>` for every hook and `--limit <hook_limit>` when
  the provider gives one; `--read-only` stays for a read-only agent's turn hooks. The client
  needs both to keep its budget without importing the providers. Options: (a) **in the
  argv**; (b) a table in the client (a second source of truth beside the providers);
  (c) asking the server (a round trip before the first, and no answer when it is down).
- **D8. G1: a 5xx other than 503.** Logged with its status and error, never retried, never
  queued, for both classes; a hook prints nothing and exits 0; the front's call raises its
  error (at the start: `lado mcp` exits with it). Options: (a) **as a refusal**; (b) as
  unreachable (retry, queue): a failure that repeats would spend every budget and replay a
  poison event from the queue, and without the server's event store a retry could apply an
  event twice; (c) one retry for "needs an answer" (the same risks, smaller). Reason: the
  server half journaled the trace already (`agent_socket._serve`); the hook's outcome is
  today's in-process outcome of an error in `agent_api.hook_event` (nothing printed, the
  sweep types the queue). Not a question for the human: nothing a user sees differs from an
  error in one process today.
- **D9. What counts as unreachable.** No address, the socket missing (`FileNotFoundError`),
  `ConnectionRefusedError`, a connect that times out, a connection reset or closed before
  the status line, and 503. 400, 401, 404, 409 and 413 are refusals (logged with the
  answer's `error`, and for 409 both versions); any other status is G1's. Every outcome but
  200 is one line in `hooks.log`: `<native> <session>/<agent>: agent-api <route>: <what>`,
  the token never.
- **D10. What would be queued is logged as lost.** Until the on-disk queue exists, a
  notification or a spent "needs an answer" whose server was unreachable writes "not
  queued: no queue yet" in its log line. The in-process mode is unchanged.
- **D11. The client's own log.** The client writes `hooks.log` itself in `server` mode, in
  `LADO_HOME` from `lado.lado_home` (every client of this stage has it), with the bounded
  append `telemetry` uses. That function and the error's scrubbed form (`_type_name`,
  `_frames`, `fingerprint`, `scrub`) move from `telemetry.py` into a new module of the
  standard library only, `lado/error_lines.py`, which `telemetry` imports and re-exports:
  `telemetry` imports `lado.state`, which the client must not. Options: (a) **move them**;
  (b) a copy in the client (two scrubbers that drift apart).
- **D12. `POST /errors`.** Body: `where` (string, e.g. `hook:Stop` or `mcp:start`), `lado`
  (the client's version), `type`, `message`, `traceback`, `chain` (strings), `stack`
  (strings), `fingerprint` (string), `provider` (string or null); every field required,
  no other, checked as the other routes' bodies. Answer 200 `{}`. The server writes one line
  to `errors.jsonl` as `telemetry.record` does (its own `lado`), with `client_lado` beside
  it, session and agent from the token, and queues its scrubbed form for usage statistics
  when sending is on. No `Lado-Age`. The client calls it in `server` mode for an unexpected
  exception of its own that no `/hook/done` reports (one before the event was sent, the
  transport's own, the front's `mcp:cache` journal), as a notification (one attempt). In
  `inprocess` mode `report_error` calls `telemetry.record` as today.
- **D13. 503 while stopping.** `Entry` gets `stopping()`, which sets an event the handler
  checks first: from then every request is answered 503 `{"error": "server stopping"}` with
  `Connection: close`, its declared body taken within the cap as any refusal's. `app.Server.
  shutdown` calls it at its start, through a callback `run.serve` gives the app; `run.serve`
  closes the entry after uvicorn ends, as today. Reason: a client retries 503 within its
  budget; a request answered 200 by a server that then dies would be lost.
- **D14. Claude Code's `SessionEnd` timeout: 4 s.** `claude._timeout("SessionEnd")` gives 4,
  written into its hook's config, and `hook_limit` returns it; the hook's deadline is then
  4 − 1.5 = 2.5 s, and a notification's attempt is 2 s. The smoke test
  `test_claude_code_waits_for_a_session_end_hook_1_5_s_at_its_exit` becomes
  `..._waits_for_a_session_end_hook_to_its_timeout_at_its_exit`, holding the kill within
  3.0 to 5.5 s of the hook's start (the old window 1.0 to 1.9 s was too narrow for a slow
  runner). The human chose 4 s (see "Questions for the human").
- **D15. The front of `lado mcp` in `server` mode.** `mcp_refusal` sends `GET /mcp/tools`:
  a 401 is the refusal (its `error` the reason), a 200 keeps the tool set for
  `mcp_tool_set`'s first call, so the start makes one request. `mcp_ready` sends
  `POST /mcp/ready`. An unreachable server at the start: after 10 s `main` exits with
  "lado mcp: LADO server is unreachable" on stderr. The backend (the SDK of `mcp_server`)
  stays in the front's process.
- **D16. The measurement.** A throwaway script, kept out of the repository, runs a hook of a
  fake agent's session 20 times per case (median, p95): `lado.cli hook` on `main`,
  `lado.hook_entry` in `inprocess` and in `server` mode, on Linux (`lado-check` or the
  container) and on the human's Mac. The numbers go into the pull request; the lead copies
  them into the epic's records.

## Questions for the human

1. Claude Code's `SessionEnd`: an explicit `timeout` of 4 s (its limit true, the exit waits
   at most about 2 s when LADO hangs) or the truthful 1.5 s (no attempt fits, the exit
   event never reaches the server in `server` mode)? Recommended: 4 s. **Answer:** 4 s.

## Risks / Trade-offs

- A retry after a connection broken mid-answer can apply a hook event twice until the
  server keeps event ids: `server` mode stays a test switch until then.
- The hook's `hooks.log` line per non-200 answer can grow during an outage: the bounded
  append caps the file as today.
- Agents launched before the update keep the `lado.cli` argv and its cost until their
  session restarts.
- A session's agents launched from processes with different `LADO_AGENT_API` run in mixed
  modes (D2).

## Test layers for the build

- Unit (`tests/test_agent_client.py`, new; a small fake server on a socket in `tmp_path`'s
  short path or a stubbed connection): retries until the budget and none after; the same
  `Lado-Event-Id` in every attempt and in `/hook/done`; a notification's single attempt;
  400, 401, 404, 409, 413 logged, not retried, not queued; G1 for 500 and 502; 503 retried;
  `Lado-Age` and `Lado-Wait` values; no address; an unknown mode; the session-start's 25 s.
- Unit (`tests/test_agent_socket.py`): `POST /errors` writes the line with both versions,
  400 for a bad body; 503 `server stopping` after `stopping()`, before the token's check.
- Unit (`tests/test_providers.py`, `tests/test_read_only_hooks.py`): every hook argv runs
  `lado.hook_entry` with `--class` and `--limit` as the provider gives them; Claude Code's
  `SessionEnd` timeout 4; `agent_env` in both modes and its refusal.
- Lazy imports (`tests/test_lazy_imports.py`): `lado.hook_entry` and `lado.agent_client`
  load no MCP SDK, `lado.cli`, `lado.state`, `lado.runtime`, `lado.tmux`.
- Integration (fake agent, real `lado server`): with `LADO_AGENT_API=server` a turn end's
  queue reaches the agent through the socket and `lado mcp` lists its tools and records
  `mcp_ready`; a hook of the old argv shape works; a client's error reaches the server's
  `errors.jsonl`; the server stopped mid-session: the hook ends empty within its budget.
- Plugin (`make test-js`): the plugins pass the new argv as given.
- Smoke: the `SessionEnd` test with its new bound (CI's smoke).
- Negative tests first red: the client's retry and G1 tests against the in-process client
  of `main`, the lazy-import test of the entry, the argv test.
