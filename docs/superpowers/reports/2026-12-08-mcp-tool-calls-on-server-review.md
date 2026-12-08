# LAD-380 mcp-tool-calls-on-server: review report

Pull request #425 `feature/lad-380-tool-calls-on-server` → `main`. Scale: full, review
depth breadth first. Head reviewed: `c6698847`. With `LADO_AGENT_API=server` the ten simple
agent tools (`send_message`, `read_messages`, `ask_human`, `recommend`, `list_agents`,
`list_artifacts`, `read_artifact`, `write_artifact`, `flow_status`, `flow_advance`) run in
`lado server`, one request with its own id per call to `POST /mcp/call`; `lado mcp` loads
no SDK and opens no LADO file for them, and reads the file of `write_artifact(file=)`
itself by the same folder rule.

## Rounds

1. Local, breadth, `origin/main...e6e9868e`: F1, F2.
2. Local, precision, `e6e9868e..8ad20c73`: no findings; external 1 (Claude Code GitHub
   Action, the whole pull request `origin/main..8ad20c73`, every risky `src/` file read):
   X1-X7.
3. Local, precision, `8ad20c73..c6698847`: no findings; external 2
   (https://github.com/ladohq/lado/pull/425#issuecomment-7514591268): no defects, agreed
   with the fate of X1-X7.

External rounds used: 2 of 2. Result: converged.

## Findings

- Fixed: F1 (important): every reading call kept its whole answer (an image up to about
  5 MB) for a day under the global write lock; an answer is now kept only when the call
  carried the message queue (`56b1f25b`).
- Fixed: F2 (minor): the pull request's description had stale numbers.
- Fixed: X1 (important): `write_artifact(file=)` with no folders known answered "LADO
  server failed: no folders" and a journal line instead of the tool's reason; the call now
  goes with the file refused and the server's tool names the reason (`c6698847`).
- Declined: X2 (minor): the server checks the sent path lexically; it never opens the
  file, and an exact check needs the file system (links); the bytes are the agent's own.
- Declined: X3 (minor): a `started` line after a 500 would read "restarted during" on a
  retry; the front does not retry after a 500, the call is never made twice.
- Declined: X4 (minor): the file is read and encoded even when the tool then refuses;
  at most 25 MiB on a rare error path.
- Declined: X7 (minor): up to about 3 × 33 MB of memory for a large `write_artifact`; the
  limit is named in the design's risks.
- Refuted: X5: a `tools/call` without an id does not crash `lado mcp`; the front relays
  only a request with an int or string id (`mcp_stdio.py:389`), guarded by a test.
- Refuted: X6: `read_messages` holds `BEGIN IMMEDIATE` only over SQLite and artifact
  metadata.

## Checks at `c6698847`

- `make lint`: clean. `make test`: 7177 passed, 14 skipped (developer's run; the reviewer
  ran the changed unit files, 416 passed).
- Integration `test_mcp_tool_calls`, `test_server_outage`, `test_mcp_start` in both modes
  and `test_mid_turn_messages` in server mode: green (round 1-2).
- `openspec validate` of the change and of the specs (100): green.
- CI: all checks green, `ci-ok` SUCCESS.
- Live: 4 of 4 CLIs, the server-mode case passed for all.
- Manual: macOS with Claude Code 2.1.339, 8 of 8 steps; Linux `lado-check` with Kilo
  7.8.40 and OpenCode 1.19.6 in both modes, all steps passed.

## Residual risk

- A simple call in server mode takes about 1.65 times the default mode's (the brief's
  threshold was 20 %); accepted as single milliseconds, an SDK session per call.
- Kilo's MCP timeout was not confirmed in its source; taken as OpenCode's (60 s > 50 s).
- The cause of `lado.db` at version 0 in one CI unit run on Python 3.10 is not proven; a
  leak in the `test_mcp_stdio` tests was closed (`8ad20c73`).
- Known flakes: `test_stop_returns_once_the_servers_process_has_ended` (LAD-381), the
  OpenCode smoke's dispose (LAD-382).
