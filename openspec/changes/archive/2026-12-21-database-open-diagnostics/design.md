## Context

`state._opened` opens `lado.db` through `state._open` (connect, `PRAGMA foreign_keys`,
`PRAGMA journal_mode = WAL` retried up to 10 s on "locked", `PRAGMA synchronous`) and,
when the schema version differs, opens it again under `_making` and runs the schema. Two
CI failures (proposal) ended inside `_open` with SQLite's primary message only. Callers
tell a lock by the exception's type and, in `loop.is_locked`, by its exact message.

## Decisions

### D1. Notes on the same exception, not a new type

On any `sqlite3.Error` inside `_opened` (both `_open` calls and the schema's making), the
exception gets notes and is re-raised as it is (`raise` inside the handler), so its type,
message, cause and traceback stay; `loop.is_locked`, the Agent API's and the UI server's
handling and `telemetry` see what they saw before. Notes are PEP 678: `exc.add_note` on
Python 3.11+; on 3.10 the list `exc.__notes__` is set by hand (nothing prints it there, but
it is the same data for anything that reads it). Python 3.11+ prints notes in a traceback,
pytest shows them, and `telemetry._journal` keeps them in the line's `traceback`
(`traceback.format_exception`). The error event of the usage telemetry carries no text
(`error_lines.scrub`), so no note leaves the machine.

### D2. What the notes say

At most four lines, each starting `lado.db:` so they read as one block:

1. `lado.db: SQLite SQLITE_IOERR_SHMMAP (4874)` from `exc.sqlite_errorname` and
   `exc.sqlite_errorcode`; when the exception has neither (Python 3.10, or an exception
   SQLite did not raise), `lado.db: SQLite's extended code is not given by Python X.Y`.
2. The step and the path: `lado.db: failed opening <path>` / `switching it to WAL` (with
   `, retried for N.N s` when the "locked" retry ran) / `reading its schema version` /
   `making its tables`. The step is set by the code around each statement, not guessed from
   the message.
3. The files: `lado.db: files lado.db 0 bytes, lado.db-wal missing, lado.db-shm 32768 bytes`
   (an `OSError` of a stat is written as its strerror).
4. The holders (D3): `lado.db: open in pid 4242 (this process) python -m lado server; pid
   4300 lado mcp` or `lado.db: open in no other process` or
   `lado.db: which processes have it open is not known here`.

Each command line is cut to 80 characters and the list to 8 processes, so a note stays one
readable line. Building the notes never raises: any failure of a part writes `unknown` in
that part, so the original error always comes through.

### D3. Who has the database open, read only on a failure

SQLite cannot say who holds a lock; a process that holds one must have the file open, so
the note lists the processes that have `lado.db`, `-wal` or `-shm` open:

- Linux: walk `/proc/<pid>/fd/*` and compare `os.readlink` with the three paths (both as
  given and resolved); processes whose `fd` cannot be read (another user's) are skipped;
  the command line from `/proc/<pid>/cmdline`.
- macOS: `lsof -t -- <files that exist>` with a 5 s timeout, then `ps -o command= -p
  <pids>` for the command lines.
- Elsewhere, or when the tool is missing or fails: the "not known here" line.

It runs only inside the error handler: the open's cost when it succeeds is unchanged. Option
not taken: a record in `LADO_HOME` of which LADO process made `lado.db` and when; it would
write a file on every first open to answer a question the process list answers better, and
add a path that `lado uninstall`, the backup of `lado update` and the tests' isolation must
know about.

### D4. The retry stays as it is

`_open`'s 10 s retry of "locked" and the connection's `timeout=10` stay. The retry's length
becomes a module constant (`WAL_RETRY = 10`) only so that a test can shorten it; the value
does not change. "disk I/O error" is still not retried (proposal, option B).

### D5. Where it lives

A private helper in `state.py` (e.g. `_noted(exc, step, path, retried)`) and a small holder
reader beside it; no new module: only `state` opens `lado.db` for writing. The read-only
opens elsewhere (`doctor`, `self_update`, `schema_refusal`'s file check) keep their own
handling; they are not where the failures happened.

### D6. Tests: unit, red first

In `tests/test_state.py`, with the real SQLite and the test's own `LADO_HOME`, no mocks of
SQLite:

- a `lado.db` of garbage bytes: `state.connect()` raises `sqlite3.DatabaseError` with the
  message `file is not a database`; its `__notes__` name `SQLITE_NOTADB (26)` (3.11+), the
  step and `lado.db` with its size;
- a lock: an empty `lado.db` held by another connection of the test (`BEGIN EXCLUSIVE` in
  rollback mode), `WAL_RETRY` monkeypatched to a fraction of a second: `state.connect()`
  raises `sqlite3.OperationalError("database is locked")`, notes name `SQLITE_BUSY` (3.11+),
  `switching it to WAL`, `retried for`, and on Linux and macOS this test's pid marked
  `(this process)`; `loop.is_locked` of that exception is true (`tests/test_loop.py` or the
  same test);
- Python 3.10's line: the helper on an exception without `sqlite_errorname` (a
  `sqlite3.OperationalError` made in the test) writes "not given by Python";
- a failing holder reader (monkeypatched to raise) still leaves the original exception
  with an `unknown` part;
- a successful open reads no holders (the reader monkeypatched to fail the test).

Each is red on `main`'s code (no notes). Unit is the lowest layer: the behaviour is one
process's exception text; the holders of another process are read by the same code, so no
integration test is needed.
