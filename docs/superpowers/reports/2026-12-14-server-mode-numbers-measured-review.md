# LAD-397 server-mode-numbers-measured: review report

Pull request #446 `feature/lad-397-server-mode-numbers-measured` → `main`. Scale: full,
review depth breadth first. Head reviewed: `f569e840`; `fa39b03a` and `b764fa49` after it
set down the manual runs' numbers in `docs/design/agent-api.md` and `tasks.md` only.
In `server` mode a session started while the server runs no longer gets a false "LADO
server could not be reached": the server loads the MCP SDK before it serves the agents.
The protocol's numbers were measured and all kept, each with its measurement and reason;
the hook table was rechecked on the CLIs' current versions.

## Rounds

1. Local, breadth (spec, tests, silent failures, comments/descriptions, general,
   architecture; types skipped, no new types), `origin/main...df462ce1`: F1-F5.
2. Local, precision, `df462ce1..f569e840` (CHANGELOG, `agent-api.md`, `tasks.md`, the pull
   request's body): F6. External 1 (Claude Code GitHub Action): E1-E4; it read `run.py`,
   both tests, `agent-api.md`, the spec, CHANGELOG and BACKLOG, not `agents.md` nor the
   openspec and superpowers documents; it ran no tests.

External rounds used: 1 of 2. Result: converged.

## Findings

- Fixed in the pull request's checklist: F1 (important): the macOS `hook_waits` step
  printed no times (pytest hides the output of passed tests); now `-rP` and two time lines
  per test expected. F2 (important): the CPU measurement's `awk` ran outside `LC_ALL=C`.
- Fixed in `f569e840`: F3 (important): the decision measurements of `flow_start`, Finish,
  `start_session`, the model check, the retype, the queue's caps were missing; all taken in
  the container and added as a checklist step. F4 (minor): the server's slower start
  (0.2-1.2 s, about 27 MB more) holds in either mode, not only `server`; CHANGELOG,
  `agent-api.md` and the pull request now say so.
- Declined: F5 (the integration test of the new scenario is green on `main` too; the cause
  is guarded by the unit test `tests/test_server_run.py`, red on `main`), F6 (the
  checklist's cleanup globs all match after a full run), E2 (a test's `monkeypatch.delitem`
  can leave `lado.mcp_server` loaded; no test needs it unloaded), E3 (a BACKLOG entry's
  wording, right in its context), E4 (the scenario names four CLIs while tests use the fake
  agent and Kilo; the fix is in the server's start, one path for all CLIs, and the manual
  runs covered Kilo, OpenCode and Claude Code).
- Refuted: E1 (an SDK import error crashing the server's start: `mcp` is a hard
  dependency; a broken install fails anyway, now earlier).
- Loading the SDK in `server` mode only was declined by the human (option A, 2026-12-13).

## Checks

- `make lint`: clean. `make test` (developer): 7331 passed.
- `tests/test_server_run.py`: 28 passed. `test_server_on_demand.py -m integration`:
  1 passed, 9 skipped in the default mode; 9 passed, 1 skipped with `--agent-api server`.
- `openspec validate server-mode-numbers-measured --strict`, the trial archive and
  `openspec validate --specs --strict`: green (100 passed).
- CI on `f569e840`: `ci-ok` pass on run 49152853543's second attempt, after a rerun of a
  flaky test the change does not touch.
- Manual at `b764fa49`: `lado-check` (Kilo 7.8.40, OpenCode 1.19.6) 0 false notices of 40,
  no product defect; the human's macOS (Claude Code 2.1.345) 0 of 23, the other steps as
  expected. OpenRouter cost of the step about $0.04.
- Live not run: no hook number or timeout changed.

## Residual risk

- The 24 h retention across a laptop's night of sleep was not measured; the number kept.
- The server's 10-minute idle was not run.
- `tests/integration/test_mcp_tool_calls.py::test_a_finish_past_its_deadline_says_it_still_runs_and_ends_all_the_same`
  failed in the first attempt of two CI runs of four on the branch (48842088191,
  49152853543), green on rerun: a race of the test (`runtime.close_worker` forgets the agent
  before `tmux.kill_window`). A task of its own.
- Found on the way: a server that dies within 10 s of its start comes back only after the
  throttle (BACKLOG); "answered late" against "unreachable" in the notice (LAD-398).
