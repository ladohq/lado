# LAD-346 live-opencode-plugin-package: review report

Pull request #402 `hotfix/lad-346-live-opencode-plugin-package` → `main`. Scale: hotfix,
review precision. Head reviewed: `e1998f60`. On the release candidate 0.50.0rc1 the cell
`live opencode` of `live.yml` was red: OpenCode 1.18.35 installs `@opencode-ai/plugin` into
its config folder before it draws its TUI (57 s in a fresh home against 3 s with the package
there), and every live test has a home of its own, so the supervisor was not idle within the
test's 60 s. The session-scoped fixture `opencode_plugin_package` moved from
`tests/smoke/conftest.py` to `tests/real_clis.py` unchanged, beside a helper that copies its
three parts; the smoke and `live_provider` (for `opencode` only, after `own_home`) both use
it. `src/lado/` is unchanged; the users' side of OpenCode's first start is task LAD-347, and
its `BACKLOG.md` entry left.

## Rounds

1. Local, precision, the whole diff (`origin/main...e1998f60`, 7 commits): the fixture's body
   moved unchanged and its imports were already in the module; `give_plugin_package` copies
   the same three parts with `symlinks=True` as the smoke's old code; `live_provider` gives
   the package only to `opencode`, after `own_home`, and `mkdir()` without `exist_ok` fails
   loudly on a folder already there; the missing-CLI skip comes first, so `opencode
   --version` never runs without the CLI. No wait or check of `tests/live/` changed (AC-4).
   A failed npm install fails the test through `pytest.fail` with npm's output, not a skip
   (AC-3). The new requirement agrees with the smoke's one; no contradiction on "first start"
   in `openspec/specs/` or `docs/testing.md`. All tasks checked; `src/lado/`, `live.yml` and
   CHANGELOG untouched. One fixture instead of a copy; no provider detail above
   `providers/`, no silent drop.

External 1, Claude Code GitHub Action (request 20:18:28Z; "Claude finished" 20:19:23Z,
comment 7324461577): no findings; two optional notes. It read every file of the diff but the
three openspec files, which were checked locally.

External rounds used: 1 of 1.

## Findings

- None confirmed.
- Declined: long lines in `docs/testing.md`; the file on `main` already has 15 lines over 100
  characters and Markdown has no linter here.
- Not a defect: "the real check is `live.yml` on main", a residual risk below.

Found on the way: nothing.

Metrics: 1 local round, 1 external, 0 substitute; 0 findings confirmed, 0 refuted, 2
optional notes not taken as findings; 0 findings in code changed by the developer's
clean-up.

## Checks at `e1998f60`

- `make lint`: exit 0
- `openspec validate live-opencode-plugin-package --strict`: valid
- trial archive, then `openspec validate --specs --strict`: 99 passed
- `make test` (developer): 6493 passed; CI's unit jobs green
- `make test-live-local PROVIDER=opencode` (developer, on the branch): 5 passed, 1:37,
  about $0.025; not repeated in review (paid)
- CI run 46735925161: 27/27 pass, `ci-ok` pass, `mergeStateStatus` CLEAN

## Not checked, residual risk

- Neither `live.yml` nor the other providers' live tests ran on the branch (their code did
  not change). The main check is `live.yml` on main after the merge, run by the supervisor
  (AC-5).
- The local live run used one worker; only `live.yml` shows the behaviour on a CI runner
  with several workers.
