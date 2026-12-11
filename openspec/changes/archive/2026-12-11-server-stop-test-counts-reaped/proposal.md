Task: LAD-381

## Why

Symptom: the integration test
`tests/integration/test_server_process.py::test_stop_returns_once_the_servers_process_has_ended`
fails now and then at `assert not alive(pid)` right after `server_run.stop()` returned, and
passes on `gh run rerun --failed` and locally: PR #425 runs 48024369583 (Python 3.13,
integration shard 1) and 48027133815 (Python 3.10, shard 1); branch
`feature/lad-378-session-passes-in-server`, run 47823269279.

Cause: a race in the test's own helper `alive(pid)`, not a defect of LADO. The helper asks two
questions one after the other: signal 0 to the pid (is there a process?), then
`ps -o stat= -p <pid>` (is it a zombie?), and counts the process alive unless `ps` prints a
state starting with `Z`. The server `lado ui` starts runs in a session of its own and is
orphaned when `lado ui` exits, so its zombie is reaped by init (systemd on GitHub's runners).
`stop()` returns once it sees the zombie (`server/run._gone`, by design: the spec's rule and
`test_a_stop_counts_a_server_its_parent_has_not_reaped_yet_as_ended`). When init reaps the
zombie after the helper's signal 0 succeeded and before `ps` reads it, `ps` prints nothing,
and the helper takes the empty answer for a living process.

Reproduced by hand: a probe that starts `lado ui` under a subreaper reaping 50-150 ms after
the server ends (a busy init), stops it with `server_run.stop()` and then runs the helper's
two steps, under 16 busy CPU loops: 1 failure in 80 rounds, `ps` printing `''` (79 rounds saw
the zombie). Without a lazy reaper (the container's `tini` reaps at once) 40 rounds never hit
the window, which is why the test passes locally.

The task's guess, that `_gone` sees state `Z` in `/proc/<pid>/stat` while other threads of
the server still run, does not hold: `ps` reads the same state from `/proc` as `_zombie`, so
it cannot make the helper see the process alive while `_gone` saw it ended; and Python ends
its process with `exit_group`, which ends every thread at once (its main thread never
leaves alone).

Options weighed:

- A (taken): the helper counts an empty `ps` answer as ended: the process was there at the
  signal and gone at `ps`, so it ended meanwhile. Long-term cost: one line in a test helper.
- B: the helper reads only `ps` (no signal 0), empty or `Z` meaning ended. One read, no
  window; but a `ps` that prints nothing for another reason would pass a living server, and
  the spec's scenario speaks of signal 0. Rejected for that.
- C: change `server/run._gone` or `stop()`. They are right (a stop that waited for the
  reaping would wait for a foreign parent); product code changed for a test's sake.
  Rejected.

## What Changes

- `tests/integration/test_server_process.py`, helper `alive(pid)`: after a successful signal
  0, an empty `ps -o stat=` answer counts as ended, as a `Z` state does; a comment says why
  (the zombie may be reaped between the two reads). Its callers (`gone()`, the two stop
  tests) are unchanged.
- The living spec `server-stop`: its first requirement still says `stop()` waits for the lock
  and then for a process that "no longer exists", and its scenario expects signal 0 to fail;
  the code since the zombie change returns on a zombie its parent has not reaped yet. The
  delta states the rule as the code and the tests have it.
- Neither a minor nor a patch of its own: tests and spec text only, users see nothing, so no
  CHANGELOG.md line, and no API, schema, MCP, CLI or UI change.

## Scope

- `tests/integration/test_server_process.py`, the helper `alive`.
- `openspec/specs/server-stop` through the delta.

## Out of scope

- `src/lado/server/run.py` (`stop`, `_gone`, `_zombie`): not at fault (option C). On macOS
  `_zombie` falls back to `ps` and has the mirror window: a pid reaped between the signal and
  `ps` reads as not ended, and `stop()` only polls once more (50 ms) before the signal
  fails; harmless, so left as it is.
- `tests/real_clis.py`'s `alive(pids)`: another helper (leftover processes of the smoke and
  live tests), which counts zombies alive and waits; not this race.
- LAD-385 (a `lado server` left after the Kilo smoke test on macOS in `server` mode): not the
  same cause; fixed on its own by PR #440 (change `server-mode-smoke-kept-down`). The leftover server's command line ends
  `--started-by hook:smoke/supervisor` (run 48403034861, job "smoke macos-latest kilo",
  first attempt), while the fixture `server_mode` starts its server without `--started-by`:
  a stop that returned early would have left the fixture's server, not this one. A hook of
  the supervisor that found no server after the fixture's `server_run.stop()` started a new
  one; `stop()`'s docstring names that case, and `keep_down()` exists for it, but the
  fixture does not use it. Which Kilo event came late is not known: the job's artifact
  holds only `smoke-kilo.log`, no `hooks.log` or `server.log`.
- A rerun inside pytest: the settings forbid automatic retries in pytest.
- The second failure of the same test, run 48735293416 (branch
  `hotfix/lad-385-server-mode-smoke-kept-down`, job "integration (3.10, inprocess, 1)",
  attempt 1): another defect, so not in this change and, as the human asked, no task yet.
  There `lado ui` itself exited 1 before any stop of that round, at the test's
  `assert started.returncode == 0`: `cli.main` → `runtime.migrate_if_safe` →
  `migration_due` → `state.pending_migration`, whose read-only open of `lado.db`
  (`mode=ro`) failed on `PRAGMA user_version` with `sqlite3.OperationalError: attempt to
  write a readonly database` (SQLite's SQLITE_READONLY family: a read-only connection that
  would have to write `-shm`/`-wal` or recover them). Not reproduced: the test alone 25 times
  under 16 busy CPU loops (125 `lado ui` starts), a read-only open after a writer that died
  without closing (its `-wal` and `-shm` left), and 100 000+ read-only opens against a
  process that keeps opening, writing and closing (deleting `-wal`/`-shm`), on Python 3.10
  with SQLite 3.53.1: no error. Likely a race of the read-only open with the previous
  round's server letting go of `lado.db`'s `-wal`/`-shm`; not proved. The same read-only
  opens are in `state.read_schema_refusal`, `recorded_sockets` and the schema-version
  read, and a CLI command that meets it ends with a traceback instead of a message: a
  product defect to look at in a task of its own (unexpected SQLite errors there, or a
  retry of the read-only open). Attempts 2 and 3 of that run failed on other tests
  (`test_container_sessions.py`, timeouts waiting for the supervisor), unrelated to both.

## Acceptance criteria

- AC-1: `alive(pid)` returns False when signal 0 fails with "no such process", when `ps`
  prints a state starting with `Z`, and when `ps` prints nothing; True otherwise.
- AC-2: the race and its fix are shown by hand, the probe not committed: under CPU load and a
  subreaper that reaps the orphaned server 50-150 ms after it ends, the old helper's two
  reads count a reaped server alive at least once in a loop of rounds; with the new rule no
  round does. The build report quotes the counts.
- AC-3: `test_stop_returns_once_the_servers_process_has_ended` passes 30 times in a row alone
  (`-m integration -n0`, a shell loop stopping at the first failure, each exit status read)
  with the machine under load, and `tests/integration/test_server_process.py` passes under
  `-n auto -m integration`. The build report gives the counts.
- AC-4: `make lint`, `openspec validate server-stop-test-counts-reaped --strict` and the trial
  archive pass; the pull request's CI is green without reruns of failed jobs, the smoke
  included.

## Impact

- `tests/integration/test_server_process.py`; `openspec/specs/server-stop/spec.md` at archive.
- Users: nothing changes.

## Decisions for the record

- Scale hotfix: a test defect with a clear symptom; review by precision.
- LAD-385 not in this pull request (fixed by PR #440): its leftover server was started by a hook after the stop,
  not left by a stop that returned early.
- The fix is in the test helper, not in LADO: `stop()` keeps its rule (a zombie counts as
  ended); the race is between the helper's two reads and init's reaping.
- Option A over B: keeps the signal 0 the spec's scenario names, and a living server is never
  passed by an empty `ps` alone.
- No committed regression test for the race: it needs a lazy reaper and load to show, and a
  test that builds them would test the helper, not LADO; the by-hand probe of AC-2 shows it once.
- The spec's requirement is brought in line with the code (zombie counts as ended; no
  separate wait for the lock): a rule that disagrees with its own tests misleads the next
  reader.
- Integration layer stays: the test needs the real server process.
- Neutral core: no provider involved.
