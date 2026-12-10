# finish_worker on the server: implementation plan

**Goal:** in `server` mode `finish_worker` (with and without `discard`) runs in `lado
server`, its git on the session's agents' environment resolved from the session's record
(an `inherit` session's sent with the call), its tmux on the session's recorded socket; it
refuses a session without the record before changing anything; a repeat of a call cut or
failed in the server is never made twice and says to check `list_agents`. The default mode
unchanged.

**Architecture:**
- `agent_client.py`: `finish_worker` in `SERVER_TOOLS`, `WHERE_SEEN` (`list_agents`) and
  `ENVIRONMENT_TOOLS` (D1, D3); the text of a 500 for a tool of `WHERE_SEEN` (D5).
- `runtime.py`: `finish_worker` binds its git environment once, eagerly, when
  `agent_env` is bound; `_run_git` with `env=None` reads that binding (D2, D4).
- `agent_env.py`: a way to tell whether a binding is active (for D2), nothing else.
- `agent_api.py`: an exception of `_made` for a started call keeps its failure as the id's
  answer (D5).
- `mcp_stdio.py`: `_server_failed` uses the 500 text of D5.

**Tech stack:** Python 3.10+ standard library in the front; pytest with the fake agent,
real tmux, real git and a real `lado server` (`--agent-api server`).

**Spec:** `openspec/changes/finish-worker-on-server/` and
`docs/superpowers/specs/2026-12-10-finish-worker-on-server-design.md`.

## Global constraints

- No new dependency (ask the lead). No schema step (one needed: ask the lead).
- The default mode's hook or a simple call over 10 % slower than on `main` (median of
  20): stop and ask the human. `finish_worker` in `server` mode slower than in the default
  mode by more than 20 % or more than 1 s: a finding for the lead with the timings.
- A `finish_worker` that can exceed 50 s on a real repository: name it to the lead; build
  no long operations here.
- A secret's value reaching the disk (a row, a log, the journal, a trace): stop and ask
  the human.
- Live runs over $1 in total: stop and ask the human; check OpenRouter's account balance
  (not the key's limit) before the run, and report each run's cost.
- No epic numbering, step names or `docs/epics/` links in code, docs, specs or the UI.
- Each negative test is run red before its fix, and the build report says so.
- Tests and manual checks write only under their own temporary folders and use their own
  `LADO_HOME` and `LADO_TMUX_SOCKET`; never the working `lado` socket.

## Task 1. Baseline and the red tests

- Timings on `main` (Linux, LADO's container, median of 20, `LC_ALL=C`, successful calls
  only): `finish_worker` of a merged worker in both modes; a `list_agents` call and the
  turn-end hook in the default mode.
- Red on `main` (output in the build report, or `xfail(strict=True)` committed first):
  1. integration `test_mcp_tool_calls.py`: in `server` mode a supervisor's `finish_worker`
     leaves its `lado mcp` without the MCP SDK and without `lado.db` opened, and no git or
     tmux process is a child of it;
  2. integration: a `server`-mode session started with a `PATH` holding a `git` wrapper that
     logs each call and then runs the real git, the server started with another `PATH` and
     `HOME`: every git command of the finish is in the wrapper's log, with the session's
     `HOME`;
  3. integration: a repeat of the same call id after the server died between the
     worktree's removal and the answer ends with "LADO server restarted during
     finish_worker; check list_agents before calling it again" and runs no git (the
     server's death made at a point the test controls: a git wrapper that kills the
     server on `branch -D`, or a unit test of `agent_api.mcp_call` with a started row);
  4. unit `tests/test_agent_api*.py` / `tests/test_agent_socket.py`: a started call whose
     `_made` raises keeps the failure answer, and a repeat of its id gets it (X3).

## Task 2. finish_worker on the call route

- `agent_client`: the three lists (D1, D3). Check: `tests/test_agent_client.py` (the body
  of a `finish_worker` call carries `environ`; `cut` texts name `list_agents`),
  `tests/test_mcp_stdio.py` (a `finish_worker` call is relayed, the SDK not loaded).

## Task 3. The git environment of the call

