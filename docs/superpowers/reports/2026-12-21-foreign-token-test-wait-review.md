# LAD-422 foreign-token-test-wait: review report

Pull request #467 `fix/lad-422-foreign-token-test-wait` → `main`. Scale: tweak. Head
reviewed: `5bdbec4b`. `test_a_hook_with_another_agent_s_token_changes_nothing` now waits,
before its `before` snapshot, until the "pause" message (lado → supervisor) is `delivered`
and the fake agent's pause began. Cause, checked in the code: the turn-start hook
(`hooks.py`, `PROMPT_SUBMIT`) sets the agent busy first and confirms the typed messages in a
write of its own, so a snapshot taken at "busy" could fall between the two writes. The
product is not at fault; the comparison still covers statuses and every message field.

## Rounds

1. Local, precision, over `origin/main...5bdbec4b`, checked against the change (no delta,
   `skip_specs`): no findings. External round 1 (Claude Code GitHub Action, read the test
   hunk, BACKLOG.md, `hooks.py`, `state.py`, `agent_helpers.py`, `fake_agent.py`; not the
   openspec files): no blocking findings; two notes marked "no action needed".

External rounds used: 1 of 1. Result: converged; CI on `5bdbec4b` green.

## Findings

- Confirmed: none. Refuted: none. Declined: none.

## Checks

`make lint` green; the test with `-m integration -n0` passed in both `--agent-api` modes
(inprocess, server); `openspec validate foreign-token-test-wait --strict` valid. PR CI
(run 50808987790): 39 checks pass, `ci-ok` green.

## Residual risk

- The reproduction under probes (0.5 s between `set_status` and `confirm_sent` in
  `hooks.py`, 1 s in `agent_token.refused`: old test red, new green, both modes) was run by
  the developer only; the reviewer's read-only role could not repeat it.
- 20 runs per mode under load: the developer's counts (inprocess 20/20; server 18/20 then
  20/20, the two failures in the fixture's server start, recorded in BACKLOG.md).
- `make test` not rerun by the reviewer (test-only change; CI ran it green). Live tests not
  needed: no change in `src/`.
