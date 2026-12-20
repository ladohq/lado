# Tool calls on the server: implementation plan

**Goal:** in `server` mode the ten simple LADO tools run in `lado server`, each call one
request with an id of its own, by the Agent API spec's outage and restart rules;
`lado mcp` loads no MCP SDK and opens no LADO file for them; `write_artifact(file=)` is
read on the agent's side; LADO's refusals reach the agent as their reasons; one session's
hanging call holds up no other session; the default mode unchanged.

**Architecture:**
- `agent_client.py`: `SERVER_TOOLS`, the cut texts, `own_file` (the folder rule),
  `mcp_call` (ids, retries, the 50 s wait, the texts by whether a request was delivered).
- `artifacts.py`: `_own_file` through `own_file`; a write from given bytes.
- `state.py`: `tool` rows `started` and `answered`; their pruning.
- `mcp_server.py`: `carry`; `_Server(carry=False)`; one `tools/call` answered on a built
  server with no 10 s cut.
- `agent_api.py`: `mcp_call` (token, tool set, environment, rows, the take with the
  answer, `read_messages` in one transaction); the built servers dropped by the chores.
- `server/agent_socket.py`: `POST /mcp/call`, its cap, the in-flight repeat, the 400 rule;
  the folders in `GET /mcp/tools`.
- `mcp_stdio.py`: a thread per call of `SERVER_TOOLS`; the lazy SDK for the rest.

**Tech stack:** Python 3.10+ standard library in the front, the MCP SDK 2.3 in the server,
SQLite, pytest with the fake agent and a real `lado server` (`--agent-api server`).

**Spec:** `openspec/changes/mcp-tool-calls-on-server/` and
`docs/superpowers/specs/2026-12-08-mcp-tool-calls-on-server-design.md`.

## Global constraints

- No new dependency (ask the lead). No schema step (one needed: ask the lead; more than
  one: ask the human).
- A simple call in `server` mode over 20 % slower than in the default mode (median of 20):
  a finding for the lead. The default mode's hook over 10 % slower than on `main`: stop
  and ask the human.
- Live runs over $1 in total: stop and ask the human; check OpenRouter's account balance
  (not the key's limit) before the run.
- No epic numbering, step names or `docs/epics/` links in code, docs, specs or the UI.
- Each negative test is run red before its fix, and the build report says so.
- Tests and manual checks write only under their own temporary folders; never the working
  `lado` tmux socket or the human's `LADO_HOME`.
- A scope that grows: ask the human "still this task, or a new one?".

## Review focus

1. "Not made" said only when no request was delivered whole (Task 5).
2. A write tool's `started` row committed before any effect; the answer and the mid-turn
   take in one transaction; nothing taken past the deadline (Task 4).
3. `read_messages` in one transaction with no nested commit on its path (Task 4).
4. No lock or transaction held across a tool's tmux or file work; the built server's lock
   for its build only (Task 4, Task 7).
5. The file rule: one function, the same texts in both modes, the server never opening
   the file (Task 2).
6. The front's answers out of order and the input's end while calls run (Task 6).

---

### Task 1: Baseline and the red tests

**Files:** Modify `tests/test_mcp_stdio.py`, `tests/test_agent_socket.py`; Create
`tests/integration/test_mcp_tool_calls.py`.

- [ ] Time on `main`, Linux in LADO's container, median of 20: a `list_agents` call in each
  mode, the default mode's turn-end hook, the first call after a `server`-mode agent's
  start.
- [ ] Write the negative tests of the change's tasks 1.2 (spec scenarios: "A call during
  an outage", "A short restart", "A send cut by a crash", "A call that never started",
  "A message through the server", "The recipient's window is closed", "A call that hangs",
  "A failure while building the agent's SDK server"); run them red on `main`; commit them
  as `xfail(strict=True)` or put the red output in the build report.

### Task 2: The file rule

**Files:** Modify `src/lado/agent_client.py`, `src/lado/artifacts.py`,
`tests/test_artifacts.py`.

- [ ] `own_file(file, cwd, temp, home) -> Path`, today's resolution and text, no import
  of `state`.
- [ ] `artifacts._own_file` calls it; `artifacts.write` takes given bytes and a resolved
  path from the call's context (a context variable the server sets), checking the path by
  the rule without opening it.
- [ ] Tests: the existing confinement cases unchanged; a write from given bytes; a
  resolved path outside refused with no file access (spec: "A file outside").

### Task 3: The rows

**Files:** Modify `src/lado/state.py`, `tests/test_state.py`.

- [ ] `TOOL_REQUEST = "tool"`, `STARTED = "started"`; a write of a started row; the kept
  answer read by id for either state; `prune_requests` for both kinds.
- [ ] Tests: started then answered; a started row read as started; pruning a day old.

### Task 4: The server half of a call