- `runtime.finish_worker` binds the resolved environment when `agent_env` is bound; the
  eager resolve turns `NotRecorded` into the tool's refusal; `_run_git` reads the binding
  (D2, D4). Check: `tests/test_runtime.py`: bound, git gets the resolved environment (a
  fake `subprocess.run` records `env`); unbound, `env` is `None` and no shell starts; a
  record without `LADO_AGENT_ENV` refuses with the text naming `finish_worker` and leaves
  the row; `tests/test_agent_env.py` for the "is bound" helper; the `inherit` record takes
  the sent environment.

## Task 4. The failure of a started call

- `agent_api.mcp_call` keeps the failure answer (D5); `agent_client`'s 500 text for a tool
  of `WHERE_SEEN`; `mcp_stdio._server_failed` uses it. Check: task 1.4 green;
  `tests/test_mcp_stdio.py` (the agent's error of a 500 for `finish_worker` says `check
  list_agents before calling it again`; for `list_agents` it does not); no part of
  `environ` in the journal of a failing `finish_worker` (D3).

## Task 5. End to end

- `tests/integration/test_agents.py`: `test_supervisor_finishes_a_merged_worker` and a
  discard through the tool (`finish_worker` with `discard`, not only `lado finish`) in
  both modes.
- `tests/integration/test_mcp_tool_calls.py`: task 1's cases green; the session's own tmux
  socket (the window closed on it, nothing on the default); the refusal of a session
  without the record (the record's `LADO_AGENT_ENV` removed in `lado.db`; the worker's
  window, worktree, branch and row still there); an `inherit` session's git on the sent
  `PATH`; the isolation case: A's finish held by a `reference-transaction` hook that
  sleeps, B's `list_agents` and a hook event answered within 2× B's baseline and under
  1 s.
- Check: `uv run pytest -m integration -n auto tests/integration/test_agents.py
  tests/integration/test_mcp_tool_calls.py` and the same with `--agent-api server`;
  `make test-integration` and `make test-integration AGENT_API=server` run in CI.

## Task 6. The flaky refusal of a closed window

- At most two hours on `test_a_message_to_a_closed_window_is_refused_with_its_reason`
  (D8): reproduce with repeats (`-n0 --count` or a loop) in `server` mode; fix when the
  cause is in code this change touches, else the findings in the build report.

## Task 7. Live and timings

- `tests/live/`: a `server`-mode case per CLI where the supervisor spawns a worker and
  finishes it with `finish_worker` (next to the `list_models` case). Run with `make
  test-live-local` in LADO's container, all four CLIs, balance checked first, cost
  reported. A case the live suite cannot drive is named with what covers it instead.
- Timings after, as in task 1, on the branch.

## Task 8. Docs

- `docs/design/agent-api.md`: "Not built yet" lists the command tools left (`spawn_worker`,
  `flow_start`, `flow_cancel`, `start_session`) and the run's end in `flow_advance` on the
  server's environment; decision 8's status names `finish_worker`'s git;
  `docs/design/agents.md` and `docs/design/modules.md` where they name what runs in the
  front. Check: read against the code.

## Task 9. Manual checklist

- In the pull request from the start, run word for word on Linux in LADO's container
  before the review (Kilo and OpenCode on `lado-check`), then fixed, then by the human on
  macOS (Claude Code). Both modes each time: a supervisor spawns a worker and finishes it,
  then a second with `discard` (worktree and branch gone, window closed, the default
  mode's answer); a server started from a shell with another `PATH`/`HOME`; `lado server
  stop` in the middle of a `finish_worker` (a slow git hook), three times in a row, idle
  awaited up to 2 minutes, the repeat neither breaking nor doing the work twice; `cat
  errors.jsonl` whole. The checklist follows the standing rules of the pull requests
  before it (own `LADO_HOME` and socket, zsh-safe commands, cleanup of both tmux socket
  folders on macOS, `ps -axEww`).

## Tests per requirement

| Requirement | Layer | Tests |
|---|---|---|
| finish_worker runs in the server on the session's environment | unit, integration, live | tasks 2, 3, 5, 7 |
| A tool call cut by a restart of the server is never made twice (finish and failure) | unit, integration | tasks 1.3, 1.4, 4 |
| A session without the record is refused by a tool that needs its environment | unit, integration | tasks 3, 5 |
| A server-mode front loads no MCP SDK (spawn_worker as the tool not run yet) | integration | the existing case with `spawn_worker` |
| Regression | all | `make lint`, `make test`, the integration files above in both modes, CI's `ci-ok` |
