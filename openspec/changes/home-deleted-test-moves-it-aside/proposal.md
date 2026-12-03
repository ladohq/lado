Task: LAD-344

## Why

Symptom: the integration test
`tests/integration/test_session_loop.py::test_a_home_deleted_under_a_running_loop_is_not_made_again`
fails now and then at its `shutil.rmtree(lado_home)`, in two ways, both in the cell
`integration (3.10, 3)` and both green on `gh run rerun --failed`:

- `FileNotFoundError: [Errno 2] No such file or directory: 'lado.db-shm'` (PR #393, run
  46657778941; LAD-344);
- `OSError: [Errno 39] Directory not empty` (PR #411, commit 29498d68, run 47116577371;
  LAD-355, a duplicate of LAD-344 closed with it).

Cause: a race between the test's deletion and the loop's own passes, not a defect of LADO.
`lado.db` runs in WAL mode (`state._open`): every connection the loop opens in a pass makes
`lado.db-wal` and `lado.db-shm` beside `lado.db` if they are not there, and the close of the
last connection checkpoints and removes them. A pass opens and closes several connections, so
the two files appear and vanish many times a second while the loop runs. The loop stops only
when `lado.db` is gone (`loop.home_gone`, checked before and after a pass). `shutil.rmtree` is
not atomic: it lists the folder, unlinks the entries one by one in the listing's order, then
removes the folder. While `lado.db` is still in place the loop keeps working, so:

- the listing names `lado.db-shm`, the loop's connection closes and removes it, and the
  unlink fails: `FileNotFoundError`. Python 3.13 and later ignore a file removed by someone
  else during `rmtree`, 3.10 to 3.12 do not; that is why both failures came from a 3.10 cell;
- the listing was taken before a connection made `lado.db-wal` / `lado.db-shm` again, the
  unlinks remove what was listed, and the final `rmdir` meets the new files:
  `Directory not empty`, on any Python.

The writer is the session loop itself (`lado loop <session>`); the fake supervisor is idle and
runs no hook in this test, and the loop writes `loop.log` only on start, end and errors. Once
`lado.db` is unlinked the loop's next check sees the home gone and ends, writing nothing
(checked by a probe: a query on a connection whose `lado.db` was unlinked fails with
`disk I/O error` and makes no file). The loop's rule, "it does not make LADO_HOME again", holds;
only the test's way of deleting the home races with it.

Options weighed:

- A (taken): the test makes the home disappear at once by renaming it to a sibling folder in the
  test's `tmp_path` (`os.rename`, atomic on one file system), then waits for the loop to end,
  then deletes the moved folder. To the loop this is the same as a deletion: `LADO_HOME/lado.db`
  is gone at its path from one instant on. No retry and no new wait; the test still proves that
  the loop ends and LADO_HOME is not made again. Long-term cost: three lines in one test, and the
  test no longer goes through a home half deleted (a race no rule of the spec is about).
- B: delete with a tolerant `rmtree` (a missing file is no error) repeated until the folder is
  gone. Keeps a real deletion, but adds a retry loop whose number of rounds depends on timing,
  and a retry that deletes a folder the loop made again would hide exactly the defect the test
  is for. Long-term cost: a helper with a subtle contract.
- C: change LADO so the loop does not churn `-wal`/`-shm` (one connection per pass, or a
  persistent WAL file). The race with a non-atomic deletion stays (a pass still runs while
  `lado.db` exists); product code changed for a test's sake. Rejected.

## What Changes

- `tests/integration/test_session_loop.py`, the one test: `shutil.rmtree(lado_home)` becomes
  `os.rename(lado_home, gone)` with `gone` a sibling in `tmp_path`; after the loop has ended,
  `shutil.rmtree(gone)`. A comment says why (the loop writes `lado.db-wal`/`-shm` until
  `lado.db` is gone, and `rmtree` is not atomic). The waits (`wait_for` for the loop to end,
  `several_passes()`) and the final `assert not lado_home.exists()` are unchanged.
- Neither a minor nor a patch of its own: tests only, users see nothing, so no CHANGELOG.md
  line, and no API, schema, MCP, CLI or UI change.

## Scope

- `tests/integration/test_session_loop.py`, the test named above. Nothing in `src/` or `web/`.

## Out of scope

- `src/lado/loop.py`, `src/lado/state.py`: not at fault (option C); the spec's rule holds.
- `test_a_home_deleted_right_after_lado_stop_stays_deleted` (same file): it deletes the home
  after `lado stop` has returned, when no loop runs, so no writer races with it.
- The unit tests that delete a home (`tests/test_loop.py`, `test_runtime.py`,
  `test_mcp_halves.py`): one process, no concurrent writer.
- `lado uninstall`'s deletion of LADO_HOME: it stops every session first, so no loop writes
  meanwhile.
- A user's own `rm -rf ~/.lado` under a running session may meet the same race (`Directory not
  empty`); running it again finishes, as the loop has ended by then. No rule promises more; not
  worth product code now.
- The living spec `session-stop`: the rule and its scenario are unchanged, so no delta.
- LAD-357 (integration tests in two modes) and the epic LAD-349 (the loop in `lado server`):
  not touched; this test's change is local and merges with theirs (the epic branch does not
  change this file or `loop.py`).
- A rerun inside pytest: the settings forbid automatic retries in pytest.

## Acceptance criteria

- AC-1: the test moves LADO_HOME aside with one `os.rename` to a sibling in `tmp_path`, waits
  for the loop to end as before, deletes the moved folder, and asserts after several passes that
  LADO_HOME does not exist; no new wait, no retry, no longer timeout.
- AC-2: the race and its fix are shown by hand once, the probe not committed: with a pause put
  into the deletion (e.g. `os.unlink` wrapped so that it sleeps `4 * loop.INTERVAL` before unlinking `lado.db`), the old `rmtree` fails with
  `Directory not empty` (or `FileNotFoundError` on 3.10); the new rename cannot be paused so
  and passes. The build report quotes the failure.
- AC-3: the test passes 30 times in a row alone (`-n0 -m integration`, a shell loop stopping at
  the first failure, each exit status read), on the project's Python and on Python 3.10
  (`mise exec python@3.10 -- ...` or `uv run --python 3.10`), and `tests/integration/test_session_loop.py`
  passes under `-n auto -m integration`. The build report gives the counts.
- AC-4: `make lint` and `openspec validate home-deleted-test-moves-it-aside --strict` pass; the
  pull request's CI is green.

## Impact

- `tests/integration/test_session_loop.py`.
- Users: nothing changes.

## Decisions for the record

- Scale hotfix: a test defect with a clear symptom; review by precision.
- One run for LAD-344 and LAD-355 (the human's decision): the same test, the same step, the same
  cause; LAD-355 is linked as a duplicate and closed with LAD-344.
- The fix is in the test, not in LADO: the loop keeps its rule; the race is between a
  non-atomic deletion and a loop that is allowed to run until `lado.db` is gone.
- Rename aside rather than a tolerant, repeated `rmtree` (option B): atomic, no timing-dependent
  retries, and it cannot hide a home made again.
- The sibling is in `tmp_path` (the same file system as LADO_HOME, so `os.rename` is atomic and
  pytest cleans it in any case); it is deleted after the loop has ended, when nothing writes.
- Integration layer stays: the race needs the real loop process.
- Neutral core: no provider involved.
