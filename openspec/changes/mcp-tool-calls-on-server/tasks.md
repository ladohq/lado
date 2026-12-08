## 1. Baseline and the red tests

- [x] 1.1 Timings on `main`, Linux in LADO's container, median of 20: a `list_agents` call
  in each mode; the hook of a turn's end in the default mode; the first tool call after an
  agent's start in `server` mode (with the SDK's load). Check: the numbers in the build
  report.
- [x] 1.2 The negative tests, red on `main`'s code: in `server` mode a `list_agents` call
  loads no MCP SDK and opens no `lado.db` in `lado mcp`'s process; the outage over 10 s
  (not made, can be repeated); a short restart of 4 s (made once); a send cut by a crash
  (error naming `send_message`, sent once); a call that never started (made once); a
  refusal of the core (no tmux, a closed window, a `LadoError`) as its reason in both
  modes; the isolation (B's call and hook in bounds while A's call hangs); D9: a
  `ValueError` of the build on `/mcp/answer` is 500 and journaled. Check: the red output
  in the build report, or `xfail(strict=True)` committed first.

## 2. The rule of an artifact's file

- [x] 2.1 `agent_client.own_file(file, cwd, temp, home)`, the pure rule with today's
  texts; `artifacts._own_file` uses it; `artifacts.write` takes given bytes through the
  call's context (D7). Check: `tests/test_artifacts.py` (the existing cases unchanged; a
  write from given bytes; the server's check of a resolved path touches no file).

## 3. The server half

- [x] 3.1 `state`: a `tool` row `started`, then `answered`; `prune_requests` forgets
  `tool` rows a day old (D3). Check: `tests/test_state.py`.
- [x] 3.2 `mcp_server`: `carry` (the mid-turn lines on a result and an error), `_Server`
  with `carry=False`; one `tools/call`'s answer on a built server without the 10 s cut
  (D2, D6). Check: `tests/test_mcp_server.py` (equal to the stdio SDK's answer; an error
  result; an image result; `carry` both ways; the in-process results unchanged).
- [x] 3.3 `agent_api.mcp_call`: the token's agent and tool set, `SERVER_TOOLS` only, the
  session's environment, started / answered / run again by tool (D3), the take with the
  answer within the deadline (D6), `read_messages` in one transaction, its path read for
  a nested commit (D3), the built server's lock for the build only (D8). Check: unit
  tests per rule; `read_messages` inside a rolled back `state.transaction()` leaves
  nothing read; two concurrent calls of one agent.
- [x] 3.4 `agent_socket`: `POST /mcp/call`, `Lado-Call-Id`, the route's body cap, the
  in-flight repeat (503 `call in progress`), 503 `call not made`, 409 for another schema,
  the 400 rule for both MCP routes (D1, D7, D8, D9); `GET /mcp/tools` gives the agent's
  folders (D7). Check: `tests/test_agent_socket.py`.
- [x] 3.5 `flow_advance`'s path read for a process it starts. Check: the build report says
  it starts none (or tells the lead and stops this tool).

## 4. The front

- [x] 4.1 `agent_client.mcp_call`: one id per call, retries while unreachable for 10 s,
  the 50 s wait, the texts of D4 by whether a request was written whole, the file read in
  the front (D2, D4, D7). Check: `tests/test_agent_client.py`.
- [x] 4.2 `Front` in `server` mode: a thread per call of `SERVER_TOOLS`, answers in any
  order, the error answers, the lazy SDK only for the other tools (D5, D10). Check:
  `tests/test_mcp_stdio.py` with a fake server half (no SDK loaded for the ten; loaded for
  `list_models`; one `initialize` answer; a slow call does not hold a quick one).
- [x] 4.3 Leftovers (D11): the test of a failed `mcp_ready` tried again at the next
  listing; `mcp_tool_set`'s docstring; the built servers of gone agents dropped by the
  server's chores; the session passes' checks read for a write held across tmux. Check:
  unit tests; the reading's finding in the build report (and BACKLOG.md when it is one).

## 5. End to end

- [x] 5.1 A new integration file for the spec's outage, restart, crash, never-started and
  isolation scenarios, the core's refusals in both modes, and no SDK or `lado.db` in
  `lado mcp` for a simple call. Check: `uv run pytest -m integration <file>` and with
  `--agent-api server`.
- [x] 5.2 `test_mid_turn_messages.py`, `test_human_messages.py`, `test_flow_runs.py` in
  both modes. Check: each with `-m integration`, and with `--agent-api server`.
- [x] 5.3 A live case in `server` mode: `send_message` and `write_artifact` through the
  server for each CLI. Check: OpenRouter's account balance first (not the key's limit);
  `make test-live-local`, all four CLIs, in LADO's container; the cost to the lead; over
  $1 stop and ask the human.
- [x] 5.4 Timings after the change (as 1.1). Check: a simple call in `server` mode within
  20 % of the default mode's (else a finding for the lead); the default mode's hook within
  10 % of `main` (else stop and ask the human); the first call after an agent's start
  without the SDK's load.

## 6. Documents and the checklist

- [x] 6.1 `docs/design/agent-api.md` (the route and its order of checks, the call rows,
  the client's table, "Not built yet"), `docs/design/agents.md` (MCP), `docs/design/modules.md`,
  `docs/testing.md` for the live case. Check: read against the code.
- [x] 6.2 The manual checklist in the pull request from its start (both machines, both
  modes, all ten tools with `write_artifact(file=)` and `flow_advance` in a small run, the
  server killed mid-call, unreachable over 10 s, `cat errors.jsonl` whole), run by the
  developer word for word on Linux in LADO's container before the review. Check: its
  output in the build report.
- [ ] 6.3 `make lint`, `make test`, `openspec validate mcp-tool-calls-on-server --strict`,
  the trial archive; CI green.