**Files:** Modify `src/lado/mcp_server.py`, `src/lado/agent_api.py`,
`tests/test_mcp_server.py`.

- [ ] `mcp_server.carry(message, taken)` on a result and an error; `_Server.call_tool`
  uses it; `build(..., carry=True)`.
- [ ] One `tools/call` answered on a built server with no `ANSWER_WITHIN` cut.
- [ ] `agent_api.mcp_call(token, call, call_id, request, initialize, file, deadline)`:
  `SERVER_TOOLS` only; the token's agent and tool set; `runtime.session_environment`;
  the rows by tool (D3); the take and the answered row in one transaction while before
  the deadline (D6); `read_messages` whole in `state.transaction()`.
- [ ] Read `state.read_messages`, `artifacts.read_attachments`, `runtime.take_mid_turn`
  for a nested `BEGIN`/`COMMIT`/`ROLLBACK`; a test that a rolled back transaction leaves
  nothing read.
- [ ] Read `runs.advance` and what it calls for a process it starts; none expected.
- [ ] Tests: the answer equals the stdio SDK's for the same call (text, structured,
  image, error); a write tool's repeat answered and started; a read tool made again; the
  take within and past the deadline (spec: "A message waiting during a call", "A call
  finished too late"); two concurrent calls of one agent.

### Task 5: The route and the client

**Files:** Modify `src/lado/server/agent_socket.py`, `src/lado/agent_client.py`,
`tests/test_agent_socket.py`, `tests/test_agent_client.py`.

- [ ] `POST /mcp/call`: `Lado-Call-Id`, `Lado-Wait`, the body's fields, its cap; the
  in-flight repeat; 503 `call not made`; 409 another schema; the 400 rule for both MCP
  routes (spec: "The Agent API answers 400 only for a request it cannot read").
- [ ] `GET /mcp/tools` gives `folders`; the front keeps them.
- [ ] `agent_client.mcp_call`: retries for 10 s, the 50 s wait, the D4 texts by whether a
  request was written whole (spec: "The server goes away after the request", "No answer in
  time"); the file read in the front (spec: "A file of the worktree", "A file over the
  limit").
- [ ] Tests for each route rule and each text.

### Task 6: The front

**Files:** Modify `src/lado/mcp_stdio.py`, `tests/test_mcp_stdio.py`.

- [ ] A thread per `tools/call` of `SERVER_TOOLS`, the answer or the error written when it
  comes; the housekeeping in order as before.
- [ ] The lazy SDK triggered only by a line that is neither (spec: "A tool the server does
  not run yet", "A simple tool in server mode").
- [ ] Tests: no SDK loaded for the ten; loaded for `list_models` with one `initialize`
  answer; a slow call does not hold a quick one (spec: "Concurrent calls of one agent");
  the input's end with calls in flight ends the process at once; a failed `mcp_ready`
  tried again at the next listing.

### Task 7: The leftovers

**Files:** Modify `src/lado/agent_client.py`, `src/lado/agent_api.py`,
`src/lado/server/run.py`; read `src/lado/server/run.py`'s session passes.

- [ ] `mcp_tool_set`'s docstring; the built servers of gone agents dropped by the chores
  (a unit test).
- [ ] Read `check_starts`, `check_turns` and their callees line by line for a write
  transaction held across a tmux call; the finding in the build report and BACKLOG.md.

### Task 8: End to end

**Files:** `tests/integration/test_mcp_tool_calls.py`,
`tests/integration/test_mid_turn_messages.py`, `tests/integration/test_human_messages.py`,
`tests/integration/test_flow_runs.py`, `tests/live/test_live.py`.

- [ ] The red tests of Task 1 green in both modes where the mode applies; the isolation
  test extended to calls (B's call and hook in bounds while A's call hangs); a refusal of
  the core as its reason in both modes; `lado mcp`'s process with no SDK module and no
  `lado.db` open for a simple call.
- [ ] The three files in both modes: `uv run pytest -m integration -n auto <files>` and
  the same with `--agent-api server`.
- [ ] Live: a `server`-mode case per CLI calling `send_message` and `write_artifact`;
  balance check, `make test-live-local` with all four CLIs in LADO's container, the cost
  to the lead.
- [ ] The timings again (Task 1's), against the thresholds.

### Task 9: Documents, the checklist, the regression run

**Files:** `docs/design/agent-api.md`, `docs/design/agents.md`, `docs/design/modules.md`,
`docs/testing.md`.

- [ ] The route, its checks, the call rows, the client's table, "Not built yet" now
  naming only the heavy tools.
- [ ] The manual checklist in the pull request from its start, by the brief's standing
  rules; run word for word on Linux in LADO's container before the review.
- [ ] Regression: `make lint`, `make test`, `make test-integration` and
  `make test-integration AGENT_API=server` (or CI's), `openspec validate --strict`, the
  trial archive; CI's `ci-ok` green.
