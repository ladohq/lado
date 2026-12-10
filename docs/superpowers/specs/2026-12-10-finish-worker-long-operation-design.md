# A long finish_worker on the server: design

Task: LAD-388. Change: `openspec/changes/finish-worker-long-operation/`.

## What the user sees

In the default mode nothing changes.

In `server` mode (`LADO_AGENT_API=server`, opt-in) a supervisor's `finish_worker` that takes
longer than usual (a large worktree, a slow git hook, a slow disk) no longer ends after 50 s
with "LADO server did not answer finish_worker within 50 s": the agent waits for the
result, up to 120 s from the call. A quick finish answers as before.

- Past 120 s: "LADO server is still running finish_worker after 120 s; check list_agents
  before calling it again"; the server finishes the worker all the same.
- The server restarted while the agent waited: "LADO server restarted during finish_worker;
  check list_agents before calling it again", and the finish is not made twice.
- A second `finish_worker` of the same worker while the first still runs: "finish_worker of
  <worker> is still running; check list_agents", and nothing else happens.
- In `server` mode LADO tells each agent's CLI to wait up to 150 s for LADO's own tools, so
  no CLI gives up first; the CLI's other MCP servers are left as they are.

## Root cause

A call's answer is bounded by the CLI's tool timeout, which LADO never set: the front waits
50 s, under Codex's 60 s, the shortest. The call route had no way to say "still running"
and be asked again, so a finish longer than that looked failed while it succeeded.

## Options

| | What | Long-term cost |
|---|---|---|
| A (taken) | a long call answers in 2 s with its result or an operation id (the call's own id); the front polls a new route until the result or 120 s; the state is the call's row in `agent_requests`; each provider writes LADO's tool timeout in `server` mode | one route, a table of long tools, one key per provider; the heavy tools join by a line each; no schema step |
| B | one request held up to 120 s, CLI timeouts raised | nothing to poll for the UI or the heavy tools later; no "still running" short of the deadline; the spec asks for an id |
| C | a table of operations of its own | a second record of each call, a migration and a way back for nothing |

Against AGENTS.md: **neutral core**: the mechanism is the route's, for any CLI; what
differs per CLI is one key each provider writes, in `providers/`; **one source of truth**:
the call's row is the operation's record, its id the operation's id, the CLI timeout derived
from the table of deadlines; **no silent drops**: every end of a poll tells the agent where
to check, a refusal names the worker; **only what is used**: one long tool now, no field no
kit uses. Against ROADMAP's coming stages: `spawn_worker`, `flow_start`, `flow_cancel` and
`start_session` take the same route with a line in the table; the UI's Finish button can
poll the same operation; when `server` becomes the only mode the default mode's path goes,
and the tool timeout stays.

## How it works (server mode)

```
front (lado mcp)                         lado server
  POST /mcp/call  id=X  ───────────────▶ record X started; make it on a thread
                  ◀── 200 result         (done within 2 s)
                  ◀── 202 {operation: X} (still running at 2 s)
  POST /mcp/operation id=X, wait 10 s ─▶ waits on X's flight
                  ◀── 200 result | 202 running | 409 restarted | 404 unknown
  ... until the result or 120 s from the call
```

The operation's id is the call's `Lado-Call-Id`, random and kept under its launch; a result
is given for 10 minutes after the operation ended. Details: `design.md` D1-D8.

## Tests per requirement

| Requirement | Layer | Where |
|---|---|---|
| A long operation has an id, a deadline and a result to poll | unit (the route's table, the front's outcomes), integration (fake agent, real git hook holding the finish, the server killed during the poll), live (four CLIs) | `test_agent_socket.py`, `test_agent_client.py`, `test_mcp_stdio.py`, `integration/test_mcp_tool_calls.py`, `tests/live/` |
| A worker is finished by one call at a time | unit, integration | `test_runtime.py`, `integration/test_mcp_tool_calls.py` |
| No agent CLI gives up on a call LADO still polls | by hand (each CLI's key, task 1), unit (the configs), live | provider tests, `tests/live/` |
| Regression | all | `make lint`, `make test`, both integration files in both modes, `ci-ok` |
