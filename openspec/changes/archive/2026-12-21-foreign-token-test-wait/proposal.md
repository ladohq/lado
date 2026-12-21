Task: LAD-422

## Why

`tests/integration/test_hook_events_server.py::test_a_hook_with_another_agent_s_token_changes_nothing`
failed once on main (CI run 50788238837, integration 3.13 inprocess 3, commit 9e82525d) at
`assert after == before`. The only difference: the message lado → supervisor "pause" was
`sent` in `before` and `delivered` in `after`; a rerun passed.

Cause, checked against the code: the supervisor's turn-start hook (`hooks.py`, the
`PROMPT_SUBMIT` branch) first sets the agent busy (`state.set_status`) and only then, in a
transaction of its own, confirms the typed messages it finds in the prompt
(`state.confirm_sent`: `sent` → `delivered`). The test takes `before` as soon as it sees the
supervisor busy, which can fall between those two writes; the confirmation then lands
between the snapshots and looks like a change made by the hook with another agent's token.
The hook with the foreign token is refused before it touches anything (its log line and
journal entry show it), so the product is not at fault: the two writes belong to one hook
run, and their order is the product's, by design ("busy, then what it received").

### Options weighed

- A (taken): before `before`, wait (bounded, `agent_helpers.TIMEOUT`) until "pause" is
  `delivered` and the fake agent's pause began. The whole turn start is then written, and the
  supervisor stays in its pause until the test releases it, so nothing else moves between
  the snapshots. The check stays whole: statuses and every field of every message. Long-term
  cost: none; the test gets no slower when green.
- B: write the busy status and the confirmation in one transaction in `hooks.py`. A product
  change in a module the reviewers treat as risky, for an intermediate state no user sees
  (the chat shows "sent" for a moment). Long-term cost: a wider diff in `hooks.py`/`state.py`
  for no behaviour gain.
- C: compare without the messages' `state`. Weakens the test: a hook that wrongly confirmed
  messages under a foreign token would pass. Long-term cost: a blind spot in the token check.

## What Changes

- In `test_a_hook_with_another_agent_s_token_changes_nothing`, after the wait for the
  supervisor busy, the test also waits until the "pause" message is `delivered` and
  `agent_helpers.paused(SESSION, "supervisor", 1)` holds, with a comment saying that the
  turn-start hook confirms the message after it sets the agent busy. `before`, the foreign
  hook and `after == before` stay as they are.
- Patch-level only, and not a release item of its own: a test only, users see nothing, so no
  CHANGELOG.md line, no API, schema, MCP, CLI or UI change.

## Scope

- `tests/integration/test_hook_events_server.py`, and `BACKLOG.md` for findings on the way.

## Out of scope

- Any change in `src/` (Option B): the order of the two writes is by design and no user sees
  the moment between them. If the build finds the foreign hook itself changing state, it
  stops and says so: that is a product defect and a task of its own.
- Weakening the comparison (Option C), wider timeouts, retries inside pytest.
- Other tests of the file with the same pattern: none found; `send_message` + busy +
  snapshot occurs only here.

## Acceptance criteria

- AC-1: the test waits, bounded, for "pause" `delivered` and the supervisor's pause before
  `before`; the comparison still covers statuses and all message fields.
- AC-2: a probe (a temporary, uncommitted sleep of about 0.5 s between `state.set_status`
  and `state.confirm_sent` in `hooks.py`) makes the old test fail at `after == before` and
  the new one pass, in both agent-API modes.
- AC-3: 20 runs of the test in each mode (`--agent-api inprocess`, `--agent-api server`,
  marker `integration`) under CPU load, all green; the build report gives the counts and the
  load.
- AC-4: `make lint`, `make test`, the changed integration file with `-m integration`, and CI
  (`ci-ok`) green; the pull request's description gives the cause as in Why.

## Impact

- One test file; `BACKLOG.md` for findings on the way.
- No delta (`skip_specs` in `.openspec.yaml`): no behaviour rule changes; archived with
  `--skip-specs`.
