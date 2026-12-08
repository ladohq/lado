# list_models on the server: implementation plan

**Goal:** a session records where its agents' environment comes from; in `server` mode
`list_models` runs in `lado server` on that record (an `inherit` session on its
supervisor's environment sent with the call), refuses a session without it, and loads no
SDK in `lado mcp`; `lado ls` and `lado stop` act on the session's recorded tmux socket; the
tmux checks let an unbound socket through as an error. The default mode's tools unchanged.

**Architecture:**
- `runtime.py`: `recorded_environment` (D1), `on_its_socket` and its use in
  `session_status`, `stop_session`, `stop_all` (D6); `agent_layers` turns `NotRecorded`
  into the tool's `LadoError` (D4).
- `agent_env.py`: the bound environment (`acting_for`, `NotRecorded`); `source`, `layers`,
  `from_shell`, `outside` read it (D3).
- `agent_client.py`: `list_models` in `SERVER_TOOLS`; `ENVIRONMENT_TOOLS`; `environ` in the
  `/mcp/call` body (D2, D5).
- `agent_api.py`: `mcp_call` / `_made` bind the record and the sent environment (D3);
  nothing of it kept or journaled.
- `server/agent_socket.py`: the route takes `environ` (an object of strings, or absent).
- `tmux.py`, `loop.py`: `NoSocket` re-raised in the checks (D7).
- `cli.py`: the lines of `lado ls` and `lado stop` (D6).

**Tech stack:** Python 3.10+ standard library in the front; pytest with the fake agent,
real tmux and a real `lado server` (`--agent-api server`).

**Spec:** `openspec/changes/list-models-on-server/` and
`docs/superpowers/specs/2026-12-08-list-models-on-server-design.md`.

## Global constraints

- No new dependency (ask the lead). No schema step (one needed: ask the lead).
- The default mode's hook or a simple call over 10 % slower than on `main` (median of
  20): stop and ask the human. `list_models` in `server` mode slower than before: a finding
  for the lead.
- A secret's value reaching the disk (a row, a log, the journal, a trace): stop and ask
  the human.
- Live runs over $1 in total: stop and ask the human; check OpenRouter's account balance
  (not the key's limit) before the run.
- No epic numbering, step names or `docs/epics/` links in code, docs, specs or the UI.
- Each negative test is run red before its fix, and the build report says so.
- Tests and manual checks write only under their own temporary folders and use their own
  `LADO_HOME` and `LADO_TMUX_SOCKET`; never the working `lado` socket.

## Task 1. Baseline and the red tests

- Timings on `main` (Linux, LADO's container, median of 20): `list_models` in `server`
  mode, its first call after the supervisor's start; a `list_agents` call and the turn-end
  hook in the default mode.
- Red on `main` (output in the build report, or `xfail(strict=True)` committed first):
  1. the record holds `LADO_AGENT_ENV`, `LADO_ENV_DIR`, `SHELL` after a start
     (`tests/test_runtime.py`);
  2. integration `test_mcp_tool_calls.py`: a `server`-mode session started with its own
     `LADO_ENV_DIR`, the server started with another and another `PATH`: the fake CLI's
     list sees the session's variable and `PATH`;
  3. integration: in `server` mode `list_models` loads no MCP SDK and opens no `lado.db`
     in `lado mcp`;
  4. integration: a session whose record lacks the new keys gets the refusal text;
  5. integration: `lado ls` and `lado stop --all` from another socket (a new file
     `tests/integration/test_session_sockets.py`).

## Task 2. The record (D1)

- `recorded_environment()` adds the keys from `without_launch(os.environ)`.
- Tests: `tests/test_runtime.py`: the keys; `LADO_AGENT_ENV` `shell` when unset; no value of
  an outside folder's file, of LADO's secrets or of a project secret in the record
  (each set to a canary); a UI start records the server's own (`tests/test_runtime*.py`
  where the UI start is covered).

## Task 3. The bound environment (D3, D4)

- `agent_env.acting_for(record, sent, tool)`, `NotRecorded`; `source`, `layers`,
  `from_shell`, `outside` read the bound environment; `runtime.agent_layers` raises the
  `LadoError` of D4 on `NotRecorded`.
- Tests `tests/test_agent_env.py`: shell mode from a record (the shell started with the
  recorded `HOME`, `SHELL`, the base `PATH`; `os.environ` changed meanwhile has no effect);
  the outside folder of the record; inherit with the sent environment and the record's
  `LADO_ENV_DIR` (one in the sent environment ignored); no record → `NotRecorded` naming the
  session and the tool; inherit without a sent environment → `NotRecorded`; nothing bound →
  `os.environ` as before.

## Task 4. The call route (D2, D5)

- `agent_client`: `list_models` in `SERVER_TOOLS`; `ENVIRONMENT_TOOLS`; `mcp_call` sends
  `environ` for them. `agent_socket`: the field's check (an object of strings; anything
  else 400). `agent_api`: `_made` binds `acting_for` inside `session_environment`.
