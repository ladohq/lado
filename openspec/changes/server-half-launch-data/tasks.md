## 1. Baseline and the red tests

- [x] 1.1 The hook's time on `main` before any change, median and p95 of 20 runs, both modes,
  on Linux in LADO's container (plan Task 1). Check: the numbers in the build report.
- [x] 1.2 Unpin the five pinned integration tests (`test_provider_refusals.py`: the Kilo and
  OpenCode key test, the Claude 402 test; `test_agents.py::…older_schema…`;
  `test_mcp_start.py::…another_launch…`) and add the new red tests (a session on its own
  tmux socket; a hook with another agent's token), run in `server` mode on `main`'s code.
  Check: each red, with its output in the build report; committed with
  `xfail(strict=True)` in `server` mode only, removed by the task that fixes it.

## 2. The session's record (schema 47)

- [x] 2.1 `sessions.environment`, `MIGRATIONS[46]`, `Session.environment`, written by
  `add_session` and `resume_session`; `tests/agent_helpers.schema_before` undoes it (D3).
  Check: `tests/test_state.py` migration and record tests, red first.
- [x] 2.2 `runtime.start_session` records `{"LADO_TMUX_SOCKET": tmux.socket()}` at start and
  resume (D3). Check: unit test of a start and a resume on another socket.

## 3. The launch context

- [x] 3.1 `base.HookLaunch`, `parse_event(native, payload, launch)` for every provider,
  `without_keys(text, keys)` without the environment, `claude._refusal` on `launch.server`,
  `opencode_family.turn_error(error, keys)` (D1). Check: `tests/test_providers.py`, a canary
  key with no `LADO_MODEL_KEY_*` in `os.environ` and a Claude 402 with no
  `LADO_MODEL_SERVER`, red first; the existing provider tests green.
- [x] 3.2 `model_settings.kept_keys()` (D2). Check: `tests/test_model_settings.py`: every
  server's key, a refused key file skipped, a server without a key.
- [x] 3.3 `agent_api.hook_event(..., in_server=...)` builds the context: the environment in
  the agent's process, `launched_on` and `kept_keys` in the server; `agent_socket` passes
  `in_server=True` (D2). Check: `tests/test_hook_halves.py` for both builds; the refusal
  integration tests green in both modes.

## 4. The tmux socket in the server

- [x] 4.1 `tmux.using`, `tmux.NoSocket` (D4). Check: `tests/test_tmux.py`: bound, unbound,
  `None`, another thread unaffected, red first.
- [x] 4.2 The server's `hook_event` binds the session's recorded socket around the event and
  its `after_commit` typing; `NoSocket` gives one `hooks.log` line, no journal line, and the
  hand-over stays for the sweep (D4). Check: unit test in `tests/test_hook_halves.py`; the
  integration test of a session on its own socket green in both modes; a test of a session
  without a record (one `hooks.log` line, the message typed later by the loop).

## 5. The request names its agent

- [x] 5.1 The client sends `Lado-Session`, `Lado-Agent`, `Lado-Instance` on every route (D5).
  Check: `tests/test_agent_client.py`, percent-encoding of a non-ASCII session name.
- [x] 5.2 The entry checks them after the signature: 400 for a missing or undecodable one,
  401 "another launch" for a mismatch, logged and journaled as the default mode
  (`agent_token.matches`) (D5). Check: `tests/test_agent_socket.py`, red first; the two token
  integration tests green in both modes; `docs/design/agent-api.md`'s list of checks.

## 6. The schema error on the hook's routes

- [x] 6.1 `_hook_event`, `_hook_done` and `_serve` answer a `SchemaError` as one process does
  (D6). Check: `tests/test_agent_socket.py`, red first; `test_agents.py`'s older-schema test
  green in both modes; no line in `errors.jsonl`.

## 7. The grep, the documents, the measurement

- [x] 7.1 Grep the hook's and `lado mcp`'s server path on the branch for reads of the
  process's environment; each find fixed (under 30 lines) or added to D8's list for the pull
  request (D8). Check: the list in the build report and the pull request.
- [x] 7.2 Documents: `docs/design/agent-api.md` (decision 8 built for hooks; the entry's
  identity check; the session's record; a schema error; the telemetry choice, D7; the key
  changed under a running agent), `docs/design/modules.md` (`tmux.using`, the record),
  `docs/design/agents.md` where it says a hook reads its environment. Check: read against
  the code.
- [x] 7.3 The hook's time after, the same 20 runs as 1.1. Check: default mode within 10 %;
  `server` mode within 20 %, else a finding in the build report.
- [ ] 7.4 The regression run (plan, Regression run) and the pull request's manual checklist,
  run by the developer on Linux in LADO's container, word for word. Check: the build report.
  Not checked: done in part. Run on Linux in LADO's container with the working copy: the key
  (Kilo) and the 402 (Claude Code) against a local server that repeats the key, both modes,
  another agent's token for `lado mcp` in `server` mode, the way back from schema 47 to a
  0.50.0 home by its copy. Not run here: `make test-live-local` (paid, needs the human's yes),
  the wheel build (`make dist`), `lado update <version>` (refused in a container), the
  upgrade under a running session by hand (covered by the integration test in both modes).
