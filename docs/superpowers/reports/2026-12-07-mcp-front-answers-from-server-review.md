# LAD-379 mcp-front-answers-from-server: review report

Pull request #424 `feature/lad-379-mcp-front-answers-from-server` → `main`. Scale: full,
review depth breadth. Head reviewed: `93c9ae40`. With `LADO_AGENT_API=server` `lado mcp`
no longer loads the MCP SDK at its start nor writes the answer cache: it forwards
`initialize`, `server/discover`, `ping`, the tool, prompt and resource lists and
`subscriptions/listen` to the server, whose SDK answers them for the agent's tool set and
the client's protocol version (both the `initialize` era and 2026-07-28). The SDK loads in
`lado mcp` only at the first tool call. A client that reads no answers no longer holds the
front's exit.

## Rounds

1. Local, breadth, `origin/main..93c9ae40` (the whole pull request), with a check against
   the spec: every requirement and scenario of the delta has code and a test; 16/16 tasks
   done; decisions D1-D11 kept. Findings F1-F3.
2. External 1 (Claude Code GitHub Action,
   https://github.com/ladohq/lado/pull/424#issuecomment-7491012379; answer
   https://github.com/ladohq/lado/pull/424#issuecomment-7491466607): all five `src/` files
   read, tests, docs and openspec not read. F3 again, F4-F8.

External rounds used: 1 of 2. Result: converged.

## Findings

- Declined: F1 (minor): the docstring of `agent_client.mcp_tool_set` still names
  `lado.mcp_stdio.tool_set`, which moved to `agent_api`.
- Declined: F2 (minor): `Front._record_ready` swallows `mcp_ready`'s errors (logged to
  `hooks.log`, retried on the next `tools/list`); no test makes `mcp_ready` fail.
- Declined: F3 (minor): `_mcp_answer` turns any `ValueError` into a 400 "not a request the
  SDK reads".
- Declined: F4 (minor): after an `initialize` that got no answer, later requests go
  without the handshake; the client has already had its error.
- Declined: F6 (minor): the server's memory of built SDK servers is pruned only when
  another agent's server is built; bounded by the number of agents.
- Refuted: F5 (a client's answer loading the SDK), F7 (a hung answer holding other
  agents), F8 (the SDK stream ending without an answer).

## Checks at `93c9ae40`

- `make lint`: clean. `make test`: 7093 passed, 14 skipped.
- Integration `test_mcp_start.py`: default mode 8 passed / 6 skipped, server mode 11
  passed / 3 skipped.
- `openspec validate mcp-front-answers-from-server --strict` and a trial archive: valid.
- CI: `ci-ok` 33/33 after one rerun of an outside flake
  (`test_container_sessions.py::test_a_container_killed_without_its_stop_resumes_its_sessions`,
  `integration (3.10, inprocess, 1)`: a race of a session's start with the server's resume
  at the container's start, before any code of this change).
- Live 4/4 by the developer; manual checks on macOS (Claude Code) and on a Linux machine
  (Kilo, OpenCode) passed: the first `tools/list` in server mode 55 ms for both protocol
  eras on macOS.

## Residual risk

- `make test-integration` as a whole, UI, container and smoke tests ran in CI only.
- The live run covers the default mode; server mode with real CLIs is covered by the smoke
  tests.
- F2's missing test was found by grep, not by a mutation.
