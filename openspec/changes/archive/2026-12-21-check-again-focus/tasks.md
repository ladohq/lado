## 1. Red first

- [x] 1.1 The red run of the existing vitest test "Check again of a list that reads now hands
  the focus to the field" (`web/src/ModelCards.test.tsx`, unchanged) on `main`'s code under
  CPU load, repeated until it fails with the focus on `<body>` (the task saw 1 in 300-600;
  e.g. `--repeat`/a loop of runs with a CPU hog of one process per core). Check: the command,
  the run count and the failure in the build report. When no red comes within 2000 runs, say
  so in the build report and go on: the cause is traced, the fix removes it by construction.

## 2. The hand-off without effect order

- [x] 2.1 `useModelChoices` (`web/src/ModelPicker.tsx`): `read` returns
  `Promise<ModelChoices | null>`: the answer when it is the latest read, `null` when it failed
  or a later read replaced it; never rejects; the state updates as before; `ModelRead`'s type
  and comment say so (design D1). Its other callers keep ignoring the result. Check: `make web`
  (tsc, vitest) green.
- [x] 2.2 `Picker` (`web/src/CliDefault.tsx`): Check again of the list awaits `read(true,
  builtin ?? "")` and sets `handOn` when the answer is not `null` and its `check?.kind` is not
  `warn` (design D2); the ref `checkedList` and its effect are removed. Check: 1.1's test green,
  then the same loaded repeat as 1.1, at least as many runs as the red took (2000 when 1.1 found
  no red), all green; the command and counts in the build report.

## 3. Changelog and the regression run

- [x] 3.1 CHANGELOG.md under `## 0.52.0 (unreleased)`, Fixed: Check again in the model
  settings now always hands the focus to the model field when the list reads. Check: read
  against docs/release.md's rules for an item.
- [x] 3.2 The regression run: `make lint`, `make test`, `make web`, `uv run pytest -m ui
  tests/ui/` files that cover the model settings page (`grep -l "Check again\|model" tests/ui`),
  `openspec validate check-again-focus --strict` and the trial archive. Check: the numbers in
  the build report.
