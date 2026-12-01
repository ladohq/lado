Task: LAD-322

## Why

The coming work on agents' access to LADO (a token per agent; `lado hook` and `lado mcp`
split into a client half and a server half) changes the two paths every agent depends on:
its CLI's hooks reaching LADO, and its CLI calling LADO's MCP tools through `lado mcp`. The
smoke tests (`tests/smoke/`, real CLIs, no model) are the only layer that runs those paths
with the real CLIs, so they must turn red when either path breaks for any of the four CLIs.

A review of every smoke test (the design doc, §2) found:

- The hook path is proved for all four CLIs: the session start (or Codex's first input), a
  message's delivery and a turn's end are recorded only by the CLI's hook or plugin, and
  each test waits for them.
- `lado mcp` answering `tools/list` is proved for all four (`mcp_ready`).
- A call of a LADO tool is proved only for Claude Code
  (`test_auto_mode_of_the_human_leaves_a_claude_agent_on_a_server_lado_s_tools`) and Codex
  (`test_codex_runs_on_a_server_with_its_tools_and_no_login`), and both pass when the call
  comes back as an error: they wait for the call's result, never read it. A `lado mcp`
  that refuses the agent (a wrong token) or fails inside is green.
- Claude's other turns with tools (`turn_with_tools`) ask for `mcp__lado__list_agents`
  whether or not the CLI offered it, so "No such tool" passes too.
- Kilo and OpenCode never call a LADO tool: the endpoint has no scripted turn for chat
  completions, every request gets 401.
- The one tool called, `list_agents`, only reads. A write that fails or lands elsewhere
  would pass.
- When the smoke runs (every push to `main`, daily, each pull request off the skip list)
  and the cell's pass rule (a pass and no skip) leave no gap. The cell's log has no
  duration per test, so the time limit of a smoke test cannot be checked.

Root cause: the scripted turns were added one CLI at a time for the behaviour each change
needed (a server's key, auto mode, Codex's namespace), and each test checked that its turn
ran, never what LADO's tool answered.

Options weighed:

- A (taken): one scripted LADO step for all three APIs (Anthropic's Messages, OpenAI's
  Responses, chat completions): `list_agents`, then `send_message` to the human; one check
  per CLI that reads both results and the message in LADO's database. Long-term cost: a
  third fake API class beside the two (standard library, ~120 lines) and one shared check.
- B: chat completions only, no result check. Cheaper, but the failure that matters for the
  token (an error answer) stays green for all four.
- C: an integration test with the fake agent instead. It does not run the real CLIs'
  MCP clients, which is what this net is for.

## What Changes

- `tests/fake_endpoint.py`: a `ChatCompletions` server (OpenAI's chat completions API,
  streamed, as Kilo and OpenCode speak it through `@ai-sdk/openai-compatible`) with the
  same scripted turn as `Anthropic` and `Responses`: a shell call, then LADO's
  `list_agents`, then LADO's `send_message` to the human, then the turn's end. Each of the
  three asks for a LADO tool only when the request offers it, and keeps each tool result's
  text and error flag.
- A smoke test per CLI proves the tool path: `list_agents`'s result names the supervisor and
  is no error, and LADO's database holds the supervisor's message to the human with the
  scripted summary. New for Kilo and OpenCode; the two existing tests of Claude Code and
  Codex gain the checks; `turn_with_tools` gains the same check.
- `scripts/smoke_ci.py run` adds `--durations=0` to its pytest command, so each test's own
  time is in the cell's log.
- `docs/testing.md`'s smoke section says what each CLI's smoke proves of the two paths.

## Scope

- The smoke tests, `tests/fake_endpoint.py`, `scripts/smoke_ci.py`'s smoke command and its
  test, the smoke part of `docs/testing.md`, the delta of `continuous-integration`.
- The review document (the design doc, §2), attached to the task.

## Out of scope

- Live tests on models and subscriptions: their own step of the work, after this.
- Any change of the product's code: a product defect the review finds is asked of the human
  first (none found).
- A scripted endpoint for the integration tests: the fake agent already calls LADO's tools
  there.
- A permission wait (the status `waiting`) in the smoke: not run for any CLI today; the hook's
  transport to LADO is the same for every event, and each event's handling is covered by the
  integration tests with the fake agent.
- `xfailed`/`xpassed` in the cell's pass rule: no smoke test is marked so; a new mark shows in
  review.
- CHANGELOG and a version bump: nothing a user sees changes.

## Impact

- `tests/fake_endpoint.py`, `tests/smoke/test_smoke.py`, `scripts/smoke_ci.py`,
  `tests/test_smoke_ci.py`, `docs/testing.md`.
- CI: each smoke cell's tool turns gain two requests; the log gains the durations table.
