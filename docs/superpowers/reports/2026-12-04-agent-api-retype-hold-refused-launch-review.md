# LAD-372 agent-api-retype-hold-refused-launch: review report

Pull request #418 `feature/lad-372-retype-hold-refused-launch` → `main`. Scale: full.
Head reviewed: `130299c1`. In server mode a message is no longer typed again while
`lado server` is down or for up to 60 s after its start until the agent is heard; in both
modes a launch whose hooks LADO refuses (its key gone or unreadable, or its API version not
served with a valid token) is marked: its messages fail at once, the senders are told, the
agent waits with the reason and one feed notice names the way out (`lado stop`, then
`lado start`). An agent's own error reports (`POST /errors`) go to the journal only.

## Rounds

1. Local, breadth, `origin/main...74d2c71e` (spec, tests, silent failures, comments and
   docs, types and invariants, general, architecture against AGENTS.md, plus a manual read
   of the diff): findings F1-F4; R1-R4 refuted.
2. Local, precision, `74d2c71e..130299c1`: F1 and F3 fixed, no new finding.
3. External 1, Claude Code GitHub Action (request 15:29:43Z, finished 15:31:25Z): no
   blockers, no requested changes. It read every changed source file, not the spec, tests
   or docs (it checked the spec against the pull request's description). Of its five notes
   one became F5, three were refuted (R5-R7), one repeated F2. Same model family as the
   kit's agents: "nothing found" weighs accordingly.

External rounds used: 1 of 2. Result: converged.

## Findings

- Fixed: F1 (important), 130299c1: a marked launch's hooks were taken again once its key
  file came back, so the agent left `waiting` and failed typed messages went back to
  `pending` after their senders were told "not delivered". `agent_api._marked` in
  `hook_event` and `hook_done` now makes them change nothing until the next launch; test
  `test_a_marked_launch_s_hooks_change_nothing_when_its_key_is_back`, seen red first.
- Fixed: F3 (minor), 130299c1: step numbering in the proposal replaced by plain words.
- Declined: F2 (minor): any `OSError` reading the key (EMFILE, EIO) marks a healthy launch
  for good. Matches the spec's "gone or cannot be read"; rare; the notice names the way
  out. The external reviewer agreed. Left to the human.
- Declined: F4 (minor): two long lines in the docs; the project has no line-width rule.
- Declined: F5 (minor): a marked launch ignores its own session-end hook too, so an agent
  whose window stays open keeps `waiting` until `lado stop`. A closed window is caught by
  the session loop; before F1 these hooks were refused anyway.
- Refuted: R1, `run.running()` in the sweep does not block the server's start (`serve`
  waits for its lock). R2, the mark's query costs 0.1 ms on 3238 events (reverse scan,
  LIMIT 1). R3, `lado mcp` refusals are checked only at start and in `tool_set`/`ready`.
  R4, no notification recursion when the lead is refused. R5, every other `queue_message`
  runs at a launch (which clears the mark) or in a hook (which a marked launch ignores).
  R6, recording the mark under the headers' names was accepted in D4 and needs the key gone
  and the key id and launch matching the record. R7, the unbounded hold with no server is
  the design's accepted risk, closed by starting the server on demand (out of scope).

## Checks on 130299c1

- `make lint`: clean. `make test`: 6915 passed, 14 skipped.
- Integration (`test_refused_launch`, `test_server_outage`, `test_agents`,
  `test_hook_events_server`): in-process 46 passed, 12 skipped; server mode 55 passed,
  3 skipped.
- `openspec validate agent-api-retype-hold-refused-launch --strict`: valid; trial archive
  99 passed.
- CI: `ci-ok` SUCCESS.

## Residual risk

- The manual checks on macOS (the human, Claude Code) and on lado-check (the lead, Kilo
  and OpenCode) were not run in review.
- Live tests last ran 4/4 on c8df58b1 (≈ $0.135), before the F1 fix; the fix is one check
  of the mark in the server half, covered by unit and integration tests.
- The external reviewer did not read the tests, spec or docs.
- The flake `test_a_queue_is_read_when_the_socket_is_made_again` fails on `main` too; its
  task is the lead's call.
