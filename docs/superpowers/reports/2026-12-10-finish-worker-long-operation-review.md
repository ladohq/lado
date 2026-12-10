# LAD-388 finish-worker-long-operation: review report

Pull request #438 `feature/lad-388-finish-worker-long-operation` → `main`. Scale: full,
review depth breadth first. Head reviewed: `9eca98b9`. With `LADO_AGENT_API=server`, a
`finish_worker` that takes longer than 2 s answers its operation's id and the front polls
it to the result for up to 120 s instead of being cut at 50 s; a server restart or the
deadline gives the agent a "check list_agents" text and nothing runs twice; a second
finish of the same worker while the first runs is refused. Each of the four CLIs gets a
150 s timeout for LADO's tools in server mode. The default mode does not change.

## Rounds

1. Local, breadth, `origin/main...9eca98b9` (all lenses, architecture against
   AGENTS.md): F1; external 1 (Claude Code GitHub Action, request 15:44:26Z, finished
   15:45:44Z): E1-E4.

External rounds used: 1 of 2. Result: converged.

## Findings

- Declined: F1 (minor): when the call's first write (`state.start_request`) waits on a
  busy lado.db over 2 s and then fails, the front already has its 202; the poll ends in
  "LADO server no longer knows finish_worker's operation; check list_agents" instead of
  the automatic repeat of main. Nothing has run and the text says where to check; a fix
  (the poll resending the call) is a change of the design.
- Refuted: E1 (every path after `start_request` keeps its failure, but `Unreadable`, which
  answers 400 before any 202), E2 (the front turns a 5xx of `finish_worker` into the same
  failure text), E3 (the server answers by `Lado-Wait` minus 0.25 s, before the client's
  socket timeout; `NoAnswer` repeats safely), E4 (the deadline counts from the call's
  start by design D4).

## Checks at `9eca98b9`

- `make lint`: clean. `make test`: 7255 passed, 14 skipped.
- `tests/integration/test_agents.py` and `test_mcp_tool_calls.py`: default mode 43 passed,
  20 skipped; server mode 61 passed, 2 skipped.
- `openspec validate` of the change, of the specs and a trial archive: 100 of 100.
- CI: 33 of 33 checks green, `ci-ok` included.
- Live: the new case (a finish held 70 s by a git hook) on 4 CLIs, developer's run.
- Manual: the checklist in LADO's container (Kilo), on `lado-check` (Ubuntu 22.04, Kilo
  7.8.40, OpenCode 1.19.6, 6 of 6 steps passed, the checklist fixed after it) and on the
  human's macOS 27.2.1 (Claude Code 2.1.341, 6 of 6 passed: a finish held 55 s got its
  result, each of three kills ended in "restarted during" after about 5.6 s and the repeat
  did the work once, a quick finish took 0.21 s).

## Residual risk

- F1: a busy lado.db over 2 s on the call's first write ends in "check list_agents"
  rather than a repeat.
- Codex's `tool_timeout_sec` is written as `150.0`; Codex waits 200 s and more without it,
  so the live run does not prove the key itself (checked by hand with the value 20).
- `lado finish` from the CLI or the UI in another process is not guarded by the
  one-finish-at-a-time rule (design D5).
- Found on the way: the container test
  `test_a_container_killed_without_its_stop_resumes_its_sessions` is flaky (red on one
  push, green on the next; not in this work).
