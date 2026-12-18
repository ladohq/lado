# LAD-398 queue-notice-tells-late-from-down: review report

Pull request #453 `hotfix/lad-398-queue-notice-late-from-down` → `main`. Scale: hotfix,
review depth precision, widened to a breadth pass for `agent_client.py`,
`server/agent_socket.py` and `agent_queue.py` (the hook's path to the server). Head
reviewed: `0b9d8aaa`. In `server` mode a queued entry says why it waits (`late`,
`starting`, `unreachable`; none read as `unreachable`); the feed's "could not be reached"
notice counts only `unreachable` and dropped entries; a hook that finds a server starting
tries again within its own budget, a notification's 2 s included.

## Rounds

1. Local, breadth over `origin/main..0b9d8aaa` (correctness, the cause table row by row,
   the `_attempts` budget arithmetic, the notice's `_noticed` memory, tests vs spec, docs
   vs code, architecture against AGENTS.md): F1.

External round 1 (Claude Code GitHub Action) on `origin/main..0b9d8aaa`: read the four
`src/` files, not the docs, openspec files or tests; no blocker, F2-F6.

External rounds used: 1 of 1 (hotfix cap). Result: converged.

## Findings

- Confirmed, fixed: none.
- Refuted: F5 (the notice's n and k shrink to the `unreachable` entries of a mixed batch:
  the spec asks for exactly this, scenario "Late and unreachable in one batch"), F6 (an
  earlier server refuses the new `cause` field: documented in docs/design/agent-api.md, a
  way back stops sessions and drops queues unread).
- Declined, all minor:
  - F1: on Linux a full AF_UNIX backlog fails a connect at once with EAGAIN, so it reads
    as `unreachable`, not `late` as the comment at `agent_client.py` and the doc say; the
    listener's backlog is 128.
  - F2: a held server lock with no socket (a running server whose socket is gone) reads
    as `starting`, so each notification spends its 2 s and the notice comes after 60 s;
    design D3, and the server's 2 s check makes the socket again.
  - F3: a recycled pid of the started server reads as `starting`; bounded by the budget
    and the 60 s rule.
  - F4: every 503 but `server stopping` maps to `late`; every such 503 the server sends
    today means busy and up.

## Checks

- `make lint`: clean. Unit tests of the changed modules: 499 passed.
- `-m integration` changed files: 25 passed in `server` mode (3 skipped, default-mode
  tests), 3 passed in the default mode.
- `openspec validate queue-notice-tells-late-from-down --strict` and the trial archive
  green; after the archive `openspec validate --specs --strict`: 100 passed.
- CI on `0b9d8aaa`: `ci-ok` green.
- Live (four CLIs) and the hook's timing (median of 20, within +10 %): by the build
  report, about $0.235; not rerun by the reviewer. The negative tests' red on main: from
  the pull request's log, not rerun.
- Manual checklist: the developer in LADO's container passed; `lado-check` (Kilo,
  OpenCode) and the human on macOS (Claude Code) were still ahead at the merge (task 4.5).

## Residual risk

- Not run locally: the full unit, integration, UI, container and smoke suites (CI ran
  them green).
- Out of scope by design: a hook whose started server died before it listened starts no
  second one and queues as `unreachable`; an agent without LADO_HOME reads a starting
  server as `unreachable`; no notice of its own for a late answer.
- Found on the way: none.
