# The Agent API's client: implementation plan

**Goal:** with `LADO_AGENT_API=server` an agent's hook and the front of its `lado mcp`
reach `lado server` over the Agent API's socket, with the protocol's headers and its retry
budgets per class; the hook starts through a light entry without `lado.cli` in both modes;
Claude Code's `SessionEnd` has a true limit; the hook's time is measured as the isolation
test's baseline. The default mode behaves as before, only faster.

**Architecture:** `agent_client` gains an HTTP client over the Unix socket, chosen per call
by `LADO_AGENT_API`; the launch (`providers/base.agent_env`) passes the switch and the
socket's path; `hook_argv` runs the new `lado.hook_entry` with the event's class and the
CLI's limit; the server's entry gains `POST /errors` and 503 while stopping. The pieces the
client shares with `telemetry` move into a light module.

**Tech stack:** Python 3.10+ standard library (`http.client`, `socket`, `secrets`,
`argparse`), pytest, the integration tests' fake agent and real `lado server`.

**Spec:** `openspec/changes/agent-api-client/` (proposal, three deltas, `design.md` D1–D16)
and `docs/superpowers/specs/2026-12-03-agent-api-client-design.md`.

## Global constraints

- No new dependency, no schema change (`SCHEMA_VERSION` stays 45). A need for either stops
  the build: ask the lead (a dependency) or the human, "a step or a new task?" (the schema).
- The default stays `inprocess`; a client in `server` mode never calls `agent_api` in its
  process; no silent fallback anywhere.
- No token's text in any request log, `hooks.log` line, journal line or test output.
- The hook's time in the default mode, median of 20, more than 10 % slower than on `main`:
  stop and ask the human. In `server` mode over 150 ms (median): a finding for the lead.
- Live runs over $1 in total: stop and ask the human.
- G1 or any other rule that turns out to change what a user sees: ask the human with a
  recommendation before building it.
- No epic numbering, step names or `docs/epics/` links in code, docs, specs or the UI.
- A minor release: CHANGELOG line under `## 0.51.0 (unreleased)`.
- Each negative test is run red before its fix, and the build report says so.

## Review focus

1. Budgets: no attempt after the budget, no sleep past it; the session-start's 25 s; a
   notification's attempt from `--limit 4` (Claude Code's exit) ends within 2.5 s of start.
2. The same `Lado-Event-Id` in every attempt and in `/hook/done`.
3. G1 and the refusals: none retried; 503 retried; each logged once without the token.
4. The light entry's imports, and `lado.cli hook` still working with the old argv.
5. `/errors`: strict body; both versions in the line; session and agent from the token only.
6. 503 before the token's check, and only while stopping.

## Task 1: the baseline

