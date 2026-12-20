# LAD-416 server-stop-own-deadline: review report

Pull request #461 `hotfix/lad-416-server-stop-deadline` → `main`. Scale: hotfix. Head
reviewed: `359b9af5`. The LADO server bounds its own stop: from its first stop signal it
allows itself `SHUTDOWN_LIMIT` (8 s, its planned waits of 5 s plus 3 s); past it, it
writes its threads' stacks to `server.log` and the error journal and ends with exit
status 1. The stoppers (`lado server stop`, `lado update`, `lado uninstall`, the tests)
wait `STOP_TIMEOUT` = `SHUTDOWN_LIMIT` + 4 s = 12 s, derived in `server/run.py`.
LAD-413's test measures the event stream's end, not the whole stop.

## Rounds

1. Local, precision (widened over the forced-end path) over `origin/main..b3caf0f1`,
   checked against the spec: F1. External round 1 (Claude Code GitHub Action, read
   `run.py` and `app.py`): F2-F6.
2. Local, precision over `b3caf0f1..359b9af5`: no new finding.

External rounds used: 1 of 1. Result: converged; CI on `359b9af5` 39/39.

## Findings

- Confirmed, fixed (`359b9af5`):
  - F2 (important): `arm_deadline` took a non-reentrant lock in the signal handler; a
    nested second signal hung on it forever and the timer was never armed. The lock is
    gone, the timer assigned after `start()`; test
    `tests/test_server_run.py::test_a_signal_while_the_deadline_is_armed_does_not_hang`.
  - F1 (minor): `tests/integration/conftest.py` waited for its own server with a 10 s
    literal instead of `server_run.STOP_TIMEOUT` (two more places in
    `test_server_process.py` fixed too).
- Confirmed, declined:
  - F3 (minor): `_overran` can block before `os._exit` on a stderr pipe without a reader
    or a hung file system. Background servers write to the file `server.log`; a blocked
    stderr or file system hangs the server's ordinary paths too.
  - F6 (minor): `on_signal` in `Server.handle_exit` is not guarded; it fails only when no
    thread can be made, and `_serve`'s `finally` still runs the ordered stop.
- Refuted: F4 (`faulthandler` and the GIL: `dump_traceback` writes to the descriptor),
  F5 (a global `_deadline` killing pytest: only `lado server`'s `_serve` arms it).

## Checks

`make lint` green; unit `tests/test_server_run.py tests/test_server.py
tests/test_agent_helpers.py` 225 passed; `-m integration` `test_server_process.py` +
`test_event_stream.py` 26 passed in each mode; `openspec validate --strict` and the trial
archive green; the developer's `make test` 7500 passed, 14 skipped.

## Residual risk

- F3 above.
- A hang after the interpreter froze daemon threads (past `threading._shutdown` and
  atexit) leaves the timer unfired; not checked.
- Task 4.3: the Linux manual check passed; the human's Mac check was still open at the
  merge.
