Task: LAD-329

## Why

On a phone, the first-run guide's step "Name, address and key" sometimes leaves its card over
Model servers' **Add server**: the form grows under the card once the server answers that it
needs a key, and the guide does not scroll the form's end clear of the card as it should
(first-run-guide, "A hint stands beside its target", scenario "A form grown under the
card"). CI caught it once in `tests/ui/test_first_run_guide.py::test_the_main_path_on_a_phone`
(job ui (4), run 46300869982, the merge of PR #373, which did not touch `web/`): the card at
y 591 over Add server at 586.9, still so after the test's 2 s wait; a rerun was green.

It is not the test measuring too early: the test already waits 2 s, and the state it saw stays
for good. Locally the same state shows in 4 of 12, 2 of 24 and 2 of 40 runs with the browser's
CPU slowed 6 to 8 times (Chrome DevTools' CPU throttling), and never without it in 10 runs.

Cause: `useRoom` (`web/src/guide/Guide.tsx`) measures the form during React's render (the
card over the form, the form's height) and hands the result to two effects as their
dependencies, keeping the room it adds in a ref written during render. Render is supposed to
be pure, and React relies on it: when the step card's own state update ends in the same value
(`usePlacement`'s `setPlaced` returning the placement it had), React renders the card, finds
nothing changed and throws that render's effects away, yet keeps its dependencies. When that
discarded render is the first to see the grown form, the next real render carries the same
measurements, React sees unchanged dependencies, and neither the room under the form nor the
scroll ever happens. Traced in the slowed browser: the render that sees the form grown (402 px,
the card over it) is followed by a commit whose effects do not run; with the effects made layout
effects the same render still skips them. A slow machine makes the form's growth land between
the card's commit and that extra render, hence the rare failure. The pattern was named in the
first-run guide's review (E9, "`useRoom` writes a ref during render") and declined then.

Options weighed:

- A (taken): measure in a layout effect that runs after every commit, nothing read from the
  page during render; what was already done (the room added, the card's edge and the form's
  height last scrolled for) kept in refs written only by that effect. Every commit, the
  discarded renders' too-late ones included, sees the page as it is, so a growth is acted on at
  the next commit, which the guide's refresh on any change of the page brings. Long-term cost:
  one hook rewritten, no new mechanism; it follows React's rule, so no other React update can
  break it again. Checked: 0 of 40 slowed runs fail with it.
- B: stop the card's extra render (`setPlaced` with a value instead of an updater, compared
  first). It removes the one discarded render seen today, but the render stays impure: any
  other bail-out (a future state of the card, a React update) brings the flake back.
- C: make the test wait longer or scroll by itself. The state it sees is final, so waiting
  helps nothing, and scrolling in the test would hide a defect a person on a slow phone meets:
  Add server under the card.

## What Changes

- The guide's step card on a phone scrolls a form that grew under it clear of the card on
  every device, slow ones too: `useRoom` measures after each commit, never during render.
- The phone's browser test slows the CPU while the server form grows, so CI meets the slow
  case it missed; it stays as it is otherwise.
- CHANGELOG.md gets a line under `### Fixed` of `## 0.49.1 (unreleased)`. A patch: a fix, no
  new tool, option or schema change.
- No rule changes: the living spec already says the form's end is scrolled clear of the card,
  so the change has no delta (`skip_specs`).

## Scope

- `web/src/guide/Guide.tsx` (`useRoom` and its comment), `tests/ui/test_first_run_guide.py`
  (the phone test), CHANGELOG.md.

## Out of scope

- `usePlacement`'s extra render (option B): harmless once no render reads the page; changing
  it would hide the cause, not remove it.
- Other render-time reads of the guide (`shownRect` for the dim and the ring, the hint chosen
  by the markers on the page): they feed what is drawn, not an effect's dependencies, and the
  guide's own state always changes on its refresh, so no render of theirs is thrown away; no
  failure is known.
- A unit test in vitest: jsdom has no layout and does not reproduce React throwing a render
  away on the timing that matters; the browser test is the lowest layer that catches it.
- `docs/design/ui.md` and the openspec specs: the behaviour they describe does not change.
- The desktop path: the card there stands beside the form and never takes the edge over it.
- A pytest plugin for repeats (`pytest-repeat`, which the task's `--count 20` assumes): the
  repeat runs of the proof are a shell loop; one check of a flake needs no new dependency.

## Acceptance criteria

- AC-1: On a phone (390×844), with the browser's CPU slowed 6 times while the server form
  grows, the step's card never covers Add server or Key once the form has grown: the phone's
  browser test, slowed so, is red on main in at least one of up to 40 runs and green in 40 of
  40 with the fix.
- AC-2: `test_the_main_path_on_a_phone` passes 20 of 20 times in a row with the fix, the run
  count and result written in the pull request.
- AC-3: The rest of the guide is unchanged: `tests/ui/test_first_run_guide.py` whole, the
  guide's vitest suites (`make web`) and `make lint` are green, and so is CI's `ci-ok`.
- AC-4: Once the step ends (Add server pressed, Cancel, the guide closed), the room added
  under the form is gone: the page's scroller has its own bottom padding again.
- AC-5: CHANGELOG.md says so; `openspec validate guide-form-scroll-after-commit --strict` and
  the trial archive (`--skip-specs`) pass.

## Impact

- Users: on a slow phone the guide no longer hides Add server under its card while they fill
  Model servers' form; nothing else changes.
- Specs: none.
