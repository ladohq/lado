# server mode's numbers measured: implementation plan

**Goal:** every number of the Agent API's protocol measured in `server` mode on LADO's
container, Linux and macOS, and kept or changed by one rule; no false "server could not be
reached" at a session's start; the hook events table complete on the CLIs' current versions.

**Architecture:** measurements first, from LADO's records; code changes only where a
measurement calls for one: the SDK loaded in `server/run.serve` before it serves (if the
measured cause), and a constant with its docs and spec per changed number.

**Tech stack:** Python 3.10+ standard library; pytest with the fake agent, real tmux, git
and `lado server`; the smoke's `hook_waits` with the real CLIs.

## Context

The code at `3cd015df` (main after `start_session` moved to the server). The numbers'
constants: `agent_client.RETRY_FOR`, `MCP_RETRY_FOR` (10 s), `ONE_ATTEMPT`,
`LONG_ANSWER_WITHIN` (2 s), `ANSWER_WITHIN` (25 s), `KEEP_OPERATION` (600 s), `LONG_TOOLS`
(120 s); `runtime.START_HOLD` (60 s); `server/run.KEEP_EVENTS` (24 h); `agent_queue.ENTRY_MAX`,
`ENTRIES_MAX`, `QUEUE_MAX`. The SDK's lazy load: `agent_api._server`. The notice:
`server/agent_socket._notice`. The smoke: `tests/smoke/test_hook_waits.py`, `slow_hook.py`.

## Task 1: the first measurement and the red tests

1. Time the server's answer to each request of a launch's first 30 s after a cold start,
   20 starts, Kilo and the fake agent, in LADO's container. Name the slow part.
2. Write the red tests: `tests/test_server_run.py` (or the server's start's test file):
   `lado.mcp_server` in `sys.modules` of the server before its first request; a unit test
   per number the measurement of Task 2 changes. Run on `main`'s code, red; record the
   command and output.

## Task 2: the numbers

Measure each number of design D2 in LADO's container, apply the rule, and for each changed
one change the constant, `docs/design/agent-api.md`, and a MODIFIED requirement copied
whole into `openspec/changes/server-mode-numbers-measured/specs/agent-api/spec.md`. Tests:
the unit tests of Task 1 green; `openspec validate server-mode-numbers-measured --strict`.

## Task 3: the fix

Load the SDK in `server/run.serve` before serving (or the cause Task 1 names, within D3).
Tests per requirement:

| Requirement (delta) | Test | Layer |
|---|---|---|
| The feed says when the server was unreachable: "A session started with a running server" | `tests/integration/test_agent_api_start.py` (new, or the start tests' file): a supervisor of the fake agent started on a cold server sends its start notification with the first tool list; no `server_unreachable`, the queue empty | integration, both modes (skipped in the default with the reason) |
| the same, the cause | the unit test of Task 1 (the SDK loaded before serving) | unit |
| the same, existing scenarios (a restart, nothing missed, two batches, lost entries, what the notice measures) | their existing tests unchanged and green | unit, integration |
| each MODIFIED requirement of a changed number | its constant's unit test and the scenario's existing test | unit, integration |

## Task 4: the hook table

1. `make test-smoke PROVIDER=<each>` with `-k hook_waits` on the installed CLIs; update
   each row's version and date; a changed behaviour is named in the build report before
   any change.
2. Kilo's and OpenCode's `chat.message` with the handler sleeping 180 s, by hand.
3. A late turn's end on Claude Code and on Kilo or OpenCode (design D5).

## Task 5: the decision measurements

Each figure of design D6 on LADO's container and `lado-check` (the Mac's by the human), with
the earlier figure and a decision; proposals asked with `ask_human`. The default mode's hook
and simple call against `main`, within 10 %.

## Task 6: docs and the regression run

1. `docs/design/agents.md`, `docs/design/agent-api.md`, CHANGELOG (`### Fixed`).
2. Regression: `make lint`; `make test`; `uv run pytest -m integration -n auto` on the
   changed files, then CI's `make test-integration` and `make test-integration
   AGENT_API=server`; the trial archive; `ci-ok` green.
3. End to end: the manual checklist (design doc, "The manual check") by the developer in
   LADO's container on a real agent, then `lado-check`, then the human's Mac; live
   (`make test-live-local`) only when a hook's number or a timeout changed.
