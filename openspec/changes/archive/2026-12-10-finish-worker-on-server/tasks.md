## 1. Baseline and the red tests

- [x] 1.1 Timings on `main`, Linux in LADO's container, median of 20: `finish_worker` of a
  merged worker in both modes; a `list_agents` call and the turn-end hook in the default
  mode. Check: the numbers in the build report.
- [x] 1.2 The negative tests, red on `main`'s code: no MCP SDK, no `lado.db` and no git or
  tmux child in `lado mcp` for a `server`-mode `finish_worker`; its git on the session's
  `PATH` and `HOME` while the server has others; a repeat of a cut call's id makes nothing
  twice; a started call that failed keeps its failure for a repeat. Check: the red output
  in the build report, or `xfail(strict=True)` committed first.

## 2. The call route

- [x] 2.1 `finish_worker` in `agent_client.SERVER_TOOLS`, `WHERE_SEEN` (`list_agents`) and
  `ENVIRONMENT_TOOLS` (D1, D3). Check: `tests/test_agent_client.py`,
  `tests/test_mcp_stdio.py`.

## 3. The git environment

- [x] 3.1 `runtime.finish_worker` binds, eagerly and only under `agent_env.acting_for`, the
  session's agents' environment for its git; `_run_git` reads the binding; the refusal of
  a session without the record names `finish_worker` and changes nothing (D2, D4). Check:
  `tests/test_runtime.py`, `tests/test_agent_env.py`.

## 4. The failure of a started call

- [x] 4.1 `agent_api.mcp_call` keeps a failure answer for a started call whose `_made`
  raises; the front's 500 text says where to check for a tool of `WHERE_SEEN` (D5).
  Check: `tests/test_agent_socket.py` or `tests/test_agent_api*.py`,
  `tests/test_mcp_stdio.py` (no part of `environ` in the journal).

## 5. End to end

- [x] 5.1 `test_agents.py` (finish, and discard through the tool) and
  `test_mcp_tool_calls.py` (the server started elsewhere, the session's socket, no SDK in
  the front, the refusal, `inherit`, the repeat, the isolation of a held finish) in both
  modes. Check: `uv run pytest -m integration -n auto <files>` and with `--agent-api
  server`; `make test-integration` and `AGENT_API=server` in CI.
- [x] 5.2 The flaky refusal of a message to a closed window, at most two hours (D8). Check:
  a fix with its test, or the findings in the build report.
- [x] 5.3 A `server`-mode `finish_worker` case per CLI in `tests/live/`, run with `make
  test-live-local` in LADO's container (balance checked first, cost reported). Check: the
  build report's run output.
- [x] 5.4 Timings after, as in 1.1. Check: the build report.

## 6. Docs

- [x] 6.1 `docs/design/agent-api.md` ("Not built yet", decision 8's status),
  `docs/design/agents.md`, `docs/design/modules.md`. Check: read against the code.

## 7. Manual checklist

- [x] 7.1 The checklist in the pull request, run word for word on Linux in LADO's container
  before the review, then on `lado-check`, then by the human on macOS: both modes; finish
  and discard; a server started with another `PATH` and `HOME`; `lado server stop` during
  a finish, three times; `cat errors.jsonl` whole. Check: the build report.
  Run at 92f9f6eb: LADO's container (Kilo, both modes; `kill -9` for the stop, as
  `lado server stop` is the container's stop there); `lado-check` (Kilo 7.8.40 and
  OpenCode 1.19.6, both modes): every step passed; the human's macOS (Claude Code
  2.1.341, both modes): steps 1-5 passed, the cleanup finished by hand for a mistake of
  the checklist (`find /tmp` and a symlink).
