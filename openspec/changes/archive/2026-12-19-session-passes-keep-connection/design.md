## Context

`state.connect()` opens a new SQLite connection on every call (`_open`: connect,
`foreign_keys`, `journal_mode = WAL`, `synchronous`), checks `user_version` and closes it at
the end; inside `state.transaction()` the thread's ambient connection is reused. The first
statement of a new connection makes SQLite read and parse the schema; `lado.db` has 23
tables, 39 triggers (the change journal of the UI's feed) and 21 indexes, so that statement
dominates. A pass (`loop.passes`) calls `why` (`state.get_session`), `check_windows`,
`check_starts`, `check_turns` (each `state.list_agents`), and `sweep` (`list_agents`, then per
agent `state.sweep`, `take_resume`, `take_pending`): about eight connections a pass for a
session of one agent, more per agent. Measured in LADO's container: 3.6 ms of CPU a pass,
0.34 ms with one connection reused, 0.67 s a minute for a server with five sessions against
2.26 to 4.47 on `main`. The keeper's look (`Keeper.look`, every second) opens one more.

## Decisions

### D1. A kept connection, scoped by a context manager of `state`

`state.kept_connection()` (the name is the developer's) is a context manager: within it,
`connect()` in this thread outside a `transaction()` hands out one connection, opened at
its first use and closed when the block ends. Outside it nothing changes: every other
caller, thread and process opens its own as today. Why scoped and not a thread-local cache
for all: the request threads of the UI and the Agent API stay as they are (option D of the
proposal, out of scope), and the connection's life is visible in the code that owns it.

### D2. Its callers: `loop.passes` and `Keeper.run`

`passes` wraps its loop in it, so the server's thread of a session and `lado loop` both keep
one connection for their whole run; `Keeper.run` wraps its looks. `housekeeping` (every 10
minutes) and the watch of the socket and the queues (no `state` call at rest) do not.

### D3. Between two calls: no transaction, no read snapshot

When a `connect()` block ends on the kept connection, a transaction still open is rolled
back (as closing did), and nothing may keep a statement unfinished: every `state` function
reads its rows whole (`fetchall`/`fetchone` with the cursor released) before it returns.
An open read statement would hold a snapshot, block checkpoints and let the write-ahead
log grow. The unit test checks it from outside: a second connection's `PRAGMA
wal_checkpoint(TRUNCATE)` between two passes reports no busy.

### D4. The schema checked on every use, as today

Each `connect()` on the kept connection still reads `PRAGMA user_version` and raises
`SchemaError` on another schema, so the passes end on it as before (`loop.passes`). SQLite
re-reads the schema by itself when another connection changed it (its schema cookie).

### D5. A replaced or deleted `lado.db`

On each use the kept connection compares the identity of `lado.db` (`st_dev`, `st_ino` of
the path, the database path itself too) with the one it opened; a different file, or none,
closes it, and the call opens as today: under `home_not_made` a gone file is the
`sqlite3.OperationalError` the passes already end on (`home_gone`), elsewhere a new one.
So no write goes through a deleted file, and `lado uninstall` with a server running stays
as it is.

### D6. What is not changed

The interval (2 s), the keeper's look (1 s), the order and the content of the checks, the
sweep's delays and the window check stay as they are, so the delivery's latency and every
notice keep their timing. No `state` function's signature changes.

### D7. Test layers

- **Unit, the regression** (`tests/test_loop.py` or a new `tests/test_state_kept.py`): run
  `loop.passes` for 20 passes of a session of one idle agent (tmux replaced by the
  recorder, the interval tiny, `stop` set after the 20th), counting `state._open`; at most
  one. Red on `main` first (about eight a pass): the command and the output in the build
  report and the pull request, or a commit with `xfail(strict=True)` first.
- **Unit, the rules**, with real SQLite files and a second connection: another
  connection's write seen by the next call; a checkpoint `TRUNCATE` not busy between calls
  (D3); a transaction left open by a raising block rolled back (D3); `lado.db` deleted and
  made again → a new connection to the new file (D5); deleted under `home_not_made` →
  `OperationalError`, nothing made (D5); `user_version` changed by another connection →
  `SchemaError` (D4); the connection closed when the block ends; another thread inside the
  block gets its own connections.
- **Unit, the keeper**: one connection over several looks.
- **Integration**: no new test. The connection's life is inside one process; what crosses
  processes (another process's writes, a migration, a deleted home) is SQLite's file
  behaviour, which the unit tests exercise with real files. The regression is the existing
  integration suite in both modes (`make test-integration` and `make test-integration
  AGENT_API=server`), with the isolation test (a hung session A does not slow B) green.
- **Live**: none. Nothing between LADO and an agent CLI changes (no hook, `lado mcp` or
  typing path); the lead decides.
- **No test of CPU seconds on CI**: too noisy on shared runners; the connection count is
  the stable proxy of the cause.

### D8. The measurement

The CPU at rest by the method of the earlier measurement (0, 1 and 5 sessions, the median
of 20 windows of 15 s, the passes at their production interval, the server's CPU by its pid
from `server.json` in a way true on Linux and macOS, `LC_ALL=C`), first `main`, then the
branch, on the same machine and disk: the developer in LADO's container, the lead on the
slower Linux machine (Kilo, OpenCode), the human on the Mac (Claude Code, `--model
haiku`). The bar (the human's decision at the design gate): with five sessions at most
3.05 s a minute (2.44 plus 25 %) on each machine, and at most half of `main`'s figure on
the same machine; a machine that meets one of the two and not the other stops the step for
the human. The figures go into the pull request and docs/design/agent-api.md ("The
numbers, measured"), replacing the server's CPU at rest there.

### D9. Version and CHANGELOG

A patch: a fix, no tool, command, field or schema. One `### Fixed` line under `## 0.52.0
(unreleased)`: LADO's server, and each session's background loop, use several times less
CPU at rest.

## Risks / Trade-offs

- A `state` function that leaves a cursor unfinished would hold a read snapshot on the kept
  connection (D3); the checkpoint test catches it for the functions a pass calls, and the
  developer reads the ones the passes use.
- A long-lived connection holds `lado.db`'s file open: an `rm` of LADO_HOME keeps the file's
  space until the passes end at their next check of `home_gone` (2 s), as a running server's
  feed does already.
- The measurement on the Mac depends on the human's time; the Linux run comes first and
  the checklist is fixed before the Mac.