- Tests: `tests/test_agent_client.py` (the body carries `environ` for `list_models` only);
  `tests/test_mcp_stdio.py` (`list_models` relayed, no SDK loaded; the tool the server does
  not run yet is now `finish_worker`); `tests/test_agent_socket.py` (the field's 400; a
  call whose tool raises journals no part of `environ` and writes it to no row; a repeat
  of a `list_models` id runs again).

## Task 5. The tmux checks (D7)

- `has_session`, `window_names`, `pane_pids`, `popup`, `loop.tmux_gone` re-raise
  `NoSocket`.
- Tests: `tests/test_tmux.py`, `tests/test_loop.py`: under `tmux.using(None, "s")` each
  raises `NoSocket`, no tmux run.

## Task 6. `lado ls` and `lado stop` (D6)

- `runtime.on_its_socket`; `session_status`, `stop_session`, `stop_all` under it;
  `cmd_ls` and `_print_stopped` name a socket not the shell's; `cmd_stop --all` drops the
  old line and prints the one about sessions without a recorded socket when it met one.
- Tests: `tests/test_cli.py` (the lines; the old line gone); `tests/test_runtime.py`
  (`stop_all` kills on each session's socket, with the tmux recorder); integration
  `test_session_sockets.py` (task 1, 5) green.

## Task 7. End to end

- `make test-integration` and `make test-integration AGENT_API=server` green;
  `test_worker_model.py`, `test_session_model.py`, `test_mcp_tool_calls.py` in both modes.
- Isolation in `test_mcp_tool_calls.py`: A's `list_models` held by a login shell that
  sleeps; B's `list_agents` and a hook answered within their usual bounds.
- Live: a `server`-mode `list_models` case per CLI in `tests/live/`; `make test-live-local`
  in LADO's container, the four CLIs, with the balance checked first and the cost reported.
- Timings after, as in task 1.
- Regression: `make lint`, `make test`, CI's `ci-ok` green.

## Task 8. Docs and CHANGELOG

- `docs/design/agent-api.md`, `docs/design/agents.md`, `docs/design/modules.md`,
  `docs/cli.md` as the design doc says; CHANGELOG.md, Changed: `lado ls` and `lado stop`
  find a session on the tmux socket it was started on.

## Task 9. The manual checklist

- In the pull request from the start; run word for word on Linux in LADO's container
  before the review. Both modes; the human's Mac (Claude Code) and `lado-check` (Kilo,
  OpenCode): `list_models` gives the default mode's answer; a server started from a shell
  with another `LADO_ENV_DIR` and `PATH`; a session with the record removed gets the
  refusal; `lado ls` and `lado stop --all` from a shell with another socket; `cat
  errors.jsonl` whole. Each command with its own `LADO_HOME` and `LADO_TMUX_SOCKET`.