Before any change, on `main`'s commit of the branch: a throwaway script (outside the
repository, in `$TMPDIR`) starts a session of the fake agent in a trial `LADO_HOME` and a
private tmux socket, then times 20 runs of the hook command exactly as `hook_argv` writes it
for a `Stop` of an idle agent with an empty queue (stdin the fake agent's payload), wall
time from spawn to exit; median and p95. Linux: the container or `lado-check`. The Mac's
numbers: the human's checklist (below). Keep the script for Task 9.

## Task 2: the light shared pieces

Files: `src/lado/error_lines.py` (new), `src/lado/telemetry.py`, `tests/test_lazy_imports.py`.

1. Test first: `import lado.error_lines` loads no `lado.state` (red: the module is missing).
2. Move `bounded_append`, `rotate`, `trim`, `_type_name`, `_frames`, `fingerprint`, `scrub`
   (and the constants they use) into it; `telemetry` imports them under the old names.
3. `uv run pytest -n auto tests/test_telemetry*.py tests/test_lazy_imports.py` green.

## Task 3: the light entry

Files: `src/lado/hook_entry.py` (new), `src/lado/hooks.py`, `src/lado/cli.py`,
`tests/test_lazy_imports.py`, `tests/test_hook_halves.py`.

1. Test first: a fresh `import lado.hook_entry` has none of `mcp`, `lado.cli`, `lado.state`,
   `lado.runtime`, `lado.tmux`, `lado.mcp_server` loaded (red).
2. Move `hooks.main` to `hook_entry.main`, with an `argparse` parser of `<event> --session
   --agent --instance [--class C] [--limit S] [--read-only CWD REPO]` and `if __name__ ==
   "__main__"` as `mcp_stdio` has it. `HookCall` gets `event_id` and `kind` (the class or
   None).
3. `cli.py`'s `hook` command accepts `--class` and calls `hook_entry.main`.
4. Tests that called `hooks.main` call `hook_entry.main`.

## Task 4: the argv and Claude Code's timeout

Files: `src/lado/providers/base.py`, `src/lado/providers/claude.py`,
`tests/test_providers.py`, `tests/test_read_only_hooks.py`.

1. Tests first (red): every provider's hook argv runs `lado.hook_entry` and has `--class`
   equal to `event_class`, `--limit` equal to `hook_limit` when not None; a read-only turn
   hook ends with `--read-only <cwd> <repo>`; Claude Code's `SessionEnd` has `"timeout": 4`
   in its settings and `hook_limit("SessionEnd") == 4`.
2. `hook_argv` per D7; `claude._timeout` per D14.

## Task 5: the switch and the address

Files: `src/lado/agent_client.py`, `src/lado/providers/base.py`, unit tests.

1. Tests first: `agent_env` without the variable has neither variable; with `server` both,
   the address equal to `agent_socket.socket_path(state.home(), os.getuid())`; with
   `remote` a `LadoError` naming `LADO_AGENT_API`, `inprocess` and `server`; a launch with it
   opens no window (the launch's existing test fixture). `agent_client.mode()` for unset,
   `inprocess`, `server` and another value.
2. Build per D2 and D3.

## Task 6: the HTTP client and the budgets

Files: `src/lado/agent_client.py`, `tests/test_agent_client.py` (new).

1. A fake server for the tests: a `socketserver.ThreadingUnixStreamServer` on a short path
   (`tempfile.mkdtemp(dir="/tmp")`, removed after) that answers a scripted list of statuses
   and records each request's line, headers and body; or a refused / missing socket.
2. Tests first (red against the in-process client):
   - "needs an answer": 503, 503, 200 → three attempts, the answer printed; unreachable for
     the whole budget → attempts stop at min(deadline, 10 s), none after, no sleep past it
     (a fake monotonic clock and sleep); the same `Lado-Event-Id` in each attempt and in
     `/hook/done`; `Lado-Age` grows from the hook's `began`; `Lado-Wait` is what is left;
     the session-start's timeout is 25 s with `--limit 600`.
   - "notification": one attempt only, for unreachable, 503 and 500; its timeout
     min(2 s, deadline − now); `--limit 4` → ends within 2.5 s of start; no time left → no
     attempt, logged.
   - 400, 401, 404, 409, 413: one attempt, one `hooks.log` line (409 with both versions), no
     token in it; 500 and 502 the same (G1), with "not queued" absent.
   - unreachable outcomes logged with "not queued: no queue yet".
   - no `LADO_AGENT_API_ADDRESS` → unreachable, the variable named in the log.
3. Build per D1, D4, D5, D8, D9, D10; the log per D11.

## Task 7: the front of `lado mcp` and the client's errors

Files: `src/lado/agent_client.py`, `src/lado/mcp_stdio.py`, `tests/test_agent_client.py`,
`tests/test_mcp_stdio*.py`.

1. Tests first: `mcp_refusal` in `server` mode makes one `GET /mcp/tools` and returns the
   401's reason or None; `mcp_tool_set` after it makes no second request; `mcp_ready` posts
   once; unreachable for 10 s → `main` exits with "LADO server is unreachable" on stderr.
2. `report_error(where, exc, ...)`: in `server` mode one `POST /errors` with D12's body
   (scrubbed by `error_lines.scrub`); in `inprocess` mode `telemetry.record` as today. The
   front's `_journal` and the hook's unexpected errors call it (D12).

## Task 8: the server's side

Files: `src/lado/server/agent_socket.py`, `src/lado/server/run.py`, `src/lado/server/app.py`,
`src/lado/telemetry.py`, `tests/test_agent_socket.py`.

1. Tests first: `POST /errors` with a full body → 200 `{}` and one `errors.jsonl` line with
   the server's `lado`, `client_lado`, session and agent of the token; a missing or unknown
   field → 400 naming it, the journal unchanged. After `entry.stopping()`: a request without
   a token → 503 `server stopping` (before the 401), with `Connection: close`.
2. Build per D12 (a `telemetry.record_client` for the line and the statistics' queue) and
   D13 (the callback from `run.serve` to `app.Server.shutdown`).

## Task 9: end to end

Files: `tests/integration/` (a new file for the client in `server` mode, or the existing
hook and server files), `tests/smoke/test_hook_waits.py`.

1. Integration, with the fake agent and a real `lado server` started as
   `test_server_process.py` does, `LADO_AGENT_API=server` in LADO's environment:
   - a supervisor and a worker start, a message to the idle worker is handed over at its
     turn's end through the socket (the server's side sees the request), and the worker's
     `lado mcp` lists its tools and records `mcp_ready`;
   - a client's unexpected error (a fake agent payload that makes the client fail, or a
     test hook) reaches the server's `errors.jsonl` with `client_lado`;
   - the server stopped while the worker is busy: its turn-end hook ends empty within its
     budget and exits 0, and `hooks.log` names the outage;
   - in `inprocess` mode a hook run with the old argv (`run_module("lado.cli", "hook", ...)`)
     hands over the queue.
2. The smoke test of `SessionEnd`: renamed per D14, the bound 4 s, the window 3.0–5.5 s.
   Written, run by CI's smoke only.
3. `make test-js` green with the new argv in the plugin's options.

## Task 10: the measurement after

The script of Task 1 on the branch: `lado.hook_entry` in `inprocess` and in `server` mode
(a running `lado server` of the trial home), 20 runs each, Linux. Thresholds of the Global
constraints. The numbers (Linux and, from the human's checklist, macOS; both modes; before
and after) go into the pull request's description.

## Task 11: documents

`docs/design/agent-api.md` (decision 9 built, the client as built: the switch, the
address, the budgets table, G1, `/errors`, 503), `docs/design/agents.md` (the hook's entry
and argv; Claude Code's `SessionEnd` row and finding 1 resolved), `docs/design/modules.md`
(`hook_entry.py`, `error_lines.py`, `agent_client.py`, `agent_socket.py`), `docs/testing.md`
(running the suites with `LADO_AGENT_API=server`), AGENTS.md's Layout, CHANGELOG.md
(Improved: hooks start faster, with the measured numbers).

## Regression run

`make lint`; `make test`; `uv run pytest -m integration -n auto <changed and new files>`;
`make test-js`; `openspec validate agent-api-client --strict` and the trial archive. CI runs
the full integration suite, the UI tests, the container tests and the smoke (the
`SessionEnd` test among them). Live: Codex through `make test-live` on OpenRouter (the lead
or CI's `live.yml`); Kilo and OpenCode on a cheap OpenRouter model on `lado-check` (the
lead); Claude Code on the human's subscription by the checklist. Each run's cost goes to
the lead.

## The pull request's manual check

The pull request's description carries a checklist for an agent on each machine (the
human's Mac, `lado-check`), each step with its expected result:

1. A fresh folder; `env | grep LADO_` and `unset` of whatever a past test left (including
   `LADO_AGENT_API`, `LADO_AGENT_API_ADDRESS`); fetch and check out the pull request's
   branch in a clone of its own, not the human's working copy.
2. The build by LAD-321's rules: `make dist`, the wheel into a trial tool folder (or
   `uvx --from <wheel>`).
3. Both modes, each in its own trial `LADO_HOME` and `LADO_TMUX_SOCKET`:
   - default: `lado ui --no-open --port <free>`, a session of Claude Code (Mac) or Kilo
     (`lado-check`) in a scratch repository; a turn; a message from the supervisor to a
     worker (`spawn_worker` then `send_message`); an MCP tool (`list_agents`); `lado stop`.
     Expected: as on `main`; `hooks.log` without errors.
   - `LADO_AGENT_API=server` exported in the shell of `lado ui` and `lado start`: the same
     steps; expected the same, and the agent's environment (`tmux show-environment` or
     the launch's `env.json`) has `LADO_AGENT_API=server` and `LADO_AGENT_API_ADDRESS`
     equal to `jq -r .agent_api <trial>/server.json`.
   - `server` mode, `lado server stop` while the worker is busy: its turn ends, the agent
     keeps working, `hooks.log` names the unreachable server; `lado ui` again, the next
     turn's hook reaches it.
   - `LADO_AGENT_API=remote`: `lado start` refuses naming the variable and both values.
4. The hook's timing script on the Mac (given in the pull request, run from `$TMPDIR`):
   both modes, before (the `main` wheel) and after; the numbers sent back.
5. Cleanup: stop the trial sessions, remove the trial homes, the trial tool folder and the
   scratch repositories this run created, `unset` the variables; nothing else.
