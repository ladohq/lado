## 1. Timings and the red tests

- [ ] 1.1 Timings on `main`, Linux in LADO's container, `LC_ALL=C`, successful calls only,
  median of 20: `start_session` with the fake agent in the default and in `server` mode;
  the turn-end hook and `list_agents` in the default mode; one real `start_session` per
  CLI against the 120 s deadline. Check: the numbers in the build report; a start that may
  pass 120 s stops the build (ask the human).
- [ ] 1.2 The negative tests, red on `main`'s code (plan, task 1): `start_session` in
  `server` mode not made in the supervisor's process tree (no login shell, git, tmux or
  `lado loop` there, no SDK module loaded); the server killed during a held start:
  "restarted during start_session; check …", one session; a caller without the record
  refused before anything is made; `lado start` of a live session not starting the server
  past the throttle. Check: the command and red output in the build report and the pull
  request, or `xfail(strict=True)` committed first.

## 2. The call route

- [ ] 2.1 `start_session` in `SERVER_TOOLS`, `LONG_TOOLS` (120 s), `ENVIRONMENT_TOOLS`
  and `WHERE_SEEN` (`with the human whether the new session runs (lado ls)`) (D1). Check:
  `tests/test_agent_client.py`, `tests/test_agent_socket.py`; `TOOL_TIMEOUT` still 150.
- [ ] 2.2 The front relays every request in `server` mode and never opens its SDK
  backend; `/mcp/call` takes any tool name, `/mcp/answer` any method but `tools/call`
  (D5). Check: `tests/test_mcp_stdio.py` (no SDK module after `start_session`, an unknown
  tool and `resources/read`; a notification sent nowhere), `tests/test_agent_socket.py`
  (the widened routes, 400 still for an unreadable message).

## 3. Acting for the caller

- [ ] 3.1 `recorded_environment()` and the start's mode check read the bound record while
  acting (D2); the other reads of `os.environ` on the start's path listed in the build
  report. Check: `tests/test_runtime*.py` (a record copied from a bound record, none of
  the process's values), `tests/test_runtime_start_approved.py`.
- [ ] 3.2 The binding of the caller's layers generalised from `spawning`, used by
  `mcp_server`'s `start_session`; `agent_layers` returns the bound layers while acting
  (D3). Check: unit tests (one login shell per call; the refusal names `start_session`
  before any row, copy or window).
- [ ] 3.3 The set of session names being started and its lock in `runtime.start_session`
  (D4). Check: `tests/test_runtime*.py` (same name while held; the name released after an
  exception; `SessionExists` across processes unchanged).

## 4. The forced start

- [ ] 4.1 `loop.ensure(force=False)`; in the server's own process it wakes the keeper;
  `lado attach` forces (D6). Check: `tests/test_loop.py` / `tests/test_server_ensure.py`
  (`lado start` of a live session within the throttle starts nothing; `lado attach`
  starts; the UI's start in the server starts no process).

## 5. Integration, isolation, live

- [ ] 5.1 `tests/integration/test_session_start.py` and the tool calls' file in both modes
  (`make test-integration` and `AGENT_API=server`): the spec's scenarios of
  "start_session runs in the server on the calling session's record" (started, nothing
  in the agent's tree, a server started elsewhere, an `inherit` caller, a caller started
  from the UI), the long operation's three new scenarios, the refusal of a caller without
  the record, the name guard. Check: green in both modes; `test_session_start.py` run on
  its own.
- [ ] 5.2 The isolation test: session A's `start_session` held in its login shell (a
  marker at its start) holds up no tool call, poll or hook of session B (B within twice its
  base and under 1 s). Shown red once with A's call made to hold what B needs. Check: the
  command and its red and green output in the pull request.
- [ ] 5.3 A `server`-mode live case: a real supervisor's `start_session` made by the
  server, the new session's supervisor gets the brief and answers, no `lado loop`. Check:
  `make test-live-local` on the four CLIs (Claude Code when the live token allows, else
  the reason); OpenRouter's balance checked before; the cost reported to the lead.

## 6. Docs and checks

- [ ] 6.1 `docs/design/agent-api.md`, `docs/design/agents.md`, `docs/design/modules.md`
  (D8), the `lado update` sentence corrected; a BACKLOG entry for the half-made session
  after a cut start (the brief not queued again on resume). Check: grep for "starts every
  session again", "Not built yet" and "SDK loads in" in `docs/`.
- [ ] 6.2 Timings again on the branch (as 1.1). Check: a hook or a simple call in the
  default mode no more than 10 % slower than `main`; `start_session` in `server` mode no
  more than 20 % slower than in the default mode, else a finding for the lead.
- [ ] 6.3 The manual checklist in the pull request from the start, run word for word on
  Linux in LADO's container (Kilo and OpenCode on `lado-check`), fixed, then by the human
  on macOS (Claude Code). Check: the results in the pull request.
- [ ] 6.4 `make lint`, `make test`, `openspec validate start-session-on-server --strict`,
  the trial archive; `ci-ok` green.
