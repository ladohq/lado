Task: LAD-421

## Why

On the model settings page, a CLI whose built-in default LADO cannot check shows the warning
`⚠ LADO cannot check <model>…` under its field with `Check again`. When Check again finds the
list readable, the warning and its chip go and the focus should move to the field
(`docs/design/ui.md`: "A chip that goes hands the focus to the field"). Sometimes it does not:
the focus falls to the page (`<body>`) and a keyboard user loses their place.

Symptom: `web/src/ModelCards.test.tsx`, "Check again of a list that reads now hands the focus
to the field", fails under CPU load about once in 300-600 runs with the focus on `<body>`
(found while reproducing the flake LAD-415, CI run 50556049742).

Cause, traced: `Picker` in `web/src/CliDefault.tsx` hands the focus on from a passive effect
(deps `[list.reading, check?.kind]`) that reads a ref, `checkedList`, which Check again sets.
When the render that shows the warning is committed but its passive effect has not run yet, a
click on Check again sets `checkedList = true`; React flushes the pending effect before it
handles the click's update, and that effect sees `checkedList = true`, `reading = false`,
`kind = "warn"`: it clears the flag and does not hand the focus on. When the read then ends,
the flag is already clear, so nothing moves the focus. The hand-off depends on the order of
effects and the click.

Options weighed:

- A (taken): `read` of `useModelChoices` returns a promise of what the read found (`null` when
  it failed or a later read replaced it); Check again awaits it and hands the focus on when
  the answer leaves no `warn` for the default, as the server's Check again (`askServer`)
  already does with its probe. The ref and the effect go. Long-term cost: one return value
  more on a hook, the other callers ignore it; the two Check again buttons of the row follow
  one pattern; no timing left to break.
- B: keep the effect and make the ref a token that only clears after the effect has seen
  `reading` turn true. Rejected: still rests on which renders and effects React runs and in
  what order (a fast answer may batch `reading` true and false into one commit), so the same
  class of flake stays possible.
- C: move the hand-off into `useModelChoices` with a callback on settle. Rejected: the hook
  serves three owners (`CliDefault`, `ModelPicker`, `LaunchModel`) that do not move the focus;
  a callback for one of them widens a shared hook for no gain over A.

## What Changes

- `web/src/ModelPicker.tsx`, `useModelChoices`: `read` returns `Promise<ModelChoices | null>`,
  resolved with the answer when it is the latest read, with `null` when it failed or a later
  read replaced it; it never rejects. State updates stay as they are.
- `web/src/CliDefault.tsx`, `Picker`: Check again of the list awaits `read` and, with an
  answer whose `check` is not `warn`, sets `handOn`; the ref `checkedList` and its effect are
  removed.
- Tests: the existing vitest test is the red test (red under load before, green after).
- CHANGELOG.md under `## 0.52.0 (unreleased)`, Fixed.

What the user sees: after Check again finds the list readable, the focus is always on the
model field, however soon after the warning showed the button was pressed.

## Scope

- `web/src/CliDefault.tsx` (`Picker`), `web/src/ModelPicker.tsx` (`useModelChoices`).
- Tests: `web/src/ModelCards.test.tsx` (unchanged; used as the red test).
- CHANGELOG.md.

## Out of scope

- The server's Check again (`askServer`): it already hands the focus on from its own await.
- The flake LAD-415 (the same test taking over 10 s): its own task, run task/lad-401, which
  leaves `ModelCards.test.tsx` untouched.
- `docs/design/ui.md`: it already states the rule ("A chip that goes hands the focus to the
  field"); the code now keeps it.

## Impact

- Version: patch (a fix; no CLI, MCP tool, API or schema change).
- Providers: none; the page is the same for every agent CLI.
- Live tests: not needed.
- Specs: `model-settings-page`, the requirement "A list that cannot be read" states the
  hand-off of the focus after Check again.
