# LAD-336 pane-pids-test-waits-for-exec: review report

Pull request #386 `hotfix/lad-336-pane-pids-test-waits-for-exec` → `main`. Scale: hotfix,
review precision. Head reviewed: `4071b98f`. The flake of
`test_pane_pids_are_the_processes_of_every_window_and_none_for_a_gone_session` was a race in
the test: `#{pane_pid}` names tmux's forked child before it executes the pane's command, so a
`ps` right after `new_window` could see `tmux: server` instead of `sleep`. The pid itself is
already right, so `tmux.pane_pids` is unchanged; the test now polls `ps` on the same pids, up
to 5 s, until both read `sleep`, and fails with what `ps` last showed.

## Rounds

1. Local, precision, `e503d2b3..4071b98f` (`tests/test_tmux.py`, the change's proposal and
   tasks): AC-1 met (pids read once, wait up to 5 s every 0.05 s, failure with the last `ps`
   output; `len(pids) == 2` and the check after `kill_session` kept), all tasks of `tasks.md`
   checked, nothing in `src/`, no file of the neighbouring epic touched. No finding.

External 1, Claude Code GitHub Action (request at 20:24:21Z, "Claude finished" at
20:25:11Z): no defects; remarks X1 and X2; openspec files not read, `tests/test_tmux.py` read.

External rounds used: 1 of 1.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| X1 | `ps -p` lists lines in pid order, not argument order | — | refuted: the wanted list `['sleep', 'sleep']` is uniform, order does not matter |
| X2 | with `timeout <= 0` the loop never runs and `UnboundLocalError` replaces the `AssertionError` | minor | declined: the one call uses the default 5 s; `_screen` beside it is built the same way |

Metrics: 1 local round, 1 external, 0 substitute; 0 local findings; 1 external confirmed
(minor, declined), 1 refuted; 0 findings in code changed by the developer's clean-up.

## Checks at `4071b98f`

- `make lint`: clean
- The test alone with `-n0`: 20 of 20 passed
- `uv run pytest -n auto tests/test_tmux.py`: 35 passed
- `openspec validate pane-pids-test-waits-for-exec --strict`: valid (skip_specs)
- A probe outside the tree: the helper waited out a late `exec` (`sh -c 'sleep 0.3; exec
  sleep 5'`) and failed with `ps shows ['sleep', 'sh'], not ['sleep', 'sleep']` on a pid that
  stayed `sh`
- `make test` (build report): 6502 passed
- CI run 46505530414: all 27 checks green, `ci-ok` pass

## Not checked, residual risk

- The race itself was not reproduced on a loaded CI runner (it is rare); its closing rests on
  the late-`exec` probe of the developer and the reviewer.
- The build report called CI green on `4071b98f` while only the run on `226e1b30` was green
  yet; the run on `4071b98f` turned green later.
- The external reviewer is the same model family; its "nothing found" weighs accordingly.
