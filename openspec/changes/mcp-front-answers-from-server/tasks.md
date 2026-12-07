## 1. Baseline and the red tests

- [x] 1.1 The first `tools/list`'s time from `lado mcp`'s start on `main`, median of 20,
  each mode, handshake (2025-06-18) and 2026-07-28 clients, on Linux in LADO's container
  (D11). Check: the numbers in the build report.
- [x] 1.2 The negative tests, red on `main`'s code: in `server` mode a handshake and a
  2026-07-28 client get `initialize`/`server/discover` and `tools/list` with no MCP SDK
  loaded (`test_mcp_stdio.py`, a backend whose load blocks; integration
  `test_mcp_start.py`, `sys.modules` reported by the process); a 2026-07-28 client's
  `tools/list` answered before the SDK's load; no `mcp-cache` folder in `server` mode;
  F7: a client that stops reading, then closes the input, ends the process within 2 s;
  `agent_api` does not load `mcp_stdio`; no server at the start: exit within 11 s with
  "LADO server is unreachable" on stderr (likely green on `main`: say so). Check: red
  output in the build report, or `xfail(strict=True)` committed first.

## 2. The server half

- [x] 2.1 `tool_set` into `agent_api`; `agent_api` imports no `mcp_stdio` (D7). Check:
  `tests/test_mcp_stdio.py`, the import test, `make test` green.
- [x] 2.2 `mcp_server`: the SDK's messages for one housekeeping request, handshake (after
  the given `initialize`) and 2026-07-28, on a built server (D1). Check: unit tests per
  method and era equal the stdio SDK's answers to the same requests.
- [x] 2.3 `agent_api.mcp_answer` and the route `POST /mcp/answer` in `agent_socket`, the
  token's agent and tool set, `HOUSEKEEPING` only (400 otherwise), the built servers kept
  per agent and launch (D1, D2). Check: `tests/test_agent_socket.py` (route, 400, 401
  another launch, memo reused, new launch rebuilds).

## 3. The front

- [x] 3.1 `agent_client.mcp_answer` (the front's retry rule, Refused, Failed) (D3). Check:
  `tests/test_agent_client.py`.
- [x] 3.2 The server-mode `Front`: relay of `HOUSEKEEPING` in order, the kept
  `initialize`, error answers for unreachable/refused/failed, the listen request held,
  `mcp_ready` once after the first `tools/list`, no cache (D3, D5, D6). Check:
  `tests/test_mcp_stdio.py` with a fake server half.
- [x] 3.3 The lazy backend in `server` mode: load on the first non-housekeeping request,
  replay of `initialize` and `notifications/initialized`, its answer dropped,
  `record_ready` False (D4). Check: `tests/test_mcp_stdio.py`: one `initialize` answer,
  the tool call's result, notifications passed after the load.
- [x] 3.4 The bounded write at the input's end, both modes (D8). Check: the F7 test of
  1.2 green in both modes; the existing input-end tests green.

## 4. End to end

- [x] 4.1 `tests/integration/test_mcp_start.py` in both modes: the server-mode cases of
  1.2, a handshake and a 2026-07-28 client listing and calling a tool, answers equal to the
  default mode's, `mcp_ready` once, a worker's tool set. Check:
  `uv run pytest -m integration tests/integration/test_mcp_start.py` and with
  `--agent-api server`.
- [ ] 4.2 Smoke: `test_a_cli_on_a_server_calls_lado_s_tools` in `server` mode, no
  `mcp-cache` (D10). Check: CI's smoke cells green on the pull request (it changes
  `src/`, so the smoke runs). Built as a test of its own,
  `test_each_cli_lists_and_calls_lado_s_tools_in_server_mode`: that test is Kilo's and
  OpenCode's only, and Claude Code and Codex call LADO's tools on servers of their own APIs.
- [ ] 4.3 The regression run: `make lint`, `make test`, the changed integration files in
  both modes; `make test-integration` and `make test-integration AGENT_API=server` left
  to CI; `ci-ok` green.
- [x] 4.4 The first `tools/list`'s time on the branch, as 1.1 (D11). Check: the numbers
  beside `main`'s in the build report and the pull request; server mode slower than
  `main`'s → stop and ask the human.
- [ ] 4.5 Live: `make test-live-local`, the four CLIs, in LADO's container, with the
  human's yes and a limited key (over $1 → stop and ask). Check: the result and its cost
  in the build report.
- [x] 4.6 The manual checklist in the pull request from its first push, run by the
  developer word for word on Linux in LADO's container before the review: in each mode an
  agent sees and calls LADO's tools; in `server` mode no `mcp-cache`; the server killed,
  then an agent started: `lado mcp` starts the server (who started it named from the
  journal, `lado log`, `server.json`) or exits with the error, three times in a row; the
  default mode as before. Check: the checklist's results in the build report.

## 5. Documents

- [x] 5.1 `docs/design/agent-api.md` (the route in the request checks' list and the
  routes' section, the retry table), `docs/design/agents.md` (the MCP section: the
  server-mode front), `docs/design/modules.md` (`mcp_stdio`, `agent_api`,
  `agent_socket`, `mcp_server`), the modules' docstrings. Check: the documents true to
  the code; `openspec validate mcp-front-answers-from-server --strict`.
