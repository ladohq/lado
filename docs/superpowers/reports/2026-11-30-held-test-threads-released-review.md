# LAD-335 held-test-threads-released: review report

Pull request #385 `hotfix/lad-335-held-test-threads` → `main`. Scale: hotfix, review
precision. Head reviewed: `05dc7320`. The held objects of the `lado mcp` tests (`_Loader` in
`tests/test_mcp_stdio.py`, `_Backend` in `tests/test_mcp_halves.py`) are released by an
autouse fixture when their test ends and then end their wait with `_Released`; the test that
runs the front in a bare thread catches its outcome and checks it ended with `_Released`, so
an error of that thread fails its own test instead of a later one. Tests only; `src/` untouched.

## Rounds

1. Local, precision, `origin/main..05dc7320` (diff read whole, checked against the proposal
   and `tasks.md`): every `_Loader` and `_Backend` is built inside a test and registered in the
   module list; the flag is set before `go`/`_ended`, so a woken thread sees it; a `_Backend`
   that fails raises before its wait. No finding.

External 1, Claude Code GitHub Action (request 20:15:00Z, "Claude finished" 20:15:49Z): read
both test files; not read the three openspec files (not risky). No defect.

External rounds used: 1 of 1.

## Findings

None. Metrics: 1 local round, 1 external, 0 substitute; 0 findings confirmed, 0 refuted;
0 findings in code changed by the developer's clean-up.

Found on the way: making every unhandled thread exception an error suite-wide (option C of
the proposal), a BACKLOG.md candidate at the human's decision; `_Released` and the fixture
are kept in each file, to move into `tests/agent_helpers.py` should a third file need them.

## Checks at `05dc7320`

- The leak red first, repeated by the reviewer: the test files of `main` with a temporary test
  sleeping 11 s, `-n0 -p no:randomly -W error::pytest.PytestUnhandledThreadExceptionWarning`:
  1 failed, 1 passed, `AssertionError: never let go`; the same command at the head: 2 passed,
  no warning
- A mutation of `release()` (flag not set) fails the bare-thread test: the check can fail
- `uv run pytest -n0 tests/test_mcp_stdio.py tests/test_mcp_halves.py`: 43 passed
- `make lint`: clean; `make test`: 6502 passed, 14 skipped (one run by the reviewer, three by
  the developer)
- `openspec validate held-test-threads-released --strict`: valid; trial archive and
  `openspec validate --specs --strict`: 98 passed
- `ci-ok`: pass

## Not checked, residual risk

- `make test` run once by the reviewer, not three times.
- Integration, UI, smoke and live tests locally (CI ran all but live; no product code changed).
- Why the warning became an error in `test_serve_closes_lados_folder_and_makes_its_files_600`
  (out of scope by design).
- Leaks of other kinds, not through an `Event.wait`, were not searched for.
