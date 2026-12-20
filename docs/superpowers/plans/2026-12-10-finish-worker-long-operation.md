# A long finish_worker on the server: implementation plan

**Goal:** in `server` mode a `finish_worker` slower than 2 s answers with an operation id
(the call's own id) and the front of `lado mcp` polls it to the result, up to 120 s from the
call; past that, after a restart of the server, or for an unknown id, the agent gets a text
that says to check `list_agents`, and nothing is made twice; a second finish of the same
worker while one runs is refused; each provider writes LADO's tool timeout (150 s) in
`server` mode so no CLI gives up first. The default mode unchanged.

**Architecture:**
- `agent_client.py`: `LONG_TOOLS` (`finish_worker`: 120.0), `LONG_ANSWER_WITHIN` (2 s),
  `KEEP_OPERATION` (600 s), `OPERATION_POLL` (10 s); the poll in `mcp_call`; the texts
  `STILL_RUNNING` and the unknown operation's in `cut` (D1, D4).
- `server/agent_socket.py`: a long tool's call on a daemon thread under `_once`'s flight,
  the 2 s answer (200 or 202); the route `POST /mcp/operation` by D3's table.
- `agent_api.py`: the poll's read of a call's row (`operation(token, call, id)`).
- `state.py`: the age of a kept answer (`stored_request` returning `at`, or a sibling).
- `runtime.py`: the set of (session, worker) being finished and its refusal (D5).
- `providers/base.py`: `TOOL_TIMEOUT` derived from `LONG_TOOLS`; `claude.py`, `codex.py`,
  `opencode_family.py` write it on `lado` in `server` mode (D6).

**Tech stack:** Python 3.10+ standard library in the front; pytest with the fake agent,
real tmux, real git and a real `lado server` (`--agent-api server`).

**Spec:** `openspec/changes/finish-worker-long-operation/` and
`docs/superpowers/specs/2026-12-10-finish-worker-long-operation-design.md`.

## Global constraints

- No new dependency (ask the lead). No schema step (one needed: ask the lead; more than
  one: ask the human).
- A hook or a simple call in the default mode over 10 % slower than on `main` (median of
  20): stop and ask the human. A quick `finish_worker` in `server` mode over 20 % slower
  than main's (26 ms after the move of `finish_worker`): a finding for the lead with the
  timings.
- A CLI whose tool timeout cannot be raised to 120 s by any key (task 1): stop and ask the
  human, with the measurement and the options.
- Live runs over $1 in total: stop and ask the human; check OpenRouter's account balance
  (not the key's limit) before the run, and report each run's cost.
- No epic numbering, step names or `docs/epics/` links in code, docs, specs or the UI.
- Each negative test is run red before its fix, and the build report says so.
- Tests and manual checks write only under their own temporary folders and use their own
  `LADO_HOME` and `LADO_TMUX_SOCKET`; never the working `lado` socket.

## Task 1. The CLIs' tool timeouts and the red tests

- By hand in LADO's container: a fake MCP server (a few lines of Python on stdio) whose
  tool sleeps 90 s, configured for each CLI as LADO configures its `lado` server; once
  without the key of D6, once with it (Claude Code `timeout` 150000 in `--mcp-config`,
  Codex `tool_timeout_sec = 150`, Kilo and OpenCode `timeout: 150000`). Record each CLI's
  version, when it gave up without the key, and that it waited with it; for Claude Code
  whether the call moved to the background (`CLAUDE_CODE_MCP_AUTO_BACKGROUND_MS`) or was
  cut as idle (`CLAUDE_CODE_MCP_TOOL_IDLE_TIMEOUT`). A model is needed to make the call:
  the smoke's local endpoint cannot call tools, so use the live setup with the cheapest
  model, cost reported, or name another way in the report.
- Timings on `main`: a quick `finish_worker` in `server` mode; the turn-end hook and
  `list_agents` in the default mode (median of 20, `LC_ALL=C`, successful calls only).
- Red on `main` (output in the build report, or `xfail(strict=True)` committed first):
  1. integration `test_mcp_tool_calls.py`, `server` mode: a finish held by a git
     `reference-transaction` hook for 55 s gets its result (red: "did not answer within
     50 s"); the test shortens nothing of the 50 s;
  2. unit `test_agent_socket.py`: a long tool done in 0.3 s answers 200 with no
     `operation`; one held 3 s answers 202 `{"operation": <id>}` within 2.5 s;
  3. unit: `POST /mcp/operation` with another launch's id is 404 and shows nothing;
  4. unit/integration: a `started` row with no flight polled is 409 `restarted`, and the
     front's text is "LADO server restarted during finish_worker; check list_agents
     before calling it again"; no git runs for it;
  5. unit: an answer kept 11 minutes ago (the clock injected) polled is 404.

## Task 2. The server

- `agent_client`: the constants and texts. `agent_socket._mcp_call`: for a tool of
  `LONG_TOOLS`, the work on a daemon thread inside `_once`'s flight, the wait of
  `min(LONG_ANSWER_WITHIN, the request's deadline)`, 200 or 202. The route `/mcp/operation`
  (`call_id=True`, an empty body) reading the flight, then the row (D3). `agent_api` and
  `state` give the row with its age. Check: tasks 1.2-1.5 green; `test_state.py` for the
  age.

## Task 3. The front

- `agent_client.mcp_call`: on 202, poll with `Lado-Wait` of `min(OPERATION_POLL, left)`;
  unreachable retried as a call; each outcome of D4 as a `CallFailed` with its text and a
  `hooks.log` line. Check: `test_agent_client.py` (each outcome with a fake server), 
  `test_mcp_stdio.py` (a polled `finish_worker` holds up no `list_agents` sent meanwhile).

## Task 4. One finish at a time

- `runtime.finish_worker`: the set and lock (D5), the refusal before anything is read.
  Check: `test_runtime.py`: a second call while the first is held (a fake `_run_git` that
  waits on an event) is refused with the text and changes nothing; the pair leaves the set
  on a result and on an exception.

## Task 5. The providers

- `base.TOOL_TIMEOUT` = `max(LONG_TOOLS.values()) + 30`; each provider writes it on `lado`
  when the launch is in `server` mode. Check: the providers' unit tests: the key and value
  in `server` mode, none in the default mode, none on a kit's MCP server.

## Task 6. End to end

- `tests/integration/test_mcp_tool_calls.py`, `server` mode: task 1.1's case green; a quick
  finish with no poll (the route's log has no `/mcp/operation`); the deadline shortened in
  the test (the front's `LONG_TOOLS` from an environment variable of the tests only, or a
  monkeypatch in the fake agent's process: pick the one the suite already uses) ends with
  the "still running" text, and the worker is finished afterwards; the server killed
  (`kill -9`) during the poll and started again: the "restarted during" text, `git branch
  -D` run once (a git wrapper's log); a second finish while the first is held is refused;
  the isolation case: A's finish held by a hook that writes a mark when its hold begins, B
  measured after the mark: B's turn-end hook, a poll-free `list_agents` and an
  `/mcp/operation` poll of B's own within 2× B's baseline and under 1 s.
- `tests/integration/test_agents.py`: the finish cases in both modes.
- Check: `uv run pytest -m integration -n auto tests/integration/test_agents.py
  tests/integration/test_mcp_tool_calls.py`, and the same with `--agent-api server`; CI
  runs `make test-integration` and `make test-integration AGENT_API=server`.

## Task 7. Live and timings

- `tests/live/`: a `server`-mode case per CLI where the supervisor finishes a worker whose
  git hook holds the finish 70 s (over every CLI's default tool timeout) and the agent's
  next output shows the result. `make test-live-local` in LADO's container on the four
  CLIs; balance first; cost reported. A case the live suite cannot drive is named with
  what covers it instead.
- Timings after, as in task 1, on the branch.

## Task 8. Docs

- `docs/design/agent-api.md`: "Tool calls in the server" and "The client as built" get the
  long operation (the route, D3's table, D4's texts, the 10 minutes), "Not built yet" loses
  `finish_worker`'s 50 s; `docs/design/agents.md`: each CLI's tool timeout key and what
  task 1 measured; `docs/design/modules.md` for `agent_client`, `agent_socket`, `runtime`.
  Check: read against the code.

## Task 9. Manual checklist

- In the pull request from the start; run word for word on Linux in LADO's container before
  the review (Kilo and OpenCode on `lado-check`), then fixed, then by the human on macOS
  (Claude Code). Each time: a real supervisor finishes a worker whose git hook holds the
  finish over 50 s (the step checks it was that long), the agent gets the result; the
  server killed in the middle of the poll (in LADO's container `kill -9` of the server, as
  `lado server stop` stops the container), three times in a row without pauses: the "check
  list_agents" text, the work done once, idle awaited up to 2 minutes; a quick finish as
  before; the default mode as before; `cat errors.jsonl` whole. The checklist follows the
  standing rules of the pull requests before it (own `LADO_HOME` and socket per command,
  a commit author per test repository, zsh-safe commands, cleanup of both tmux socket
  folders and the server's sockets on macOS, `ps -axEww`, the server's starter named).

## Tests per requirement

| Requirement | Layer | Tests |
|---|---|---|
| A long operation has an id, a deadline and a result to poll | unit, integration, live | tasks 1.3, 2, 3, 6, 7 |
| A worker is finished by one call at a time | unit, integration | tasks 4, 6 |
| No agent CLI gives up on a call LADO still polls | by hand, unit, live | tasks 1.1, 5, 7 |
| Regression | all | `make lint`, `make test`, the integration files above in both modes, CI's `ci-ok` |
