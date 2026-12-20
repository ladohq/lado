## 1. Baseline and the red tests

- [x] 1.1 Timings on `main`, Linux in LADO's container, median of 20: `list_models` in
  `server` mode and its first call after the supervisor's start; a `list_agents` call and
  the turn-end hook in the default mode. Check: the numbers in the build report.
- [x] 1.2 The negative tests, red on `main`'s code: the record's new keys; `list_models` in
  `server` mode with the session's `LADO_ENV_DIR` and `PATH` while the server has others;
  no MCP SDK and no `lado.db` in `lado mcp` for `list_models`; the refusal of a session
  without the record; `lado ls` and `lado stop --all` from another tmux socket. Check: the
  red output in the build report, or `xfail(strict=True)` committed first.

## 2. The record

- [x] 2.1 `runtime.recorded_environment` records `LADO_AGENT_ENV` (always), `LADO_ENV_DIR`,
  `LADO_REPOS` and the set ones of `agent_env.SHELL_BASE` (D1). Check:
  `tests/test_runtime.py` (the keys; `shell` when unset; no secret layer's value).

## 3. The bound environment

- [x] 3.1 `agent_env.acting_for`, `NotRecorded`; `source`, `layers`, `from_shell`,
  `outside` read the bound environment; `runtime.agent_layers` gives the tool's refusal
  (D3, D4). Check: `tests/test_agent_env.py` (shell and inherit from a binding, the
  record's `LADO_*` over the sent ones, the refusals, nothing bound as before).

## 4. The call route

- [x] 4.1 `list_models` in `agent_client.SERVER_TOOLS`, `ENVIRONMENT_TOOLS`, `environ` in
  the `/mcp/call` body; the route's check of the field; `agent_api._made` binds the record
  and the sent environment (D2, D5). Check: `tests/test_agent_client.py`,
  `tests/test_mcp_stdio.py`, `tests/test_agent_socket.py` (no part of `environ` in a row or
  the journal).

## 5. The tmux checks

- [x] 5.1 `has_session`, `window_names`, `pane_pids`, `popup`, `loop.tmux_gone` re-raise
  `tmux.NoSocket` (D7). Check: `tests/test_tmux.py`, `tests/test_loop.py`.

## 6. lado ls and lado stop

- [x] 6.1 `runtime.on_its_socket`; `session_status`, `stop_session`, `stop_all` under it;
  the lines of `lado ls`, `lado stop` and `lado stop --all` (D6). Check: `tests/test_cli.py`,
  `tests/test_runtime.py`, integration `tests/integration/test_session_sockets.py`.

## 7. End to end

- [x] 7.1 `test_worker_model.py`, `test_session_model.py`, `test_mcp_tool_calls.py` (the
  server started elsewhere, no SDK in the front, the refusal, the isolation of a held
  `list_models`) in both modes. Check: `uv run pytest -m integration -n auto <files>` and
  with `--agent-api server`; `make test-integration` and `AGENT_API=server` in CI.
- [x] 7.2 A `server`-mode `list_models` case per CLI in `tests/live/`, run with `make
  test-live-local` in LADO's container (balance checked first, cost reported). Check: the
  build report's run output.
- [x] 7.3 Timings after, as in 1.1. Check: the build report.

## 8. Docs and CHANGELOG

- [x] 8.1 `docs/design/agent-api.md` (decision 8, "Not built yet", the record),
  `docs/design/agents.md`, `docs/design/modules.md`, `docs/cli.md` (`lado ls`, `lado
  stop`); a CHANGELOG line under Changed for `lado ls` and `lado stop`, under
  `## 0.52.0 (unreleased)`: main is frozen for 0.51.0 and this change merges after its
  final (add the heading when it is missing). Check: read against the code.

## 9. Manual checklist

- [x] 9.1 The checklist in the pull request, run word for word on Linux in LADO's
  container before the review: both modes; a server started with another `LADO_ENV_DIR`
  and `PATH`; a session with its record removed; `lado ls` and `lado stop --all` from
  another socket; `cat errors.jsonl` whole. Check: the build report.
