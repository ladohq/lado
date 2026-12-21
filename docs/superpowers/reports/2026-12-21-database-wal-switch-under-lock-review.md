# LAD-423 database-wal-switch-under-lock: review report

Pull request #470 `hotfix/lad-423-wal-switch-under-lock` → `main`. Scale: hotfix. Head
reviewed: `d1388427`. Only a process that holds `_making` (the flock on `LADO_HOME`)
switches a new `lado.db` to WAL; the fast path of `_opened` takes a database only when it
is in WAL at `SCHEMA_VERSION`, else it goes on under the lock; `migrate()` opens without
switching. LAD-391 review leftovers: the retried time is said only for the WAL step, a
holder's command shows absolute-path words by their last part and is cut at 160
characters, `_opened` closes its connection on a failure, and the 0.52.0 notes line says
Python 3.11 and later.

## Rounds

1. Local, precision widened over `state.py`'s open path (every LADO process goes through
   it), over `b8706932..d1388427`, checked against the spec: F1, F2 (minor).
   External round 1 (Claude Code GitHub Action, read `src/lado/state.py`; not CHANGELOG,
   docs, openspec or tests, checked locally): E1 (refuted), E2 (minor).

External rounds used: 1 of 1. Result: converged; CI on `d1388427` green (`ci-ok`, 39 of
39).

## Findings

- F1 (minor, declined): `test_the_retried_time_is_said_only_for_the_switch_to_wal` never
  spends its forced "locked" failure of the WAL switch: `PRAGMA synchronous` now runs in
  `_open`, before `_to_wal`, and fails first, so the test does not exercise its scenario.
  The behaviour holds by construction: only `_to_wal` passes `retried` to `_noted`. A cheap
  fix if touched again: fail `user_version` on the slow path after `_to_wal`.
- F2 (minor, declined): the archived `design.md` (D1-D3, D5), `proposal.md` (What Changes)
  and `tasks.md` 2.1 describe the first plan, `_open(wal=...)` reading the mode inside
  `_open`; the code has a separate `_to_wal()`, reads the mode in `_opened`, and a garbage
  file fails at `setting its synchronous mode`, not `reading its journal mode`. The spec's
  requirement holds; the deviation is named in the build report and the pull request.
- E2 (minor, declined): the holder command's shortening leaves a path inside a word like
  `--opt=/abs/path`; design D4 names whole-word paths only, and the 160-character cut
  bounds the line.
- E1 (refuted, not run): `_to_wal` does not check the mode `PRAGMA journal_mode = WAL`
  returns. On the unix VFS a file system that cannot map `-shm` fails loudly
  (SQLITE_IOERR_SHM*), not by answering `delete`; only in-memory databases or exclusive
  locking do that, which LADO does not use. Even then the effect would be serialised
  connections, not an error.

## Checks

`make lint` green; `tests/test_state.py tests/test_state_kept.py tests/test_loop.py` 271
passed; `uv run pytest -m integration -n0 tests/integration/test_state_first_open.py` 1
passed; the new tests red on main's `state.py` (the integration test `assert 4096 == 0`, 4
of 5 new unit tests); `openspec validate database-wal-switch-under-lock --strict` valid.
`make test` in full by the developer: 7521 passed. CI flake: run 50834973797, `ui (4)`,
`tests/ui/test_connection.py::test_the_mark_says_it_after_2_s_and_goes_when_the_server_is_back[chromium]`
(the `reconnecting` mark came before 1 s), green on `gh run rerun --failed`.

## Not verified

- E1 by SQLite's design, not by a run on a network file system or FUSE.
- No many-process stress (the analyst's 12 processes × 300 rounds did not show the race);
  the deterministic tests cover the mechanism.
- The full integration, UI, smoke and container suites only in CI.
