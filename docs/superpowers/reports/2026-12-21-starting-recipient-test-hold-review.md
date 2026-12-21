# LAD-428 starting-recipient-test-hold: review report

Pull request #472 `hotfix/lad-428-starting-recipient-test-hold` → `main`. Scale: hotfix.
Head reviewed: `55b7895a`. `test_a_message_sent_while_the_supervisor_starts_is_delivered`
holds the fake agent's session start with `FAKE_AGENT_START_HOLD`, sends while the
supervisor is `starting` for certain, asserts the reply `queued; supervisor is starting`,
then releases the hold and waits for the delivery as before. The flake was a test race:
the fake agent's session-start hook could run before the send, and the reply `sent` was
true. No product code changed, no CHANGELOG line.

## Rounds

1. Local, precision, over `3916ee67..55b7895a`, checked against the spec (no delta,
   `skip_specs`; design decisions kept; `src/` untouched). External round 1 (Claude Code
   GitHub Action, read `test_agents.py`, `fake_agent.py`, `test_session_loop.py`,
   `BACKLOG.md`; not the openspec files, checked locally): no blocking or important
   findings; one nit on the docstring's wording, one note on tasks.md 2.2 already handled.

External rounds used: 1 of 1. Result: converged; CI on `55b7895a` green.

## Findings

- F1 (local, minor, declined at merge): tasks.md 2.2 asked for 20 green runs in each
  agent-API mode under load; 37 of 40 were green (inprocess 18, server 19). None of the
  three failed at the reply or the hold: a retyped message ran out of attempts, a
  `lado loop` process was left at teardown, the fixture's server did not come up in 15 s.
  Each is in `BACKLOG.md`. The human accepted it at the merge.
- F2 (external, refuted): tasks.md 2.2 already stays unchecked with the counts and causes.
- F3 (external, minor, declined): the new docstring line reads heavily; style only.

## Checks

`make lint` green; `make test` 7526 passed, 14 skipped (developer); `test_agents.py` with
`-m integration`: server 36 passed / 2 skipped, inprocess 38 passed. The hold proved by
the reviewer with a pytest plugin, no file edited: a 3 s pause before `send_message` with
the hold passes in both modes; the same pause without the hold fails at the reply with
`sent`, as on main. `openspec validate starting-recipient-test-hold --strict` and
`openspec validate --specs --strict` green. PR CI: `ci-ok` green.

## Residual risk

- The three load flakes in `BACKLOG.md` may still fail this test now and then under heavy
  overload.
- The external reviewer is of the same model family as the kit's agents; its "nothing
  found" weighs less. The load run was not repeated by the reviewer.
- Live tests not needed: no change to how LADO talks to agent CLIs.

## Found on the way

- `.lado/sdlc.md`, Review traps: the trap "A timeout failure under machine load" names a
  BACKLOG entry P1 "`make check` fails on timeouts" that `BACKLOG.md` no longer has.
