## Context

`state._opened` (proposal, Cause) has a fast path for a made database and a slow path under
`_making` (an exclusive `fcntl.flock` on `LADO_HOME`, released when its descriptor closes).
`_open` creates a missing `lado.db` empty and 600, then runs `PRAGMA foreign_keys`, the
switch to WAL (retried on "locked" for `WAL_RETRY` s) and `PRAGMA synchronous = NORMAL`.
WAL mode is stored in the database file, so a database switched once stays in WAL for every
later connection; the switch matters only for a new database. Callers: `_opened` twice and
`migrate()`.

## Decisions

### D1. `_open(wal=...)`: the switch only under the lock

`_open` gets a keyword `wal: bool`. With `wal=True` it switches as now, retry included;
callers pass it only inside `_making`. With `wal=False` it runs no `PRAGMA journal_mode =
WAL`; it reads `PRAGMA journal_mode` (step `reading its journal mode`) and gives the mode
with the connection, so the caller decides. The docstring says that `wal=True` needs
`_making`. No caller outside `state.py` exists; none is added.

### D2. The fast path takes only a made database

`_opened`'s fast path: `_open(wal=False)`; the connection is used when the journal mode is
`wal` and `user_version` is `SCHEMA_VERSION`. Otherwise it closes it and takes the slow
path, now `_open(wal=True)` under `_making`, unchanged besides. A second process that comes
while the maker holds the lock waits on the flock and then finds the database in WAL and
made, so it switches nothing (the switch of a WAL database to WAL is a no-op that deletes
no journal). Reading the journal mode of a 0-byte file needs no write and deletes nothing;
when the reader holds it at the moment the maker switches, the maker gets "locked" and its
existing retry covers it.

### D3. `migrate()` opens without switching

`migrate()` runs `_open(wal=False)` and ignores the mode: an older schema was made in WAL by
an older LADO (every LADO made it so), and a new empty database has `user_version` 0, which
is not in `MIGRATIONS`, so it returns None without a write. It thus never races a maker.

### D4. The review's leftovers

- `retried` is passed to `_noted` only when the failing step is the switch to WAL (L1).
- A holder's command (`_noted`): each whitespace-separated word that is an absolute path
  becomes its last part (`/home/runner/.../.venv/bin/python` → `python`), then the line is
  cut at 160 characters, ending `…` when cut (L4). Shared by Linux and macOS (one helper),
  so both show the same form.
- `_opened` closes the connection it holds when a `sqlite3.Error` (or `SchemaError`, as
  now) leaves it, in both paths (E3); the notes stay as they are.
- CHANGELOG.md's 0.52.0 line "When LADO cannot open its database, the error says why"
  gains "(on Python 3.11 and later)" or equal words (L2).

### D5. Tests, red first

- Unit, `tests/test_state.py`: **every switch to WAL runs under `_making`**. A 0-byte
  `lado.db` exists (as a maker leaves it before the switch); `sqlite3.connect` in `state`
  is wrapped so each connection records its statements with a trace callback, and
  `_making` is wrapped to mark when it is held; after `state.connect()` and after
  `state.migrate()` on that file, every `PRAGMA journal_mode = WAL` was run while the lock
  was held. Red on `main` (the fast path switches outside it). Deterministic: no timing.
- Integration, `tests/integration/test_state_first_open.py` (marker `integration`, real
  processes and SQLite, no agent): **a second process waits for the maker**. The test
  makes `LADO_HOME` with a 0-byte `lado.db` and holds an exclusive flock on `LADO_HOME`
  (as a maker does); it starts `python -c` that runs `state.connect()` with that
  `LADO_HOME`; after 1 s that process still runs and `lado.db` is still 0 bytes (not
  switched); the test releases the lock; the process ends with exit 0 and `lado.db` is in
  WAL at `SCHEMA_VERSION`. Red on `main` (the child switches and ends at once). The 1 s
  only shows the red; the fixed code never switches while the lock is held, so the test
  cannot fail by load. A plain stress of many processes opening a new `LADO_HOME` at once
  was tried by the analyst (12 processes × 300 rounds on Linux) and did not reproduce the
  race, so it is not the red test.
- Unit: the retried time only on the WAL step (a forced failure of `PRAGMA synchronous`
  after a "locked" retry carries no `retried for`); a holder's long command with absolute
  paths is shortened and cut; the connection is closed when the schema read fails (a
  wrapped connection records its close).
- Existing tests change only where the step's name moves: a garbage `lado.db` now fails at
  `reading its journal mode` (the fast path's first read) instead of `switching it to WAL`;
  the held-lock test keeps its step (the fast path reads under a RESERVED lock, then the
  slow path's switch is "locked" and retried).

## Risks

- The fast path reads one more pragma per new connection: a read of the header page,
  negligible next to the open.
- A database left in rollback mode by an outside tool now takes the slow path once and is
  switched there, as before but under the lock.
