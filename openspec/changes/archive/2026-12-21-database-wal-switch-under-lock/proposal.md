Task: LAD-423

## Why

The first open of a fresh `lado.db` races between two processes. LAD-391's notes caught it
in CI run 50805943423 (ui (3), Python 3.13,
`tests/ui/test_layout.py::test_a_strip_icons_tooltip_opens_right_of_it_at_its_level`):

```
sqlite3.OperationalError: disk I/O error
lado.db: SQLite SQLITE_IOERR_DELETE_NOENT (5898)
lado.db: failed switching it to WAL (.../lado-home/lado.db)
lado.db: files lado.db 0 bytes, lado.db-wal missing, lado.db-shm missing
lado.db: open in pid 9941 ...   (the test's background lado server)
```

Symptom: a LADO command, or LADO's server, fails at its first use of a new `LADO_HOME`
with "disk I/O error" (or "database is locked", LAD-391) when another LADO process opens
the database at the same moment. For a user: the first start of LADO, where the UI server
and a command open the new database together. Green on rerun.

Cause (from the code): `state._opened` makes a new `lado.db` under `_making` (an exclusive
flock on `LADO_HOME`), and `_open` first creates the file empty (0 bytes) and then switches
it to WAL. A second process that comes meanwhile finds `lado.db` there and calls `_open`
**outside** the lock (the fast path, meant for a database that is already made), so it runs
`PRAGMA journal_mode = WAL` at the same moment as the maker. Changing the journal mode
deletes the rollback journal of the old mode; the other process has just deleted it, and
SQLite reports `SQLITE_IOERR_DELETE_NOENT`. When the two meet a moment apart, one of them
gets "locked" instead, which `_open` retries for up to 10 s; LAD-391's "database is locked"
after those 10 s is almost certainly the same race. `migrate()`, which `lado start` runs,
also calls `_open` outside the lock on any existing `lado.db`, so it can be the second
process too.

Options weighed:

- A (taken): only a process that holds `_making` switches `lado.db` to WAL. The fast path
  and `migrate()` open without switching and take the database as made only when it is
  already in WAL at this LADO's schema; anything else goes on under the lock, where the
  switch happens. Long-term cost: one flag of `_open` and one extra read on the fast path
  (`PRAGMA journal_mode`, no write); one rule in one place, so a future caller of `_open`
  that switches must hold the lock or say so.
- B: take `_making` on every open. Rejected: every connection of every process (hooks,
  tools, the session loop, the server's requests) would queue on one flock, and one slow
  holder would stall them all, to protect a moment that happens once per `LADO_HOME`.
- C: retry "disk I/O error" like "locked". Rejected by the task: a blind retry hides the
  cause and turns a real disk failure into a slow one.
- D: make the database under a temporary name, switch it and make its tables there, then
  rename it into place. Rejected: a WAL database's `-wal` and `-shm` go by its name, so the
  rename needs a closed, checkpointed database; a larger change than the race needs.

## What Changes

- `state._open` switches `lado.db` to WAL only when its caller holds `_making`; without
  the lock it opens the database as it is and reads its journal mode.
- `state._opened`: the fast path takes the connection only when `lado.db` is in WAL and at
  this LADO's schema; otherwise it closes it and opens again under `_making` (switch,
  tables), as a new database does now.
- `state.migrate()`: opens without switching (a database to migrate was made in WAL by an
  older LADO; a new empty one has version 0, which nothing migrates).
- The small leftovers of LAD-391's review:
  - the time a lock was retried is said only in the note of the switch to WAL, not of a
    later step that failed after the switch (ledger L1);
  - a holder's command line keeps what tells the process: each word that is an absolute
    path is shortened to its last part, and the line is cut at 160 characters with `…`
    (L4: `command[:80]` showed only the path of the venv's python);
  - a connection that `_opened` holds when reading the schema version or making the tables
    fails is closed before the error goes on (E3);
  - CHANGELOG.md's 0.52.0 line on the notes says they show on Python 3.11 and later (L2).
- Tests: red first (design D5).
- Docs: `docs/design/modules.md` (`state.py`'s entry), CHANGELOG.md (Fixed).

What the user sees: the first start of LADO no longer fails now and then with "disk I/O
error" or "database is locked" when two LADO programs open the new database together;
nothing else changes.

## Scope

- `src/lado/state.py` (`_open`, `_opened`, `migrate`, `_noted`).
- Tests: `tests/test_state.py`, `tests/integration/test_state_first_open.py` (new).
- Docs: `docs/design/modules.md`, CHANGELOG.md.

## Out of scope

- Retrying "disk I/O error" (option C): blind; with the race gone, such an error is a real
  one and must show.
- Changing `WAL_RETRY` or the busy timeout: the "locked" retry stays for a reader that holds
  a new database for a moment (a fast path reading its journal mode while the maker
  switches it); it is not the race's cure.
- LAD-391 review's leftovers L3 (a commit's name, pushed history) and E5 (a test of a
  failing `stat` in the notes): the first is history, the second is covered by the broad
  `except` and its test.
- The notes printed on Python 3.10: Python's limit; only the CHANGELOG's wording changes.
- Windows: LADO does not run there natively; `fcntl.flock` is POSIX already.

## Impact

- Version: patch (a fix; no CLI, MCP tool or schema change). It goes under
  `## 0.52.0 (unreleased)`, before the 0.52.0 RC.
- Providers: none; `state.py` is provider-neutral, so it holds for every CLI.
- Live tests: not needed.
- Specs: `lado-folder` gains a requirement (one process at a time makes `lado.db` and
  switches it to WAL).
