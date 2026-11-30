## 1. Red first

- [ ] 1.1 `tests/ui/test_first_run_guide.py`, `add_the_server` with `phone=True`: slow the
  page's CPU 6 times (`context.new_cdp_session(page).send("Emulation.setCPUThrottlingRate",
  {"rate": 6})`; Chromium only, as every UI test here) from just before the press on Add
  server (the `model-server-add` marker) until the phone's `apart` checks of Add server and
  Key have passed, then back to 1, in a `try`/`finally` so a failure leaves no slowed page; a
  comment names why (LAD-329: the form's growth that a slow device sees between two renders).
  The 40×50 ms wait for `apart` stays: the scroll legitimately comes a frame after the growth.
  After Add server is pressed and the step "Choose a model" shows, the scroller of the form
  (`.content` on a phone) has its bottom padding as before the step (AC-4). Check, with the
  web UI built from main (`cd web && npm run build`): `for i in $(seq 40); do uv run pytest
  -m ui -n0 -p no:cacheprovider
  "tests/ui/test_first_run_guide.py::test_the_main_path_on_a_phone" > "$TMPDIR/red-$i.log"
  2>&1 || echo "red $i"; done`, at least one red run, the count recorded in the build
  report (AC-1).

## 2. The fix

- [ ] 2.1 `web/src/guide/Guide.tsx`, `useRoom(placed, target)`: no read of the page and no
  write of a ref during render. One `useLayoutEffect` without dependencies, run after every
  commit, measures the target (`shownRect`) against the placed card and, when a card at the
  edge (`side === "edge"`) overlaps it: adds the room (`Math.ceil(placed.h + MARGIN)`) as the
  scroller's bottom padding when none is added yet or the card grew, restoring the scroller's
  own padding before adding the larger one; then scrolls the target's end clear of the card
  by the rule of today (the field in use, else the target's top, stays in sight), at most once
  per card edge and target height (a ref of the last pair scrolled for, so a person's own
  scroll is not fought). A `useEffect` keyed on the target restores the scroller's own
  padding when the step ends. The hook's comment says why it measures only after a commit
  (React throws away a render whose state ended unchanged but keeps its dependencies;
  LAD-329). Check: 1.1's loop on the fix, 40 of 40 green (AC-1).

## 3. Documents

- [ ] 3.1 CHANGELOG.md, `## 0.49.1 (unreleased)`, `### Fixed`: a bold title and at most
  three lines in the user's words, e.g. "**On a phone, the guide no longer hides Add server
  under its card.** When Model servers' form grew under the guide's card on a slow phone, the
  form now scrolls clear of it as it does elsewhere." Check: docs/release.md's rules.
- [ ] 3.2 `openspec validate guide-form-scroll-after-commit --strict` and the trial archive
  in a copy with `--skip-specs` (`.lado/sdlc.md`, Checks) pass.

## 4. Checks and proof

- [ ] 4.1 `test_the_main_path_on_a_phone` with the fix, unslowed but for 1.1's part, 20 runs
  in a row by the loop of 1.1 (`seq 20`): 20 of 20 green; the count and the result of 1.1
  and 2.1 go into the pull request's description (AC-1, AC-2).
- [ ] 4.2 `uv run pytest -m ui tests/ui/test_first_run_guide.py`, `make web`, `make lint`
  green; CI's `ci-ok` green (AC-3).
