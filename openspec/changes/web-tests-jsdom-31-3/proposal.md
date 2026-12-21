Task: LAD-418

## Why

Dependabot's web group (PR #460) raised jsdom 31.0.1 → 31.3.0, and the job `web` (vitest)
failed 10 tests in 5 files. `@dependabot ignore jsdom` on #460 let the rest of the group go
on; jsdom has not been offered since. Reproduced locally with jsdom 31.3.0 (vitest 5.1.1 and
5.1.2 alike): the same 10 failures, two unrelated causes, both in the test environment; no
defect of the UI.

1. **Pointer capture (8 tests: `Splitter`, `ArtifactPanel`, `WaitingCard`).** Since jsdom
   31.2 (31.2.0 alone gives these 8), `Element.setPointerCapture` exists and, as the
   Pointer Events spec says, throws `NotFoundError` for a pointer that is not active. jsdom
   counts only the mouse, pointer id 1, as active (`Element-impl.js`, `MOUSE_POINTER_ID`).
   The tests press a separator with `fireEvent.pointerDown(…)` and no `pointerId`, which
   makes a `PointerEvent` with id 0, a pointer no browser has; `Splitter.tsx`'s `drag`
   throws at `setPointerCapture` before it listens for the moves, so the drag does nothing.
   Before 31.2 jsdom had no `setPointerCapture`, and `Splitter.tsx` calls it with `?.`
   ("jsdom has none"). In a browser the pointer of a `pointerdown` is always active, and the
   UI e2e tests drag these edges in Chromium: the product is not at fault.
2. **Blob bytes (2 tests: `connection`, `Flows`).** vitest's jsdom environment gives
   `URL.createObjectURL` a bridge that reads a jsdom Blob's bytes through jsdom's internal
   module `lib/generated/idl/utils.js`; jsdom 31.3 renamed it (`webidl2js-api.js`), so the
   bridge throws "Vitest cannot read the bytes of a jsdom Blob" when a test attaches a file
   (`attachFiles.tsx` makes the chip's thumbnail). A vitest bug: vitest-dev/vitest#12288,
   fixed by vitest-dev/vitest#12353, merged 2026-12-21, in no release yet (latest 5.1.2,
   5.2.0-beta.3). The other tests that attach files stub `URL.createObjectURL` themselves
   (`Composer`, `WaitingCard`, `attachFiles`); these two do not.

### Options weighed

Pointer capture:

- A (taken): the drag tests press with the mouse's pointer id, `pointerId: 1`, as a browser
  does. The tests then run jsdom's real `setPointerCapture`, and a future jsdom that checks
  more still sees what a browser sends. Long-term cost: none; one field per press.
- B: a no-op `setPointerCapture` for the whole suite in `src/testSetup.ts`. Hides the
  capture call from every test, and the tests keep sending a pointer no browser has.
- C: `try`/`catch` around `setPointerCapture` in `Splitter.tsx`. A product change for a
  test-only cause; a drag that silently loses its capture in a browser would go unseen.

Blob bytes:

- D (taken): `src/testSetup.ts` gives the suite a default `URL.createObjectURL` (a
  `blob:` URL by a counter) and `URL.revokeObjectURL` (no-op), among "what jsdom lacks":
  jsdom itself has neither, the bridge is vitest's, and no test reads a thumbnail's bytes.
  Tests that check the URLs keep their own stubs, which replace the default. Long-term cost:
  none; it stays right after vitest's fix.
- E: wait for a vitest release with #12353, then raise jsdom and vitest together. Unknown
  date, plus Dependabot's 7-day cooldown; the task is due before the 0.52.0 RC.
- F: stub it in the two failing tests only. Every future test that attaches a file would
  hit the same bug until vitest's release.

The ignore: it lives in Dependabot's state, not in `.github/dependabot.yml` (no `ignore`
there), so it is lifted with the comment `@dependabot unignore jsdom` on a Dependabot pull
request of the web group (#460).

## What Changes

- `web/package.json` and `web/package-lock.json`: jsdom `^31.3.0` (31.3.0 locked).
- `web/src/Splitter.test.tsx`, `web/src/ArtifactPanel.test.tsx`,
  `web/src/WaitingCard.test.tsx`: each `fireEvent.pointerDown` on a separator that has no
  `pointerId` gets `pointerId: 1`; the comment above the capture test no longer says jsdom
  has no capture. The capture test keeps its own `setPointerCapture` and id 7.
- `web/src/Splitter.tsx`: `separator.setPointerCapture(event.pointerId)` without `?.` and
  without the comment "jsdom has none" (every browser and jsdom 31.2+ have it).
- `web/src/testSetup.ts`: the default `URL.createObjectURL` / `URL.revokeObjectURL`, with a
  comment naming vitest-dev/vitest#12288.
- Dependabot: `@dependabot unignore jsdom` on #460; Dependabot's answer confirms it.
- Patch-level, and not a release item: dev dependencies and tests only, users see nothing;
  no CHANGELOG.md line, no API, schema, MCP, CLI or UI change, no `docs/design/ui.md` change.

## Scope

- The files above, `BACKLOG.md` for findings on the way, and the comment on #460.

## Out of scope

- A product change for either cause (Option C): no UI defect; the build stops and says so if
  a drag or an upload turns out broken in a browser.
- Raising vitest: 5.1.2 does not fix the Blob bridge; the next Dependabot run raises it.
- Other `pointerDown` calls (`ModelPicker`, `Tooltip`, `useScrollAnchor`): they press no
  separator, nothing captures, they pass.
- An `ignore` in `.github/dependabot.yml`: none is needed.
- Pinning jsdom below 31.3: the task's goal is the current jsdom.

## Acceptance criteria

- AC-1: with jsdom 31.3.0 locked, `make web` is green (stale-types check, tsc, vitest: no
  failed test, build).
- AC-2: no test sends a separator press without `pointerId`; `Splitter.tsx` calls
  `setPointerCapture` plainly; the suite has no no-op `setPointerCapture`.
- AC-3: `src/testSetup.ts` gives the default `URL.createObjectURL` / `revokeObjectURL` with
  its reason; the tests that stub them still pass.
- AC-4: `uv run pytest -m ui` of the drag tests (`tests/ui/test_layout.py`,
  `tests/ui/test_artifacts_tab.py`, `tests/ui/test_chat.py`) green: the drags work in
  Chromium.
- AC-5: Dependabot confirms `@dependabot unignore jsdom` on #460 (its reply, or
  `@dependabot show jsdom ignore conditions` listing none); the build report quotes it.
- AC-6: CI (`ci-ok`) green on the pull request.

## Impact

- Dev dependencies and web tests; one line of `Splitter.tsx` with no change of behaviour.
- Version: none of its own (patch level; no user-visible change).
- Providers: none.
- No delta (`skip_specs` in `.openspec.yaml`): no behaviour rule changes; archived with
  `--skip-specs`.
