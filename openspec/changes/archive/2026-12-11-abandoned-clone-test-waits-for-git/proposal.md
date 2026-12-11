Task: LAD-392

## Why

Symptom: `tests/test_server_clones.py::test_a_window_that_went_away` failed in CI with
"AssertionError: timed out" (PR #442, run 48738906149, `unit (3.10)`, first attempt); a rerun of
the failed job passed. The failure is at line 404, the test's first wait,
`_until(lambda: fake_git_calls(slow_git))`: the fake git's call never appeared in the log within
the whole 10 s (`626.685 < 626.678` compares the clock with the deadline set 10 s earlier, not a
miss by a fraction of a millisecond, as the task's description reads it).

Cause: a race in the test, not a defect of LADO and not a deadline too short. The test sets
`clone.ABANDONED` to 0.5 s and `clones.SWEEP` to 0.1 s before it starts the job, and never asks
about the job afterwards, so the sweeper cancels it 0.5-0.6 s after its start. Before the fake
git writes its log line, the job's thread runs `check_target`, `git --version`
(`clone._git_runs`, through the fake git, a Python start and an `execv`) and starts the fake
`git clone`, itself a Python process that first starts its `sleep` child. On a loaded runner
that takes longer than 0.5 s; the cancel then comes first, `clone._run_clone` sees it on its
first look and ends git's process group (`clone._stop`) before the fake git logged its call.
The log stays empty, so no deadline would have helped. Reproduced by hand: with
`clone.ABANDONED = 0.0` and `clones.SWEEP = 0.001` (the cancel always first) the test fails 3 of
3 at line 404 after 10 s, exactly as in CI.

The product is right: a job whose window went away before git started is cancelled and leaves no
folder, which is what the test then checks. In the product `clone.ABANDONED` is 150 s, while the
window asks every half second.

Options weighed:

- A (taken): the test keeps `clone.ABANDONED` long (its 150 s) until the fake git has logged its
  call, and only then sets it to 0.5 s; the sweeper reads `clone.ABANDONED` on each look, so it
  can cancel the job only once git runs. The race is closed whatever the load, the test's
  meaning (a running clone whose window stopped asking is cancelled, git's whole group ends, no
  folder stays) is kept, and it takes no longer than today. Long-term cost: none.
- B: the test asks about the job (`jobs.get(id)`, as the window does) while it waits for git, so
  the job stays alive until git runs. Closer to the window's real life, but still a race: a
  stall of 0.5 s between two looks of a loaded runner cancels the job again. Long-term cost: a
  rarer flake of the same shape.
- C: raise `clone.ABANDONED` in the test to several seconds. Every run waits that long, and the
  race stays for a slower runner. Long-term cost: a slower suite and the same flake later.
- Raising `_until`'s 10 s: useless, the call never comes.
- Changing `clone.py` or `server/clones.py` (e.g. not starting git for a job already
  cancelled): the product behaves correctly; it would change code for a test's sake.

## What Changes

- `tests/test_server_clones.py`, `test_a_window_that_went_away`: `clone.ABANDONED` is set to
  0.5 s only after `_until(lambda: fake_git_calls(slow_git))`; a comment says why.
- Neither a minor nor a patch of its own: a test only, users see nothing, so no CHANGELOG.md
  line, and no API, schema, MCP, CLI or UI change.

## Scope

- `tests/test_server_clones.py`, and `BACKLOG.md` for the finding on the way below. Nothing in
  `src/` or `web/`.

## Out of scope

- `src/lado/clone.py` and `src/lado/server/clones.py`: neither is at fault (see Why).
- `test_a_finished_job_is_kept_a_while` in the same file (`clone.KEPT` 0.3 s, `SWEEP` 0.1 s):
  it has a race of a related shape (a stall of more than about 0.3 s between the job's end and
  the test's next look lets the sweeper drop the job, and the look then reads a 404 without
  `state`), but it has not been seen failing; it goes to BACKLOG.md, not into this change, by
  the project's rule for defects found on the way.
- A rerun plugin or a longer timeout: they hide the race, they do not close it.

## Acceptance criteria

- AC-1: in `test_a_window_that_went_away`, `clone.ABANDONED` is set to 0.5 s only after the fake
  git's call is in its log; before that the sweeper runs with the product's `clone.ABANDONED`;
  the test's assertions are unchanged.
- AC-2: the race is shown by hand: with `clones.SWEEP` set to 0.001 s (a temporary edit, not
  committed), the old test fails at its first wait after 10 s, and the new one passes 20 times in
  a row alone (`-n0`). The build report quotes the failure and gives the count.
- AC-3: with the fix and no probe, `tests/test_server_clones.py` passes 3 times in a row under
  `-n auto`, each run's exit status read.
- AC-4: BACKLOG.md has an entry for the race of `test_a_finished_job_is_kept_a_while`, in a
  commit of its own.
- AC-5: `make lint` and `make test` pass, and the pull request's description explains the cause
  as in Why.

## Impact

- `tests/test_server_clones.py` and `BACKLOG.md` only.
- No delta (`skip_specs` in `.openspec.yaml`): no behaviour rule changes; archived with
  `--skip-specs`.
