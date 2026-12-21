# LAD-424 server-start-lock-check: review report

Pull request #469 `hotfix/lad-424-ui-move-lock-check` → `main`. Scale: hotfix. Head
reviewed: `ae57f52f`. A forced server start (`lado ui`, including its move of a running
server, `lado start`, `lado attach`) waits up to `FORCED_WAIT` (0.5 s) for the server's
lock to be free before it takes the lock as held by a server starting, so a hook's
momentary check of the lock no longer makes `lado ui --host`/`--port` start nothing and
lose the move to a hook's start on the old address. A client's start (a hook, `lado mcp`)
keeps its one try. `loop.ensure` and `cmd_attach` ask `server_run.running()` first, so a
running server costs no wait.

## Rounds

1. Local, precision, over `origin/main...22eceeea`: a forced start against a running
   server waited the whole `FORCED_WAIT`, so `lado attach` took 0.5 s longer each time
   (important); the client's one-try test leaned on a 50 ms timer and a 40 ms bound
   (minor). Both sent to the developer.
2. Local, precision, over `22eceeea..ae57f52f`: no new findings; `running()` holds the
   lock only for a moment, and a forced start after it outlasts that.
   External round 1 (Claude Code GitHub Action, read `server_start.py`, `cli.py`,
   `loop.py`, `server/run.py` and the tests; not CHANGELOG.md, the docs and openspec
   files, read locally): no blocker, three minor remarks.

External rounds used: 1 of 1. Result: converged; CI on `ae57f52f` green (`ci-ok`).

## Findings

- Confirmed and fixed: `lado attach` waited 0.5 s with a server running (fixed in
  `ae57f52f`: `loop.ensure` and `cmd_attach` check `server_run.running()` first, with
  tests); the timing-dependent client test (the lock now held for the whole call, bound
  `FORCED_WAIT/2`).
- Declined, minor: while a server is starting (lock held, no `server.json` yet) or while
  `lado update` keeps it down, `running()` returns None and `lado attach` waits 0.5 s
  and then starts nothing; rare, bounded, same outcome as before.
- Refuted: `loop.ensure`'s docstring line too long (99 characters at `line-length =
  100`, lint green); the import inside `cmd_attach`'s branch (matches the lazy imports
  around it).

## Checks

`make lint` green; `tests/test_server_start.py tests/test_loop.py tests/test_cli.py`
342 passed; `test_server_stop_sessions.py` + `test_server_on_demand.py` (`-m
integration`) 17 passed, 2 skipped; `openspec validate server-start-lock-check --strict`
valid. By the developer's report: `make test` 7521 passed, 14 skipped; trial archive 101
passed. PR CI run 50836079891 green after one rerun of `integration (3.10, inprocess, 2)`:
a setup error of `tests/integration/test_server_process.py::test_an_agent_the_server_started_keeps_the_users_umask`
(the server lost its 0.1 s lock wait, "a LADO server already runs"), unrelated to the
diff; passed on rerun.

## Residual risk

- The race itself reproduces only with live processes and not deterministically; the
  unit tests with real `flock` and the task's integration test cover it.
- Full `make test-integration`, UI, smoke and container tests not run locally; CI ran
  them green.
