# LAD-344 home-deleted-test-moves-it-aside: review report

Pull request #413 `hotfix/lad-344-home-deleted-test` → `main`. Scale: hotfix, review
precision. Head reviewed: `07e90235`. The integration test
`test_a_home_deleted_under_a_running_loop_is_not_made_again` raced the session loop: the
loop's connections make and remove `lado.db-wal`/`-shm` until `lado.db` is gone, and
`shutil.rmtree` is not atomic, so it failed with `FileNotFoundError` (Python 3.10–3.12) or
`Directory not empty`. The test now moves LADO_HOME aside with one `os.rename` into
`tmp_path`, waits for the loop to end, then deletes the moved folder. `src/lado/` is
unchanged; no spec delta.

## Rounds

1. Local, precision, `origin/main...07e90235`, against the change's spec, and external 1,
   Claude Code GitHub Action (request comment 7389700357, finished 58 s later): no findings.
   The external reviewer read the test and `conftest.py`, not the openspec files; those
   were checked locally.

External rounds used: 1 of 1. Result: converged.

## Findings

- None confirmed.
- Refuted: the external nit that the sibling's fixed name `lado-home-gone` could collide:
  `tmp_path` is the test's own (`tests/conftest.py`, `lado_home = tmp_path / "lado-home"`).
- Declined: nothing. Found on the way: nothing.

What was checked in the code: `loop.home_gone` looks only at `LADO_HOME/lado.db` by its
path, so a rename is a deletion to the loop; both folders are in `tmp_path` (one file
system, `os.rename` atomic); `loops()` finds the loop by `pgrep`, not by files, so the wait
for its end stays honest; the moved folder is deleted after the loop has ended; the final
`several_passes()` and `assert not lado_home.exists()` are unchanged, with no new wait,
retry or timeout.

Metrics: 1 local round, 1 external, 0 substitute; local findings 0 confirmed, 0 refuted;
external 0 confirmed, 1 refuted (nit); 0 findings in code changed by clean-up.

## Checks at `07e90235`

- `make lint`: exit 0
- `openspec validate home-deleted-test-moves-it-aside --strict`: valid
- `uv run pytest -m integration -n auto tests/integration/test_session_loop.py`: 16 passed
- CI: 27/27 pass; `mergeable` MERGEABLE, `mergeStateStatus` CLEAN

## Not checked, residual risk

- The reviewer did not repeat the developer's 30/30 runs on the project's Python and on
  3.10, nor the probe of the race (both from the build report); unit and full integration
  tests ran in CI only.
- A user's own `rm -rf ~/.lado` under a running session may meet the same race; out of
  scope by the design.
- The external reviewer is of the same model family.
