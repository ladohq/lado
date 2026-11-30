Task: LAD-326

## Why

Symptom: `tests/integration/test_github_login_takeover.py::test_an_outside_token_is_taken_over_once_and_then_not_used`
failed in CI with "timed out after 30s waiting for supervisor's script" (PR #373, run
46287627704, `integration (3.10, 2)`, head ac1789b6); a rerun of the failed cell passed.

Cause: a race in the test, not load and not a defect of LADO; the same shape as LAD-284. The
test sends `spawn sleep 0` to the supervisor, waits until the new worker's fake agent writes
its environment (`environ("worker")`), and at once sends the second script `sh sh again.sh`.
The worker's fake agent writes its environment as its very first act, while the supervisor's
`spawn_worker` call is still running: after it opens the worker's window, `runtime.spawn_worker`
still collects its warnings and `lado mcp` still has to answer. On a loaded runner that answer
came after the test's message, so LADO delivered the script with the result of
`spawn_worker` (openspec mid-turn-messages). The log shows it: the supervisor's terminal has
`spawn_worker: [...,'Messages that came during your turn:\n[from human] sh sh .../again.sh ...']`,
the message is `delivered`, and both agents stayed idle for the whole 30 s. The fake agent runs
only what is typed into its window; a command in a tool's result is text to it and never runs
(`agent_helpers.settled`'s docstring). So no timeout would have helped: the script could no
longer run. Load only widens the window between the worker's start and the spawn's answer.

The first script of the test is safe today only because `wait_idle("supervisor")` comes before
it; the second follows a turn with a LADO tool call and has no such wait.

Options weighed:

- A (taken): this file's `run_in_agent` waits for `agent_helpers.settled(SESSION, agent)`
  before it sends the script, as LAD-284 did for its tests. Every script of the file then
  starts only once the agent's earlier turn, and the reminder it owes, are over. Long-term
  cost: none beyond one wait; it uses the helper made for exactly this.
- B: wait for the spawn's answer (`spawn_text` in the supervisor's `seen.json`) after
  `spawn sleep 0` only. Closes this one point but leaves the next command added after any
  other tool call open to the same race. Long-term cost: the next flake of the same shape.
- C: make the fake agent run commands from mid-turn messages. Rejected by LAD-284 (D2): it
  changes a contract `test_mid_turn_messages.py` and others rely on. Long-term cost: a wider
  change to fix one test.
- Raising the 30 s timeout: useless, the command never runs.

## What Changes

- `tests/integration/test_github_login_takeover.py`: `run_in_agent` waits for the agent to be
  settled (`agent_helpers.settled`) before it sends the script; its docstring says why.
- `BACKLOG.md`: the open entry "Integration tests send a human command before the agent's turn
  and its reminder are over" names this third case (LAD-326, run 46287627704) and stays open.
- Neither a minor nor a patch of its own: tests only, users see nothing, so no CHANGELOG.md
  line, and no API, schema, MCP, CLI or UI change.

## Scope

- `tests/integration/test_github_login_takeover.py`, `BACKLOG.md`. Nothing in `src/` or `web/`.

## Out of scope

- `src/lado/github_takeover.py` and the fake agent: neither is at fault; the takeover worked
  (the worker got the entry's token) and the fake agent behaves as its contract says.
- The same `spawn sleep 0` in other files (`test_git_server_access.py`,
  `test_git_server_certificate.py`, `test_project_secrets.py`, `test_project_variables.py`,
  `test_login_shell.py`, `test_outside_variables.py` and others): checked, none sends the
  supervisor a command right after the spawn without a wait; the audit of the whole folder
  stays the BACKLOG.md entry's work, as LAD-284 left it.
- BACKLOG.md's P1 entry "`make check` fails on timeouts": this was a race, not a load timeout.
- A rerun plugin or a longer timeout: they hide the race, they do not close it.

## Acceptance criteria

- AC-1: `run_in_agent` in `test_github_login_takeover.py` waits for
  `agent_helpers.settled(SESSION, agent)` before sending the script; the tests' assertions are
  unchanged.
- AC-2: the race is shown by hand once: with the supervisor kept in a turn that makes a LADO
  tool call when the script is sent (the probe of task 1.1), the old `run_in_agent` times out
  with "waiting for supervisor's script" and a `Messages that came during your turn` line in the
  supervisor's terminal, and the new one passes. The build report quotes both; the probe is not
  committed.
- AC-3: with the fix, the failed test passes 20 times in a row alone (`-n0`), and the file
  together with `test_git_server_access.py` and `test_git_server_certificate.py` passes 3 times
  in a row under `-n auto`, each with `-m integration` and its exit status read. The build
  report gives the counts.
- AC-4: the BACKLOG.md entry names the LAD-326 case; the entries around it stay.
- AC-5: `make lint` and `make test` pass, and the pull request's description explains the cause
  as in Why.

## Impact

- `tests/integration/test_github_login_takeover.py` and `BACKLOG.md` only.
- No delta (`skip_specs` in `.openspec.yaml`): no behaviour rule changes; archived with
  `--skip-specs`.

## Decisions for the record

- Scale tweak: a test-only change of known shape, the fix of LAD-284 applied to one more test;
  review by precision.
- The wait goes into `run_in_agent`, not after the spawn alone: every script of the file follows
  some turn, and the helper costs nothing when the agent is already settled.
- `settled`, not `wait_idle`: idle comes a moment before the reminder of a human message makes
  the agent busy again (LAD-284, D1).
- Test layer: integration (`-m integration`), the test itself: real tmux, hooks and `lado mcp`
  make the race; no new test.
- The probe keeps the supervisor in a turn with a fake-agent command (`sleep` then `agents`),
  not by slowing product code: it holds the window open for sure and touches nothing in `src/`.
