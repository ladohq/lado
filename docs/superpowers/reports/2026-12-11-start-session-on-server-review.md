# LAD-395 start-session-on-server: review report

Pull request #445 `feature/lad-395-start-session-on-server` → `main`. Scale: full, review
depth breadth first. Head reviewed: `251b3de9`.
With `LADO_AGENT_API=server`, `start_session` runs in `lado server` as a long operation on
the calling session's recorded environment and tmux socket; the new session's passes run
in the server, no process of the agent's tree becomes the parent of its `lado loop`, and
`lado mcp` in server mode loads no MCP SDK. A start cut by a server restart is not started
twice: the agent is told to check the session list.

## Rounds

1. Local, breadth, `origin/main...6932fd66`: F1-F5, S1.
2. Local, precision, `6932fd66..74a0c78c`: no new finding. External 1 (Claude Code GitHub
   Action), `origin/main..74a0c78c`: F6; it read all of `src/`, not tests, docs or spec.
3. Local, precision, `74a0c78c..fdd06a12`. External 2, the delta: no defect. CI then: F7.
4. Local, precision, `fdd06a12..140f41db`: F8 refuted. The external cap reached; local
   round only, as the supervisor agreed.
5. Local, precision, `140f41db..251b3de9` (spec text only): F9 declined.

External rounds used: 2 of 2. Result: converged.

## Findings

- Fixed in `74a0c78c`: F1 (important): the scenarios "A repeat after a start that was
  made" and "Two processes at once" had no test; the second test was red and fixed
  `runtime._start_session` (the loser of `add_session` now gets `SessionExists`).
- Fixed in `74a0c78c`: F4 (minor): a nameless `tools/call` answered by the front itself,
  now in the spec.
- Fixed in `fdd06a12`: F6 (important): `check_repo` ran git on the server's environment
  while acting for a caller; test
  `test_runtime_start_approved.py::test_every_git_of_a_start_acting_for_a_caller_runs_on_the_agents_environment`
  (red first).
- Fixed in `140f41db`: F7 (blocker, from CI): the workspace (`LADO_REPOS`) was read from
  the server's environment while acting, which broke project sessions' `start_session` in
  server mode; test
  `test_projects_core.py::test_acting_for_a_session_the_workspace_is_its_record_s_never_the_process_s`,
  seen red against the old code.
- Fixed in `251b3de9`, as the human chose: F2 (important): the spec's "no process whose
  ancestor is the supervisor's lado mcp" was false for a server that `lado mcp` started on
  demand; the requirement narrowed and a scenario added; the detach is a later change.
- Accepted by the human: F3: `start_session` in server mode about 16 ms (+30 %) slower than
  the default mode, above the brief's 20 %.
- Declined: F5 (a human's own `lado start` of a name being started gets the agent-worded
  refusal; one text in both modes by design, seconds wide), F9 (the new scenario states a
  known limit rather than new behaviour).
- Refuted: S1 (`lado attach` and the resume after `lado update` skip the 10 s throttle as
  they must), F8 (a record without `LADO_REPOS` means the default, by the default mode's
  meaning).

## Checks

- `make lint`: clean. `make test` at `140f41db`: 7329 passed, 14 skipped, 1 flake
  (`test_agent_socket.py::test_a_call_takes_a_body_over_the_other_routes_cap_up_to_a_file_s`,
  BrokenPipeError under load, passed alone twice, not touched by the PR).
- `test_project_*.py`: 24 passed in each mode.
- `openspec validate start-session-on-server --strict`, the trial archive and
  `openspec validate --specs --strict`: green (100 passed).
- CI on `251b3de9`: 33 of 33, `ci-ok` included.
- Live at `251b3de9`, the new case: codex, kilo, opencode 3 of 3, about $0.02; Claude Code
  not run (the live token has no login).
- Manual at `251b3de9`: `lado-check` (Kilo 7.8.40, OpenCode 1.19.6) passed, no product
  defect; the human's macOS (Claude Code 2.1.345, macOS 27.2.1) all 7 steps matched: the
  new session's Claude Code signed in from the keychain, all three server kills held. The
  optional login-window step was not run.

## Residual risk

- The login window on macOS and its keychain write from a server an agent started: not
  checked.
- Live for Claude Code not run.
- The smoke and container layers ran only in CI.
- A half-made session after a cut between its row and its window is left as is (the
  human's choice, BACKLOG).
- A server the supervisor's `lado mcp` started stays its child until a later change
  detaches it.
