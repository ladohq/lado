## 1. Timings and the red tests

- [ ] 1.1 Timings on `main`, Linux in LADO's container, `LC_ALL=C`, successful calls only,
  median of 20: `flow_start` with the fake agent in the default and in `server` mode; the
  turn-end hook and `list_agents` in the default mode; one real `flow_start` per CLI against
  the 120 s deadline; the UI's Finish with a login shell. Check: the numbers in the build
  report; a start or cancel that may pass 120 s stops the build (ask the human).
- [ ] 1.2 The negative tests, red on `main`'s code (plan, task 1): `flow_start` and
  `flow_cancel` in `server` mode not made in the supervisor's process tree (no git there,
  no SDK module loaded); the git of a run's end by `flow_advance` with the session's mark
  and without `SERVER_ONLY`; the UI's Finish and a gate's answer that ends a run the same,
  in both modes; the server killed during a `flow_start` poll: "restarted during
  flow_start; check flow_status", one run, no second `git worktree add`. Check: the command
  and red output in the build report and the pull request, or `xfail(strict=True)`
  committed first.

## 2. The call route

- [ ] 2.1 `flow_start`, `flow_cancel` in `SERVER_TOOLS`, `WHERE_SEEN` (`flow_status`) and
  `LONG_TOOLS` (120 s); `flow_start` in `ENVIRONMENT_TOOLS` (D1); the front's "tool the
  server does not run yet" test moves to `start_session`. Check: `tests/test_agent_client.py`,
  `tests/test_agent_socket.py`, `tests/test_mcp_stdio.py`; `TOOL_TIMEOUT` still 150.
- [ ] 2.2 `mcp_server`'s `flow_start` binds `runtime.git_environment` for the call; the
  refusal of a session without the record names `flow_start` before any git (D2). Check:
  `tests/test_runtime.py` / `tests/test_runs.py` (one resolve, the refusal before any git),
  `tests/test_agent_api*.py` (an `inherit` session's sent environment journaled nowhere).

## 3. The run rules

- [ ] 3.1 The set of runs being started or cancelled and its lock; `_new_name` counts it;
  the two refusals (D3). Check: `tests/test_runs.py` (same name while held, two without a
  name, a cancel while one runs, the pair released after an exception).
- [ ] 3.2 `runtime._clear_leftover` made general (`what`), called by `runs.start` before
  `git worktree add` when the run's branch exists; the line in `notices` (D4). Check:
  `tests/test_runs.py` with a real repository (empty leftover cleared, worktree folder
  gone, a commit, an uncommitted or an ignored file refused), `tests/test_runtime.py` for
  the spawn's wording unchanged.
- [ ] 3.3 A repeated `flow_cancel` of a cancelled run closes its workers still left; none
  left: refused as before (D5). Check: `tests/test_runs.py`.
- [ ] 3.4 `runs._commit` binds `git_environment` around the store and `_arrived` when the
  move ends the run; no resolve for other moves (D6). Check: `tests/test_runs.py` (a
  refusal leaves the run open in its step with its worktree, branch and workers; no login
  shell for a move to a work step).

## 4. The UI and the finish

- [ ] 4.1 `runtime.acting_for_session`; `server/app.py`'s `finish` and `answer_gate` inside
  it, in both modes; the reads stay outside (D7). Check: `tests/test_server_*.py` (the
  binding, the refusal of a session without the record shown as the action's error).
- [ ] 4.2 The finish's lock file per worker in place of `_finishing` (D8). Check:
  `tests/test_runtime.py` (held by another process: refused; a killed holder: not
  refused; the folder removed by `lado forget`).

## 5. End to end

- [ ] 5.1 `tests/integration/test_mcp_tool_calls.py` and `test_flow_runs.py`, `server` mode:
  task 1.2's tests green; a start held 55 s reaches its result; the deadline (shortened in
  the test) with "still running" and the run started; the same name refused while held; a
  retry after a cut start clears the empty leftover; a repeated cancel closes the worker a
  cut cancel left; the isolation case of D9 (A held in `post-checkout` with its mark; B's
  hook, `list_agents` and `flow_cancel` within 2× its baseline and under 1 s), shown red
  once by a temporary commit (command and output in the pull request, then reverted).
- [ ] 5.2 The UI's Finish and gate answer against a real `lado server` with the session's
  mark, in both modes; `lado finish` refused while an agent's finish is held. Check:
  `uv run pytest -m integration -n auto <files>`.
- [ ] 5.3 `tests/integration/test_flow_runs.py` whole in both modes. Check: `uv run pytest
  -m integration -n auto tests/integration/test_flow_runs.py` with and without
  `--agent-api server`; CI's `make test-integration` and `make test-integration
  AGENT_API=server`.
- [ ] 5.4 The regression run: `make lint`, `make test`, `openspec validate --specs
  --strict`; `ci-ok` green.

## 6. Live and timings

- [ ] 6.1 `tests/live/`: a `server`-mode case per CLI where the supervisor starts a run,
  its worker reports, and the run ends with its worktree and branch removed. Run with
  `make test-live-local` in LADO's container on the four CLIs (Claude Code if the live
  token allows, else named), OpenRouter's account balance checked first, the cost reported
  (over $1: ask the human).
- [ ] 6.2 Timings after, as in 1.1, on the branch: the default mode's hook and
  `list_agents` within 10 % of main's (else stop and ask the human); `flow_start` in
  `server` mode within 20 % of the default mode's (else a finding for the lead).

## 7. Docs

- [ ] 7.1 `docs/design/agent-api.md` (decision 8's row, "Not built yet", the long tools, a
  run's end), `docs/design/agents.md`, `docs/design/modules.md`, `docs/design/ui.md` (Finish
  and a gate's answer on the session's environment), `docs/cli.md` (`lado finish` refused
  while another finish runs), CHANGELOG.md under 0.52.0 (D12). Check: read against the code.

## 8. Manual checklist

- [ ] 8.1 In the pull request from the start, by the brief's standing rules; run word for
  word on Linux in LADO's container with a real agent before the review, then on
  `lado-check` (Kilo and OpenCode), fixed, then by the human on macOS (Claude Code): a real
  supervisor starts a run and takes it to its end; the end's git with the session's mark; a
  `flow_start` held over 50 s reaches its result; the server killed during `flow_start`
  once git's hold began (the hook's mark, not a sleep), three times in a row: "check
  flow_status", one run, the round counted only when the leftover or the hold was there;
  the UI's Finish with the session's mark; the default mode as before; `cat errors.jsonl`
  whole.
