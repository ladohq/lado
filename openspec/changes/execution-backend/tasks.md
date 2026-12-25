## 0. Baseline and the red tests

- [ ] 0.1 `main`'s three integration runs of the day noted (the longest shard each), and
  the UI terminal's open and a delivery timed on Linux, median of 15 (D10). Check: the run
  ids, times and medians in the build report.
  Open: `main`'s runs noted (51748960584, 51622934063, 51620730845: the longest shard
  `integration (3.10, 1)` 506, 525, 518 s); the end-to-end timings on Linux and the Mac
  go with the manual check (`lado-check` and the human's Mac), alternated with `main`.
- [x] 0.2 The four other-socket tests of `tests/integration/test_session_sockets.py`
  (composer, answer, terminal open and close, stop removes the viewers) written and run red
  on `main`'s code, committed with `xfail(strict=True)` (plan Task 0). Check: their red
  output in the build report.

## 1. The module (D1-D6)

- [x] 1.1 `src/lado/execution.py`: `ExecutionBackend`, `LocalBackend`, `Viewer`,
  `Unsupported`, `for_session`, `local`, the host functions, the neutral re-exports.
  Check: `tests/test_execution.py` (socket per verb, another thread, no recorded socket,
  a missing tmux, a backend missing a verb, popup refused by name).
- [x] 1.2 The grep-style test with the doctor's allow-list (D9). Check:
  `tests/test_execution_imports.py`, green at 3.3.

## 2. The callers (D7, D8, D11)

- [x] 2.1 `runtime.py` through the module; the eight `runtime.tmux` references of the
  tests become `tmux`. Check: `make test`.
- [x] 2.2 `terminal.py`, `logins.py`, `uninstall.py`, the server's start: the terminal
  keeps its backend, viewers closed on their session's socket. Check: `make test`
  (`tests/test_terminal.py` gains `close_viewers(None)` over two sockets); the terminal and
  stop tests of 0.2 turn green (xfail removed).
- [x] 2.3 `runs.py` (the popup and its refusal), `cli.py`, `loop.py`, `agent_api.py`,
  `agent_env.py`, `providers/base.py`, `self_update.py`, `mcp_server.py`, `server/run.py`,
  `server/feed.py`, `server/app.py`. Check: `tests/test_runs.py` (a backend without popup:
  the gate open, one journal line); the composer and answer tests of 0.2 green.

## 3. Docs and checks (D10, D12)

- [x] 3.1 `docs/design/agents.md`, `docs/design/modules.md`, AGENTS.md (200 lines),
  BACKLOG's entry removed, CHANGELOG `### Fixed`. Check: `uv run pytest -n0
  tests/test_agents_md.py`.
- [x] 3.2 `make lint`, `make test`, `uv run pytest -m integration -n auto
  tests/integration/test_session_sockets.py`; CI green (unit, integration, UI, smoke).
- [x] 3.3 The grep-style test green; the non-test lines added counted (past ~600: ask the
  human).
- [ ] 3.4 Measured: the terminal's open and a delivery on the branch against `main`
  (Linux; the Mac's in its manual check), the longest integration shard of three CI runs
  against `main`'s. Check: numbers in the build report within +20 % and +5 %.
  The shard: the pull request's runs 51769376747, 51770656200, 51772288966, the longest
  shard 488, 509, 498 s (median 498 s) against `main`'s 518 s: within +5 %.
  Open: the end-to-end timings on `lado-check` and the Mac (the manual check's step 11).
- [ ] 3.5 The manual check in the pull request's description from the start, Linux first,
  then the Mac (plan Task 6). Check: both reports handed back.
  Open: the checklist is in the pull request; the runs are the checker agent's and the
  human's.
