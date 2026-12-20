# LAD-371 agent-api-hook-queue: review report

Pull request #417 `feature/lad-371-agent-api-hook-queue` → `main`. Scale: full. Head
reviewed: `4f397734`. In server mode (`LADO_AGENT_API=server`) a hook event the server did
not take waits in a queue on disk and is applied once, in order, when the server is back;
the delivery confirmation is separate from the answer, and the feed's notice says how long
the hooks tried and how many events waited.

## Rounds

1. Local, breadth, `origin/main...8937852f`: findings F1-F4; F5 and F6 came from the lead's
   manual check on lado-check (Kilo, OpenCode).
2. Local, precision, `8937852f..4f397734`: F1, F2, F4, F5, F6 fixed; F7 found.
3. External 1, Claude Code GitHub Action (request 12:28:29Z, finished 12:30:13Z): no
   blockers, no confirmed important finding (X1-X4). Every risky code file was under
   `Files read`; tests, docs and openspec were read only by the local rounds. Same model
   family as the kit's agents: "nothing found" weighs accordingly.

External rounds used: 1 of 2. Result: converged.

## Findings

- Fixed: F1 (important), 3e642fa3: a queue entry that could not be applied now did not
  stop its batch, so newer entries and the live request went ahead of it and an agent could
  stay busy for good. A batch now stops at the first entry not applied; a live request gets
  503 `event not processed` until its launch's queue is applied or read.
- Fixed: F2 (minor), 3e642fa3: the 2 s pass could wait up to 25 s on an event a live
  request was processing, holding the launch's lock.
- Fixed: F4 (minor): stale test count in the pull request's description.
- Fixed: F5 (important), 4f397734: the notice's number read as the outage's length while
  it measured how long the hooks tried; new text "its hooks tried for <n> s, <w> of its
  events waited in its queue", with the spec delta, D10, the docs and tests.
- Fixed: F6 (minor): the manual check list of the pull request (pong, Kilo and OpenCode
  specifics, what <n> means).
- Declined: F3 (minor): a queued turn start is dated later than it happened (D7), so a live
  turn end in the last fraction of a second of its retry window can be judged late; exact
  order needs client clocks or a number on each live request. Left to the human.
- Declined: F7 (minor): the pass waits 0 s and counts `event in progress` as a failed read;
  an entry whose event a live request processes for over ~6 s goes to `refused/` with one
  false journal line. Nothing is lost.
- Refuted: X1: a busy database fails a read only after SQLite's 10 s wait, and a launch's
  reads run one at a time under its lock; three counts need ~30 s of a busy database (D6).
- Refuted: X2: the refusal on every Agent API route while the queue is unread is what the
  delta and D5 require.
- Declined: X3 (minor): with no message ids in the answer the printed mark falls back to
  time; no code path produces that today.
- Declined: X4 (minor): `_failed_reads` keeps keys of deleted folders; concurrent writers may
  slightly exceed the entry limit (D3), which reading bounds again.

## Checks on 4f397734

- `make lint`: clean. `make test`: 6876 passed, 14 skipped.
- `tests/integration/test_server_outage.py`: in-process 1 passed / 6 skipped, server mode
  6 passed / 1 skipped.
- `openspec validate agent-api-hook-queue --strict`: valid; trial archive 99 passed.
- CI: 33 of 33, `ci-ok` SUCCESS.
- Manual: the developer's (Claude Code, both modes), the lead's on lado-check (Kilo and
  OpenCode, both modes) and the human's on macOS (Claude Code, both modes) passed.

## Residual risk

- F3 not reproduced on a live server.
- Known limit of the step: a message taken during an outage longer than 15 s may be printed
  again by the session loop; the next step closes it.
- Live tests last ran 4/4 on 35d2cead; the fixes after it touch only `agent_socket.py` and
  texts.
