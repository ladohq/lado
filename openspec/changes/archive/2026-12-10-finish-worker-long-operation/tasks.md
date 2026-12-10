## 1. The CLIs' tool timeouts and the red tests

- [x] 1.1 By hand in LADO's container, for Claude Code, Codex, Kilo and OpenCode: a tool of
  a fake MCP server held 90 s is cut at the CLI's default without the key of D6 and answered
  with it; for Claude Code also whether the call goes to the background or is cut as idle.
  Check: versions, keys and timings in the build report; a CLI that cannot wait 120 s stops
  the build (ask the human).
- [x] 1.2 Timings on `main`, Linux in LADO's container, median of 20: a quick
  `finish_worker` in `server` mode; the turn-end hook and `list_agents` in the default
  mode. Check: the numbers in the build report.
- [x] 1.3 The negative tests, red on `main`'s code: a `finish_worker` over 50 s in `server`
  mode reaches its result; a call under 2 s answers with no operation id; another launch's
  id is 404; a restart during the poll ends with "restarted during" and runs nothing twice;
  a result polled 11 minutes after (time injected) is 404. Check: the red output in the
  build report, or `xfail(strict=True)` committed first.

## 2. The server

- [x] 2.1 `agent_client.LONG_TOOLS` (`finish_worker`: 120 s), `LONG_ANSWER_WITHIN`,
  `KEEP_OPERATION`, `OPERATION_POLL`, the new texts of `cut` (D1, D4). Check:
  `tests/test_agent_client.py`.
- [x] 2.2 `_mcp_call` makes a long call on a thread of its own and answers 200 or 202
  within 2 s; `POST /mcp/operation` by the table of D3; the age of a kept answer from
  `state` (D2, D3). Check: `tests/test_agent_socket.py`, `tests/test_agent_api*.py`,
  `tests/test_state.py`.

## 3. The front

- [x] 3.1 `agent_client.mcp_call` polls on 202 until the result or the deadline; each
  outcome of D4 with its text and `hooks.log` line. Check: `tests/test_agent_client.py`,
  `tests/test_mcp_stdio.py` (a polled call holds up no quick one). The poll runs inside
  `agent_client.mcp_call`, so `test_mcp_stdio`'s held `mcp_call` (a slow call holds up no
  quick one) covers it unchanged; the integration test checks a `list_agents` answered
  during a real poll.

## 4. One finish at a time

- [x] 4.1 `runtime.finish_worker`'s set of pairs being finished and its refusal (D5).
  Check: `tests/test_runtime.py` (a second call while the first is held is refused and
  changes nothing; the pair leaves the set on an exception).

## 5. The providers

- [x] 5.1 `base.TOOL_TIMEOUT` from `LONG_TOOLS`; Claude Code, Codex and the OpenCode family
  write it on `lado` in `server` mode only (D6). Check: `tests/test_providers_*.py` /
  `tests/test_claude.py`, `tests/test_codex.py`, `tests/test_opencode*.py`: the key in
  `server` mode, none in the default mode, none on a kit's server.

## 6. End to end

- [x] 6.1 `tests/integration/test_mcp_tool_calls.py` in `server` mode, the fake agent, real
  git and tmux: a finish held by a git hook past 50 s is answered with its result; a quick
  one with no poll; the deadline (shortened in the test) ends with the "still running"
  text and the finish completes; the server killed during the poll and started again: the
  "restarted during" text and the work done once; a second finish while the first is held
  is refused; the isolation case (D7) with the hold's mark. A quick finish with no poll is
  checked by the unit tests (the server's 200 with no operation, the front's one request):
  the server logs no routes an integration test could read.
- [x] 6.2 `tests/integration/test_agents.py` finish cases in both modes. Check: `uv run
  pytest -m integration -n auto` on both files, and with `--agent-api server`; CI's
  `make test-integration` and `make test-integration AGENT_API=server`.

## 7. Live and timings

- [x] 7.1 `tests/live/`: a `server`-mode case per CLI where the supervisor finishes a worker
  whose git hook holds the finish longer than the CLI's default tool timeout (70 s), and
  the agent gets the result. Run with `make test-live-local` in LADO's container on the
  four CLIs, OpenRouter's balance checked first, the cost reported (over $1: ask).
- [x] 7.2 Timings after, as in 1.2, on the branch: a quick finish within 20 % of main's.

## 8. Docs

- [x] 8.1 `docs/design/agent-api.md` (the route, the poll, the texts, "Not built yet"),
  `docs/design/agents.md` (each CLI's tool timeout as LADO writes it, from 1.1),
  `docs/design/modules.md`. Check: read against the code.

## 9. Manual checklist

- [x] 9.1 In the pull request from the start; run word for word on Linux in LADO's
  container before the review (Kilo and OpenCode on `lado-check`), fixed, then by the human
  on macOS (Claude Code): a real supervisor finishes a worker whose git hook holds it over
  50 s (the agent gets the result); the server killed in the middle of the poll, three
  times in a row (the "check list_agents" text, the work done once, idle awaited up to
  2 minutes); a quick finish as before; the default mode as before; `cat errors.jsonl`
  whole. Run in LADO's container with Kilo (all as expected, three fixes of the checklist
  itself); on `lado-check` (Ubuntu 22.04, Kilo 7.8.40, OpenCode 1.19.6) 6 of 6 steps
  passed, the checklist fixed after it in the pull request; on the human's macOS 27.2.1
  (Claude Code 2.1.341, head `9eca98b9`) 6 of 6 passed with no deviation.
