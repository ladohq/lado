# LAD-329 guide-form-scroll-after-commit: review report

Pull request #378 `hotfix/lad-329-guide-form-scroll` → `main`. Scale: hotfix, review
precision. Head reviewed: `aa8a25e8`. The first-run guide's `useRoom`
(`web/src/guide/Guide.tsx`) measures the form against the step card only in a layout
effect after each commit, never during render: React threw away a render whose state
ended unchanged yet kept its effects' dependencies, so on a slow phone the grown server
form was sometimes never scrolled clear of the card. The phone's UI test slows the CPU 6
times while the form grows and checks the room under the form is gone after the step.

## Rounds

1. Local, precision, `origin/main..aa8a25e8` (commits `f3a2c4ec`…`aa8a25e8`): the diff and
   the change read by hand; `tasks.md` checked whole, design decisions 1–7 kept, nothing
   out of scope. Two minor findings (F1, F2), both declined.

External 1, Claude Code GitHub Action (request 09:58:55Z, "Claude finished" 09:59:43Z):
read the diff of `Guide.tsx`, the UI test and CHANGELOG; ran no tests; no `Files read` /
`Files not read` lists, the risky file (`Guide.tsx`) named as read.

External rounds used: 1 of 1.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| F1 | The AC-4 check of `.content`'s padding after the step reads it once, no retry, while the padding comes back in a passive clean-up | minor | declined: the clean-up runs before `step()` sees the next card; 118 green runs |
| F2 | A target changed within one Step: the new target's layout effect runs before the old one's passive clean-up, briefly without room | minor | declined: Step is keyed by the hint's id, so a new step remounts it; the old code did the same; the next commit restores it |
| E1 | `scrolledFor` is not reset when the card stops covering the target | — | refuted: by design (decision 2), a person's own scroll is not fought |
| E2 | The dependency-less layout effect reads the layout on every commit while the card is at the edge | minor | declined: the old code read the same on every render; early exit off the edge |

Metrics: 1 local round, 1 external, 0 substitute; 2 local confirmed (minor), 1 external
confirmed (minor), 1 external refuted; 0 findings in code changed by the developer's
clean-up.

## Checks at `aa8a25e8`

- `make lint`: clean
- `openspec validate guide-form-scroll-after-commit --strict`: valid;
  `openspec validate --specs --strict`: 95 passed
- `uv run pytest -m ui -n0 tests/ui/test_first_run_guide.py`: 3 passed
- `test_the_main_path_on_a_phone`, 15 runs in a row (reviewer): 15 of 15 green
- Build report: red on main 4 of 40 with the slowed test; with the fix 40 of 40, 20 of 20
  and 40 of 40 green
- CI run 46394892612: success, `ci-ok` pass (smoke skipped by the skip list)

## Not checked, residual risk

- The red run on main was not repeated by the reviewer: the developer's 4 of 40 is taken.
- The CPU slowed 6 times stays in the phone test for good; on a loaded runner it may
  lengthen the step.
- F1's single read may become a new flake in theory.
- `make web` and unit/integration tests locally (CI ran them; no Python changed).
