Task: LAD-391

## Why

A fresh `lado.db` sometimes cannot be opened at its first use when several processes
reach it, and the error says too little to find out why:

- LAD-391: `tests/integration/test_mcp_start.py::test_the_housekeeping_is_the_server_s_with_no_sdk_and_no_cache[handshake]`
  (server mode, PR #440, run 48732139622, "integration (3.13, server, 3)"):
  `sqlite3.OperationalError: database is locked` from `state._open`'s
  `PRAGMA journal_mode = WAL`, after the 10 s of retries that LAD-299 gave it.
- CI run 50658302473 attempt 1, smoke ubuntu kilo, Python 3.13,
  `tests/smoke/test_smoke.py::test_each_cli_lists_and_calls_lado_s_tools_in_server_mode[kilo]`:
  `sqlite3.OperationalError: disk I/O error` at the same `PRAGMA journal_mode = WAL`,
  reached from `model_settings.add_server` in the test's setup; not retried at all.

Both green on rerun. The cause is not known: SQLite's message names only the primary
result code (SQLITE_BUSY, SQLITE_IOERR), which does not tell a lock held by another
process from a lock inside the same one (SQLITE_LOCKED), nor a failing `-shm` (its
mapping, its size, its lock) from a failing write of the runner's disk. Python 3.11+
gives the extended code on the exception (`sqlite_errorcode`, `sqlite_errorname`), and
LADO throws it away. Which process holds the database is not knowable from SQLite, but
the system can tell which processes have the file open.

Options weighed:

- A (taken): diagnostics first. A failure to open or make `lado.db` keeps its type and
  message and gains notes: SQLite's extended code, the step that failed, how long a lock
  was retried, the database files as they are, and the processes that have them open.
  Long-term cost: one helper in `state.py`, run only on a failure; the next failure names
  its cause, and the fix is then made against evidence.
- B: retry longer, or retry "disk I/O error" too. Rejected: a blind retry hides the cause
  and may turn a real disk failure into a slow one; the evidence does not prove that a
  longer wait would help (LAD-391 already waited 10 s).
- C: a new error type (a `LadoError` with its own text) instead of notes. Rejected: the
  callers tell a lock by the exception (`sqlite3.Error`, `sqlite3.OperationalError`) and
  `loop.is_locked` by its exact message `database is locked`; a new type or text would
  change how the session loop, the Agent API and the UI server handle a locked database.

## What Changes

- `state`: when opening `lado.db` or making its tables fails with a `sqlite3.Error`
  (the connect, the pragmas, the switch to WAL, the schema version's read, the tables),
  the exception is re-raised unchanged in type and message with notes (PEP 678) that say:
  - SQLite's extended result name and code (e.g. `SQLITE_IOERR_SHMMAP (4874)`), or that
    this Python does not give it (Python 3.10);
  - the step that failed and the database's path, and for a lock the time it was retried;
  - the `lado.db`, `lado.db-wal` and `lado.db-shm` files: missing or their size;
  - the processes that have one of those files open, each by its pid and its command line
    cut short, this process marked: read from `/proc` on Linux, from `lsof` on macOS;
    elsewhere, or when the system does not tell, the note says so.
- Nothing else changes: no retry, no timeout, no new file; the notes are built only when
  the open fails.
- Tests: unit tests, red first (design D6).
- Docs: `docs/design/modules.md` (`state.py`'s line on opening `lado.db`), CHANGELOG.md
  (Changed).

What the user sees: the rare error "database is locked" or "disk I/O error" when LADO
opens its database now ends with a few lines that say SQLite's exact cause, which files
there are and which programs have the database open; the error journal keeps the same
lines in its traceback. Nothing changes when the database opens.

## Scope

- `src/lado/state.py` (`_open`, `_opened` and a helper for the notes).
- Tests: `tests/test_state.py`, `tests/test_loop.py`.
- Docs: `docs/design/modules.md`, CHANGELOG.md.

## Out of scope

- A fix of the lock or of the I/O error: not proven yet; the next failure's notes decide
  it, as a step of this task or a new task, with the human.
- Longer timeouts or a retry of "disk I/O error" (option B): blind without the cause.
- LAD-407 (`lado.db` grows after the server's start): a test's wait, its own task.
- Notes on later writes (after `lado.db` is open and made): the evidence is all in the
  open; other writes already go through the session loop's and the Agent API's handling
  of a lock.
- The notes in a Python 3.10 traceback: Python 3.10 neither gives SQLite's extended code
  nor prints notes; the notes are still set on the exception there, and the CI cells on
  Python 3.13 carry the diagnosis.
- Windows: LADO does not run there natively.

## Impact

- Version: patch (diagnostics of a fix; no CLI, MCP tool or schema change).
- Providers: none; `state.py` is provider-neutral.
- Live tests: not needed.
- Usage telemetry: unchanged; an error event never carries a text, and notes are text.
- Specs: `error-journal` gains a requirement.
