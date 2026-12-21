Task: LAD-427

## Why

The weekly live workflow (`live.yml`) was red on 2026-12-14 (run 49394463070) and
2026-12-21 (run 50796096551) for the same two reasons, so it is no flake; docs/release.md
2.3 needs every cell green on the release candidate's commit, and 0.52.0rc1 is next.

**The claude cell: "not passed (exit 0): 11 passed, 2 skipped".**
`test_the_supervisor_s_spawn_worker_is_made_by_the_server_in_server_mode` and
`test_the_supervisor_s_start_session_is_made_by_the_server_in_server_mode` skip Claude Code
always, and a live cell passes only with no skip (`smoke_ci.passed`; `scripts/live_run.py`
uses the same rule), so this cell can never be green. The skip's own reason names the
subscription token (`LADO_LIVE_CLAUDE_OAUTH_TOKEN`, given to the CLI as
`CLAUDE_CODE_OAUTH_TOKEN`), yet `live.yml` runs Claude Code on OpenRouter
(`ANTHROPIC_AUTH_TOKEN`), where that reason does not hold. Checked by hand on Claude Code
2.1.295 (the pin), with an MCP server that prints its environment: Claude Code removes
`CLAUDE_CODE_OAUTH_TOKEN` from the environment of the MCP servers it starts and keeps
`ANTHROPIC_AUTH_TOKEN`. So on the subscription the supervisor's `lado mcp` has no login to
give a new Claude agent ("not logged in", BACKLOG "A Claude Code supervisor on the live token
cannot spawn a worker"), and on OpenRouter it has one. Root cause: a skip wider than its
reason, which also hides two server-mode cases of Claude Code from the weekly run.

**The kilo cell: `test_the_supervisor_s_spawn_worker_is_made_by_the_server_in_server_mode[kilo]`**,
`AssertionError: ('Started worker "worker" on task "#1, 1 line: call read_messages".', 7.59)`.
The task's note guessed that the model replies with the tool result's text; the evidence of
run 50796096551 (its `lado-log.txt`) shows otherwise: the Kilo model acted on the message's
notification line before reading the message. It called `spawn_worker` with no name and the
notification line as the task (a worker named `worker`), told the human so in its own words,
then got LADO's "you have not read message #1" reminder, read the message and spawned `w1`
as asked. The test took the first and only reply at that moment and demanded it be exactly
`w1`. What LADO must do held: the server started `w1` in 7.6 s on the session's record. Root
cause: the test judges the model's obedience (one exact first reply) instead of LADO's work.

The same class: `test_the_supervisor_s_finish_worker_is_made_by_the_server_in_server_mode`
and `test_a_finish_held_past_the_cli_s_tool_timeout_gets_its_result_in_server_mode` demand
the reply be exactly `discarded`; Claude Haiku once wrote `discarted` after the finish had
gone through (BACKLOG "A live test of finish_worker fails on the model's spelling of its
one-word reply").

Options weighed for the claude cell:

- A (taken): narrow each skip to its reason and make it an honest expected failure there.
  On the endpoint (`live.yml`, OpenRouter) Claude Code runs both tests; on the subscription
  (`make test-live-local`) each is a strict expected failure (`xfail(strict=True)`) naming
  the BACKLOG entry: it runs, a failure counts as expected, and a pass fails the run, which
  says the defect is gone and the mark must go. The pass rule stays as it is ("a pass and no
  skip"): an expected failure is no skip. Long-term cost: one condition per test; coverage
  grows (two Claude Code server-mode cases weekly); a fix of the subscription defect is
  announced by the suite itself.
- B: teach the pass rule a list of "intended" skips (by reason text or a marker). Rejected:
  a second list to keep with the tests (one source of truth), and a skip there still drops
  the two cases on OpenRouter, where they can run (no silent drops).
- C: do not collect the two tests for Claude Code, as `test_an_agent_pushes_through_a_saved_git_server`
  is not collected for OpenCode and Kilo. Rejected: that pattern is for a test meaningless
  for a provider; here the test means the same for Claude Code and is blocked only on one
  setup, and not collecting it hides that, also on OpenRouter.

Options weighed for the kilo cell (and the finish tests):

- A (taken): wait among all the supervisor's replies to the human for one that carries the
  fact asked for (the word `w1`; a word starting `discar`), and keep every check of LADO's
  state exact (`w1` started by the server within the limit, its environment, its `READY`,
  no MCP SDK loaded; the finished worker's window, worktree and branch gone). A stray extra
  worker of a model that acted early does not fail the test. Long-term cost: none beyond the
  test; the reply still proves the tool's result reached the CLI.
- B: drop the reply checks. Rejected: in `server` mode the long call's result reaching the
  CLI is part of what the test proves.
- C: retry the test. Rejected: hides real failures and doubles the cost.

## What Changes

- `tests/live/test_live.py`:
  - the spawn and start_session tests: Claude Code is no longer skipped; on the subscription
    (`live_models.subscription()`) each is marked a strict expected failure naming the
    BACKLOG entry and the cause found (Claude Code drops `CLAUDE_CODE_OAUTH_TOKEN` from its
    MCP servers' environment);
  - the spawn test waits for a supervisor's reply to the human naming `w1` as a word, case
    aside, among all its replies, instead of demanding the only reply be exactly `w1`;
  - the two finish tests wait for a reply with a word starting `discar`, likewise.
- `tests/test_smoke_ci.py`: the pass rule's table gains an expected failure (`passed, N
  xfailed` passes) and a strict unexpected pass (`1 failed`) stays red.
- BACKLOG.md: the subscription entry gains the cause found and names the expected failure;
  the finish-spelling entry is removed (done here).
- docs/testing.md: the live tests' section says which tests are expected failures on the
  subscription and why, and that a live test checks LADO's state exactly and the model's
  words only for the fact asked.

What the product's user sees: nothing; LADO's behaviour does not change. The maintainers
get a live workflow that can be green, with two more Claude Code cases in it.

## Scope

- `tests/live/test_live.py`, `tests/test_smoke_ci.py`, BACKLOG.md, docs/testing.md.

## Out of scope

- Fixing the subscription defect itself (passing the token to a Claude Code supervisor's
  `lado mcp`): seen only with the tests' own token, not a user's login (BACKLOG); the
  expected failure will announce its fix.
- Changing the pass rule of `smoke_ci.py` or `live_run.py`: unchanged on purpose (option A).
- Opening the GitHub environment `live` to the pull request's branch: the spec "The live key
  reaches only main and tags" forbids it; the proof runs the same cells here instead
  (tasks 3.x) and `live.yml` on `main` after the merge.
- Other exact one-word replies of the live tests (`READY` and the like): none failed;
  changing them is not needed now.
- The model's habit of acting on a notification line before reading the message: a model's
  behaviour, not LADO's; LADO's reminder already brought it back.

## Impact

- Version: none of its own (tests and docs only; no CHANGELOG line, nothing a user sees).
- Providers: all four live cells; Claude Code gains two cases on the endpoint.
- Live tests: changed; run by tasks 3.x, at the human's cost approval (OpenRouter).
- Specs: `continuous-integration` gains two requirements.
