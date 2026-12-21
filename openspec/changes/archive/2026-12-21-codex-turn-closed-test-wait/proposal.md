Task: LAD-430

## Why

`tests/smoke/test_hook_waits.py::test_codex_kills_an_interrupt_hook_at_its_limit_before_the_next_prompt[codex]`
failed once on main (CI run 50811748975, job `smoke macos-latest codex`, Codex 0.162.0):
`timed out after 30s waiting for the approval dialog`, the supervisor `busy`; the next main
run was green.

Cause, from the run's evidence (the kept Codex home: `sessions/**/rollout-*.jsonl`, and
LADO's log):

| UTC | what |
|---|---|
| 13:37:59.121 | Codex's `task_started` of turn `…c331`, LADO's first input |
| 13:37:59.379 | the model's `done`, the turn's last agent message |
| 13:37:59 | LADO: `idle` (Codex's Stop hook ran; it reports before its process exits) |
| 13:37:59.639 | the test's `SMOKE-RUN-TOOLS`, recorded as a user message of the same turn `…c331` |
| 13:37:59 | LADO: `busy` (UserPromptSubmit of that line) |
| 13:37:59.642 | `task_complete` of turn `…c331`, `last_agent_message: "done"`; no model request with `SMOKE-RUN-TOOLS` follows |

Codex runs its Stop hook before it closes the turn. LADO marks the agent idle while that
hook runs, so for the rest of the hook's life LADO shows idle while Codex is still in its
turn. `codex_tools_turn` waits for LADO's idle and types its prompt at once; typed in that
window, Codex takes it into the ending turn, closes the turn and never sends it to the
model, so no approval dialog comes and no Stop follows. The same wait-then-type is in
`test_smoke.py`'s `codex_session` (its callers type `/model` or a prompt next).

The same window touches LADO's own delivery: a message typed into an idle Codex agent within
it is confirmed but never answered, and the agent stays `busy`. The human decided to fix only
the test here and to treat LADO's side as a task of its own, LAD-431 (see Out of scope).

### Options weighed

- A (taken): before typing, the tests wait, bounded, until Codex itself has closed its turn:
  in the agent's newest journal the last of `task_started` / `task_complete` is a
  `task_complete`. A state Codex writes, not a guess at time. Long-term cost: the tests read
  Codex's journal format, which LADO already reads (`codex._newest_journal`,
  `Provider.failed_turn`) and the smoke already holds; a pin that changes it turns the smoke
  red at once, not flaky.
- B: a pause after idle (e.g. 1 s), or a longer timeout for the dialog. A blind guess:
  a slow runner's hook outlives any pause, and a longer timeout waits for a dialog that never
  comes. Long-term cost: the same flake later.
- C: retype the prompt when no dialog shows. Hides the very swallow the test should not
  meet, and tests of hook timing get a second, untimed turn. Long-term cost: blurred evidence.

## What Changes

- `tests/real_clis.py`: a helper `codex_turn_closed(session, agent)`: true when the agent's
  newest Codex journal (`codex._newest_journal(base.config_dir(agent))`) exists and the last
  `task_started` or `task_complete` event in it is a `task_complete`; whole lines only.
- `tests/smoke/test_hook_waits.py`, `codex_tools_turn`: after the wait for idle, a bounded
  wait for `codex_turn_closed`, with a comment saying why (Stop runs before the turn closes).
  The PermissionRequest, PostToolUse and Interrupt tests of Codex get it through that helper.
- `tests/smoke/test_smoke.py`, `codex_session`: the same wait after "the first turn's end".
- Patch-level only, and not a release item of its own: tests only, users see nothing, so no
  CHANGELOG.md line, no API, schema, MCP, CLI or UI change.

## Scope

- `tests/real_clis.py`, `tests/smoke/test_hook_waits.py`, `tests/smoke/test_smoke.py`, and
  `BACKLOG.md` for findings on the way.

## Out of scope

- LADO's own delivery into a Codex agent inside that window (idle set at Stop, the turn not
  yet closed): a product change in message delivery right before the 0.52.0 RC; the human
  chose a task of its own for it.
- The Interrupt test's own "next prompt" after Esc: there the turn's end is Interrupt, and
  when Codex takes the prompt is what the test measures.
- A longer timeout, a pause, retries inside pytest (Options B and C).
- The Claude Code tests of the file: Claude Code's turn end is not the subject of this
  evidence.

## Acceptance criteria

- AC-1: `codex_tools_turn` and `test_smoke.py`'s `codex_session` type nothing into the
  Codex agent until its journal shows the turn closed (the bounded wait, 30 s, with its
  `what` naming Codex's turn).
- AC-2: `codex_turn_closed` has unit tests on journal lines written by the test (no real
  Codex): no journal, a turn started and not closed, a turn closed, a closed turn followed by
  a new `task_started`, a last line still being written.
- AC-3: no timeout of the file grows, no pause or retry is added.
- AC-4: `make lint`, `make test`, and CI's smoke cells of Codex (Linux and macOS; the pull
  request changes `tests/`, off ci.yml's skip list) green; the build report names that the
  smoke runs only in CI. The pull request's description gives the cause as in Why.

## Impact

- Test files only (see Scope); `BACKLOG.md` for findings on the way.
- No delta (`skip_specs` in `.openspec.yaml`): no behaviour rule changes; archived with
  `--skip-specs`.
