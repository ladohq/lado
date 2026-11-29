# LAD-323 live-run-on-demand: review report

Pull request #371 `feature/lad-323-live-run-on-demand` → `main`. Scale: full, review
breadth-first. Head reviewed: `47caca96`. `make test-live-local [PROVIDER=…]`
(`scripts/live_run.py`) runs the live tests of one CLI or all four here: Claude Code on the
human's subscription token (`~/.config/lado-live/claude-oauth-token`, mode 600, model
`claude-haiku-5-5`), Codex, Kilo and OpenCode on OpenRouter, with each provider's result,
time and OpenRouter cost in its report. A test decides by rule which credentials a real CLI
sees, and after each live test no key or token may be left in any file of the test's
homes. `docs/testing.md` says when to run it. No product code changed.

## Rounds

1. Local, breadth-first, `origin/main...e779681b` (lenses: spec, tests, silent failures,
   comments, types, general and AGENTS.md architecture): F1 important, F2-F4 minor. F1 went
   to a fix before any external round.
2. Local, precision, delta `e779681b..47caca96` (`1f77f4eb`, `47caca96`): no new findings;
   `own_home` is applied after `clear_credentials` and setup, the smoke uses the same
   helper.

External 1, Claude Code GitHub Action (request 10:42:34Z, "Claude finished" 10:43:39Z):
read `scripts/live_run.py`, `tests/real_clis.py`, `tests/live/conftest.py`,
`tests/live_models.py`; not `tests/live/test_live.py` nor `tests/smoke/conftest.py`, both
read locally in round 1. E1, E3, E4 minor declined, E2 refuted.

External rounds used: 1 of 2.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| F1 | Kilo's and OpenCode's live tests ran in the LADO user's real HOME: read the human's login and config, wrote logs and databases outside `no_secret_left` | important | fixed in `1f77f4eb`: `real_clis.own_home` gives each test its own HOME and XDG dirs, `no_secret_left` checks all of `tmp_path`; test red on a deliberate leak |
| F2 | `settled_usage` understates the cost when OpenRouter takes longer than 10 s to update the key's usage | — | unverifiable: residual risk |
| F3 | An existing `--out` folder keeps the logs of an earlier run | minor | declined: the default folder is new on each run |
| F4 | `timeout` is GNU only, missing on a bare macOS | minor | declined: the command is made for LADO's container (Linux) |
| E1 | `check_no_secret` skips a file named `env.json` in any folder | minor | declined: inherited from the old check; LADO writes it only in an agent's config dir |
| E2 | Evidence is copied with `symlinks=True` and `redact` skips links | — | refuted: a link holds no secret, its targets inside `work` go with it |
| E3 | No `timeout` or `uv`: `FileNotFoundError` ends the whole run without a report | minor | declined: an environment precondition; loud, no secret leaks |
| E4 | `read_token` has a gap between `stat` and `read_text` | minor | declined: the file belongs to the user themselves |

Metrics: 2 local rounds, 1 external, 0 substitute; 3 local findings confirmed (1 important,
2 minor), 1 unverifiable; 3 external confirmed (minor), 1 refuted; 1 fixing commit; 0
findings in code changed by the developer's clean-up.

## Checks at `47caca96`

- `make lint`: clean
- `make test`: 6305 passed, 14 skipped (developer, confirmed by CI); 6304 passed, 14 skipped
  at `e779681b` (reviewer)
- `tests/test_real_clis.py`, `tests/test_live_run.py`, `tests/test_live_models.py`: 49
  passed
- `openspec validate live-run-on-demand --strict` and `--specs --strict`: valid, 92 passed
- CI run 46252931535: `ci-ok` pass, all eight smoke cells on Linux and macOS passed;
  `mergeStateStatus: CLEAN`
- Live run of all four CLIs from LADO's container on the head with the F1 fix: 4/4 green,
  no skip, 6:55, about $0.107 on OpenRouter; nothing written to the machine's Kilo and
  OpenCode folders (checked by mtime)

## Not checked, residual risk

- F2: the cost's accuracy when OpenRouter is slow to update the key's usage.
- `live.yml` itself was not run on GitHub; local runs in the container stand in for it.
- The reviewer ran neither smoke nor live (paid or heavy; CI and the developer ran them).
- Whether LADO deletes `env.json` after reading it: the check relies on that and excludes
  the file (E1); product behaviour, untouched by this pull request.
- `tests/live/` changed (`conftest.py`, `test_live.py`): the live run above covers it.

Found on the way: two Claude Code smoke tests run past 60 s (to BACKLOG.md, P2, in
`47caca96`).
