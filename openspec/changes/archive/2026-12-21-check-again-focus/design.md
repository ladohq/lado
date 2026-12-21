## Context

`Picker` (`web/src/CliDefault.tsx`) has two Check again buttons. The server's one
(`askServer`) awaits its probe and hands the focus on from the answer. The list's one
(`askList`) sets a ref and leaves the hand-off to a passive effect on
`[list.reading, check?.kind]`; that effect can run, flushed by React, between the click and the
read's start and clear the ref for good (proposal, Cause). `useModelChoices.read` returns
nothing, so `askList` has no answer to await.

## Decisions

### D1. `read` returns what it found

`read(fresh, model)` returns `Promise<ModelChoices | null>`: resolved with the answer when the
read is still the latest asked (the same test that guards its state updates), with `null` when
it failed (its `problem` set as now) or a later read replaced it. It never rejects, so callers
that ignore the result (`ModelPicker`, `LaunchModel`) leave no unhandled rejection. Reason: the
caller that started a read is the one that knows why; returning the answer lets it act on it
without watching renders. `choose` in `ModelPicker` returns `list.read(...)` from a function
used as `void`; typing stays sound (`void`-returning callbacks accept any return).

### D2. The list's Check again hands on from its own await

`askList` becomes `async`: `const found = await read(true, builtin ?? "")`, then
`if (found !== null && found.check?.kind !== "warn") setHandOn(true)` (`ModelChoices.check` is
of the model asked, here the built-in default). This keeps today's rule:
the warning's chip went (a readable list, or one that now lacks the model, whose own warning
carries a different chip), so the focus goes to the field; a list still unreadable keeps the
chip and the focus on it; a failed or replaced read moves nothing. The ref `checkedList` and its
effect are removed. The click handler wraps it as `() => void askList()`, as `askServer`.
Reason: the same pattern as `askServer`, and no state of React's effect order is read.

### D3. The red test is the existing one, under load

The flake needs a commit whose passive effect has not run when the click lands; jsdom with
vitest reaches that only under CPU pressure, which a deterministic unit test cannot stage
without mocking React's scheduler (testing the mock, not the page). The existing test, repeated
under load, is red before and green after; no new test. Layer: unit (vitest), the lowest that
renders the page.

## Risks

- A late `setHandOn` after the page closed: `read` resolves `null` for a replaced read, and the
  hook's unmount bumps `latest`, so an answer after unmount resolves `null` and sets nothing.
