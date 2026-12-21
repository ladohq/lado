# LAD-421 check-again-focus: review report

Pull request #464 `hotfix/lad-421-check-again-focus` → `main`. Scale: hotfix. Range
reviewed: `9e82525d..e47b7913`. `useModelChoices.read` (`web/src/ModelPicker.tsx`) returns
`Promise<ModelChoices | null>`: the answer of the latest read, `null` when it failed or a
later read replaced it; it never rejects. The list's Check again in `Picker`
(`web/src/CliDefault.tsx`) awaits it and hands the focus to the field when the answer has
no `warn` for the built-in default; the ref `checkedList` and its passive effect are gone,
so the hand-off no longer depends on React's effect order.

## Rounds

1. Local, precision, checked against the spec: the diff read by hand; every caller of
   `read` checked (`CliDefault.tsx`, `ModelPicker.tsx`; `LaunchModel` uses its own `read`);
   `checkedList` left nowhere. External round 1 (Claude Code GitHub Action, read
   `CliDefault.tsx`, `ModelPicker.tsx`, CHANGELOG.md; not the openspec files, checked
   locally): no blocking findings, one nit "no action needed".

External rounds used: 1 of 1. Result: converged; CI green (`ci-ok` pass, 31 checks pass,
smoke skipped by the skip list, `mergeStateStatus` CLEAN).

## Findings

- F1 (local, minor, declined): the condition `found.check?.kind !== "warn"` in `askList`
  has no test of its own (a list still unreadable keeps the focus on the chip); the same
  rule was untested in the removed effect, the code is right by reading, and a minor is
  declined on the last round.
- F2 (external, refuted): a read replaced by a later one moves no focus, where the old
  effect would have; this is the design's rule (a failed or replaced read moves nothing),
  and a replacement comes only from the human's own action.

## Checks

`npm run typecheck` 0; `npx vitest run src/ModelCards.test.tsx src/ModelPicker.test.tsx
src/LaunchModel.test.tsx` 102 passed; the target test `--repeats 200` green without load.
Build report: under CPU load on main's code 5 of 8 processes failed in 2408 runs; after the
fix 0 failures in 4816 runs. `openspec validate check-again-focus --strict` valid; trial
archive and `openspec validate --specs --strict` 101 passed.

## Residual risk

- The loaded red run on the old code was not repeated by the reviewer; it rests on the
  build report. No deterministic test of the race, by design (it would need a mocked React
  scheduler).
- `make web`, `make lint` and `make test` not run by the reviewer; CI ran them green.

## Found on the way

- `tests/ui/test_providers_section.py::test_the_section_shows_the_last_rows_at_once`
  fails under local load, on main and on the branch alike (build report); green in CI.
  Left to the supervisor.
