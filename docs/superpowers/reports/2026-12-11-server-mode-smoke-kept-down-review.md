# LAD-385 server-mode-smoke-kept-down: review report

Pull request #440 `hotfix/lad-385-server-mode-smoke-kept-down` → `main`. Scale: hotfix,
review depth precision. Head reviewed: `81592cb7`. The smoke and live tests in `server`
mode get their `lado server` from one shared fixture in `tests/real_clis.py`, which holds
the server's lock from its stop to the end of the leftover sweep, so a late hook of a
dying agent starts no server; a teardown sweep that kills a process keeps the evidence
(`hooks.log`, `server.log`, `lado log`) and names its folder.

## Rounds

1. Local, precision, `origin/main..81592cb7` (spec, tests, error paths, comments,
   architecture against AGENTS.md): F1; external 1 (Claude Code GitHub Action, comment
   7613937896, triage in comment 7614110671): E1, E2.

External rounds used: 1 of 1 (hotfix cap). Result: converged. No fixing commits.

## Findings

- Declined: F1 (minor): docs/testing.md says a teardown whose sweep killed a process
  "keeps the same" evidence; the tmux screens are gone by then (`fail_if_left` runs after
  `kill_tmux_server`). Wording only; `hooks.log`, `server.log` and `lado log` are kept.
- Declined: E1 (minor): in `down_to_the_sweep`, a `TimeoutExpired` from the server's
  `wait(timeout=30)` drops the held lock and masks a `pytest.fail` of `take_down`.
  Reachable only when the test's own server outlives a successful stop by 30 s, or after
  `keep_down` failed: the test is red anyway; the replaced fixtures behaved the same.
- Refuted: E2: evidence folders of a call failure and a teardown failure cannot collide,
  as the sweep kills only after its full 10 s wait.

## Checks at `81592cb7`

- `make lint`: clean. `make test` (developer): 7277 passed, 14 skipped;
  `tests/test_real_clis.py` and `tests/test_agent_helpers.py`: 35 passed.
- Integration of the new test and the five files using the moved helpers: default mode 20
  passed, 59 skipped; server mode 71 passed, 7 skipped, 1 flake
  (`test_server_passes.py::test_the_passes_come_back_when_a_hook_starts_the_killed_server`,
  passed twice alone).
- `openspec validate` of the change, of the specs and a trial archive: green.
- CI run 48739759547: `ci-ok` green after one `--failed` rerun of
  `integration (3.13, server, 2)` (LAD-386); all smoke cells green on the first attempt,
  `smoke macos-latest kilo` included (also in runs 48732139622, 48735278296,
  48735293416).
- Live: the server-mode live tests written, not run (paid models).

## Residual risk

- The smoke flake was intermittent: four green runs lower its odds but do not prove it
  gone; a recurrence now keeps `hooks.log` and `server.log`, naming the late hook.
- AC-4 not met by its letter: CI needed reruns of unrelated flaky jobs (LAD-386, LAD-391;
  dispatch 48735293416 red on tests like LAD-381 and LAD-384); task 4.4 says why.
- E1: a hung test server loses the lock before the sweep, the test then fails on a timeout.
