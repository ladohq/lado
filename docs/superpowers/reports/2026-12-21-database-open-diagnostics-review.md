# LAD-391 database-open-diagnostics: review report

Pull request #466 `fix/lad-391-database-open-diagnostics` → `main`. Scale: tweak. Head
reviewed: `270d0abe`. A failure to open or make `lado.db` keeps SQLite's exception type
and message and gains notes (PEP 678): SQLite's extended result name and code (or that
this Python does not give it), the step and path with the time a lock was retried, the
`lado.db`/`-wal`/`-shm` files and their sizes, and the processes that have them open
(Linux `/proc`, macOS `lsof`). The notes are built only on a failure; the retry and
timeouts are unchanged (`WAL_RETRY = 10` is a constant only for the test).

## Rounds

1. Local, precision, over `5c9486f1..270d0abe`, checked against the spec and against
   AGENTS.md's principles (no provider leak, no second source of truth, no silent drop:
   the exception is the same, notes are only added): four minor findings. External round
   1 (Claude Code GitHub Action, read `src/lado/state.py` whole; CHANGELOG, docs, tests and
   openspec checked locally): no blocking findings; three new minor ones, two of them the
   same as local ones, and one refuted.

External rounds used: 1 of 1. Result: converged; CI on `270d0abe` green on attempt 2.

## Findings

- Confirmed and fixed: none (no blocker or important finding).
- Declined (all minor):
  - `retried for N s` is also written for a later step (setting the synchronous mode)
    when the switch to WAL was first locked and then succeeded (`_open` keeps
    `locked_at`).
  - The CHANGELOG line says the error "now ends with SQLite's exact cause", which does
    not hold on Python 3.10, where notes are not printed (a limit the design records).
  - Commit `270d0abe` is titled docs and changelog but also carries a cleanup of
    `state.py`; pushed history is not rewritten.
  - A holder's command line is cut to its first 80 characters, so a long venv path can
    hide what the process is.
  - The connection is not closed when the first `PRAGMA user_version` of `_opened`
    fails (as on main before the change).
  - No test where building the notes itself fails (e.g. `Path.stat` raises); the broad
    `except` is covered by the failing holder reader's test.
- Refuted: holders' command lines may leak secrets (the same lines are open to the same
  user in `/proc`/`ps`, the journal is a local 0600 file, telemetry and `lado bug-report`
  carry no text); notes unseen when the failure is in a test's background server (both
  known failures and the new one were in the pytest process, whose log printed the notes).

## Checks

`make lint` green; `pytest -n0 tests/test_state.py -k "sqlite or holder or extended or
no_database"` 8 passed; the developer's `make test` 7513 passed with one flake;
`openspec validate database-open-diagnostics --strict` and the trial archive green. PR CI
run 50805943423: attempt 1 had `ui (3)` red,
`tests/ui/test_layout.py::test_a_strip_icons_tooltip_opens_right_of_it_at_its_level` with
`sqlite3.OperationalError: disk I/O error`, whose new notes named
`SQLITE_IOERR_DELETE_NOENT (5898)`, `failed switching it to WAL`, an empty `lado.db` with
no `-wal`/`-shm`, open in the test's background `lado server`: a race of two processes
switching a fresh database to WAL, not a disk failure, and not caused by this change.
Attempt 2 (failed jobs rerun): all 39 checks green, `ci-ok` green.

## Diagnosis and follow-up

The notes proved the cause of the CI failures: two processes switch a fresh `lado.db` to
WAL at once; LAD-391's "database is locked" is most likely the same race. The fix (switch
a new database to WAL under the existing lock that guards making the database) is
proposed as a separate task; the declined minors can go with it.

## Residual risk

- A failure inside a test's background `lado server` leaves its notes in that server's
  `server.log`/`errors.jsonl`, which a failing test does not print.
- Notes are not printed on Python 3.10.
- The macOS holder reader (`lsof`/`ps`) was not run in review; it runs only on a failure.
- Integration, UI, container and smoke layers not run locally (CI ran them green). Live
  tests not needed: no change to `providers/`, `hooks.py`, `mcp_server.py`, `runtime.py`,
  `agent_env.py` or `tests/live/`.
