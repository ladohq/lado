# LAD-328 temp-folder-no-outside-question: review report

Pull request #375 `fix/lad-328-temp-folder-no-outside-question` → `main`. Scale: tweak,
review precision. Head reviewed: `38617aeb`. `OpenCodeFamily.permission` allows the
agent's own temporary folder (`AgentSpec.temp_dir`, the path as given) as an outside
folder (`<temp>/**: allow` in `external_directory`) beside `LADO_HOME` and the read
folders, in every permission mode and for a read-only agent; Kilo and OpenCode no longer
ask before writing to `$TMPDIR`. The modes' own rules for edits and commands are unchanged.

## Rounds

1. Local, precision, `7359fa86..38617aeb` (8 files, +209/−10, read whole): the rule reaches
   both CLIs in every mode (`kilo.py` and `opencode.py` call `super().permission()` and only
   add `edit`/`bash`); the path in the rule is the agent's `TMPDIR` (both built by
   `base.temp_path`); the delta's scenario "Every mode" is covered by unit tests, the other
   two by the manual check AC-4 (design decision 4); `tasks.md` checked whole; nothing out
   of scope. No finding.

External 1, Claude Code GitHub Action (request 07:08:09Z, "Claude finished" 07:09:01Z):
read `opencode_family.py` (diff only), the tests, CHANGELOG, agents.md, modules.md; not
read `kilo.py`, `opencode.py` (grep only, closed by the local read) and openspec.

External rounds used: 1 of 1.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| E1 | A short wrapped line "(LAD-328). The" in `docs/design/agents.md:157` | minor | declined: wrapping only, the text reads right |
| E2 | The manual check AC-4 is not ticked in the pull request | — | refuted as a defect: the human's manual check by design |

Metrics: 1 local round, 1 external, 0 substitute; 0 local findings; 1 external confirmed
(minor, declined), 1 refuted; 0 findings in code changed by the developer's clean-up.

## Checks at `38617aeb`

- `uv run pytest -n auto tests/test_providers.py`: 365 passed
- Red first, repeated by the reviewer: with `opencode_family.py` from main, 14 failed,
  351 passed
- `make lint`: clean
- `openspec validate temp-folder-no-outside-question --strict`: valid; trial archive and
  `openspec validate --specs --strict`: 94 passed
- `make test` (build report): 6344 passed
- CI run 46371152226: 27 pass, `ci-ok` pass

## Not checked, residual risk

- The manual check AC-4 (Kilo on OpenRouter, `ssh lado-check`): the only proof that the
  real CLI matches `$TMPDIR` as given against `<temp>/**` and asks nothing, and that
  another outside folder is still asked about.
- A change under `src/lado/providers/`: no live run (`make test-live`) before the merge.
- macOS: a `$TMPDIR` through `/var` → `/private/var`, out of scope by design.
- Integration, UI, smoke and container tests locally (CI ran them).
