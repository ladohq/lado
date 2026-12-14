# LAD-403 server-outlives-its-starter: review report

Pull request #447 `hotfix/lad-403-server-outlives-its-starter` → `main`. Scale: hotfix,
review depth precision, widened for the risky diff (the server's start from hooks and
`lado mcp`). Head reviewed: `5c305986`; `7aa512f5` after it adds a BACKLOG entry only.
In `server` mode a server an agent's hook or `lado mcp` started is no longer that agent's
child: a short-lived launcher starts it in a session of its own and exits, so the system
adopts it, and stopping the session whose agent started it leaves it serving the others.
A server that came up and then died is started again at once: the server ends the start's
throttle once it serves.

## Rounds

1. Local, breadth (spec, tests, silent failures, comments/docs, general/architecture;
   types skipped, one dataclass), `5f641766..d76ea356`: F1. External 1 (Claude Code
   GitHub Action): five findings, two merged into F1, plus F2-F4; it read
   `server_start.py`, `server/run.py` and `agent_client.py`, not the tests, docs or
   openspec files, which the local round read.
2. Local, precision, `d76ea356..5c305986`: the `serving` hook in `app.Server`, its place in
   `run.py`, the integration tests' new wait, comments, docs and design. No new findings.

External rounds used: 1 of 1 (hotfix cap). Result: converged.

## Findings

- Fixed in `5c305986`: F1 (important): the throttle's stamp went right after
  `server.json`, before the server served, so a server failing in that window was
  restarted by every client; now `app.Server.startup` calls `serving` once uvicorn's
  startup is done, with tests red before the fix. F2 (minor): a comment that a server the
  launcher started after its wait timed out is accepted, the lock decides. F3 (minor):
  explicit `close_fds=True` with a comment, so the server never holds the launcher's pipe.
- Declined: F4 (pid reuse could fool `wait_ready`'s `_gone`: the wait lasts seconds).
- Refuted: none.

## Checks

- `make lint`: clean. Unit tests of the changed files: 348 passed (round 1);
  `test_server.py`, `test_server_start.py`, `test_server_run.py`: 176 passed (round 2).
- `-m integration --agent-api server`: `test_server_on_demand.py` and
  `test_mcp_tool_calls.py` 67 passed, 2 skipped; `test_server_on_demand.py` 12 passed,
  1 skipped after the fix.
- Red on `main` first (developer, in the pull request): the unit parent test, 3 of 4
  integration tests, 4 of 4 smoke cells.
- `openspec validate server-outlives-its-starter --strict` valid; after the archive
  `openspec validate --specs --strict`: 100 passed.
- CI on `5c305986`: `ci-ok` green, flakes on reruns only (LAD-382, LAD-393, LAD-401).
- Live (`make test-live-local`, four CLIs) passed on `060a29e8`; not rerun after, as the
  later commits change only when the stamp goes.
- Manual on `lado-check` at `5c305986` (Kilo 7.8.40, OpenCode 1.19.6): parent systemd,
  own pgid and sid, `lado stop` of A kept the server's pid and B's held call finished, a
  server killed about 4 s after its start came back 1.1-1.7 s after the kill; one OpenCode
  notice of LAD-398's class; no product defect; four checklist corrections. Manual on
  macOS at `7aa512f5` (Claude Code 2.1.346): parent launchd, back 0.5-0.7 s after the
  kill, no notice, keychain login of a session the detached server started works; macOS
  `ps -o sess=` prints 0, the sid read with `os.getsid`. OpenRouter cost about $0.04.

## Residual risk

- A CLI that makes itself the adopter of orphans would still be the server's parent; none
  of the four does (the manual runs print the parent).
- A long-lived `lado mcp` that already started a server starts no second one; the next
  hook of any agent does.
