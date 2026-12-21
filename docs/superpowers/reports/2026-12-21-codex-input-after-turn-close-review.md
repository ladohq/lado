# LAD-431 codex-input-after-turn-close: review report

Pull request #479 `hotfix/lad-431-codex-turn-close` → `main`. Scale: hotfix. Head
reviewed: `fc7114ee`. Codex 0.162 runs its `Stop` hook before it writes `task_complete`,
so a message typed in that window joined the ending turn and was lost while LADO marked
it delivered. `Provider.turn_open` (False by default; Codex reads its newest journal back
to the latest turn event) now holds a `typed` hand-over in `runtime.hand_over` while the
turn is open; the session loop's sweep types it in once the journal shows the turn
closed, and a backstop of `HOOK_OUTPUT_WAIT` after the agent's latest hook types it in
anyway with one line in `hooks.log`. Claude Code, Kilo and OpenCode keep their path.

## Rounds

1. Local, breadth (spec, tests, silent failures, comments, general/architecture), over
   `origin/main...729c628a`: `turn_open` read only the last 256 KiB of the journal, so a
   turn longer than that read as closed and its message was lost as before (important);
   the pull request conflicted with main in CHANGELOG.md and CI never ran (blocker); two
   minor remarks.
2. Local, precision, over `729c628a..fc7114ee`: both fixes checked, no new findings.
   External round 1 (Claude Code GitHub Action, read `runtime.py`, `providers/codex.py`,
   `providers/base.py`, `fake_provider.py`; not the docs, openspec, tests, BACKLOG and
   CHANGELOG, read locally): no blocker, three minor remarks.

External rounds used: 1 of 1. Result: converged; CI on `fc7114ee` green (`ci-ok`, 39/39).

## Findings

- Confirmed and fixed: the 256 KiB read (fixed in `f9ca7994`: the journal is read
  backwards in 64 KiB chunks to the latest turn event, with tests for a long turn, a line
  longer than a chunk and a turn event cut by a chunk boundary); the conflict with main
  (`7df1323e`, both CHANGELOG entries kept).
- Declined, minor: after a restart of a Codex agent killed mid-turn, the `hooks.log` line
  may show a meaningless wait; a sender held by an open turn gets `queued` with no
  reason; a single line of tens of MB is copied once per chunk; every line back to the
  turn event is parsed on each pass while a message is held.
- Refuted: a malformed older line reading as closed (fails open by design).

## Checks

Round 1 (`729c628a`): `make lint` clean; `make test` 7544 passed, 14 skipped; 12
delivery integration files 168 passed, 3 skipped, one timing flake (passed 2/2 alone,
recorded in BACKLOG.md); inprocess 70 passed; `openspec validate --strict` valid. Round 2
(`fc7114ee`): `tests/test_codex.py` + `tests/test_runtime.py` 581 passed. By the
developer's report: `make test` 7555 passed, 14 skipped; trial archive 102 passed. PR CI
39/39 green.

## Residual risk

- `make test-live` and a local smoke run were not done; the change touches `providers/`
  and `runtime.py`. CI's Codex smoke covers the short-turn window; a long turn on a real
  Codex was not run.
- Found on the way, in BACKLOG.md: two integration tests that a loaded machine fails
  (`test_mcp_tool_calls.py::test_a_spawn_held_by_git_holds_up_no_call_or_hook_of_another_session`,
  `test_session_loop.py::test_the_loop_types_a_swallowed_message_again`).
