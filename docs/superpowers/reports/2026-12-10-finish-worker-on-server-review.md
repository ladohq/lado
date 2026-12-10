# LAD-387 finish-worker-on-server: review report

Pull request #437 `feature/lad-387-finish-worker-on-server` → `main`. Scale: full, review
depth breadth first. Head reviewed: `92f9f6eb`. With `LADO_AGENT_API=server`,
`finish_worker` runs in `lado server`: git on the worker's worktree and branch runs on the
session's agents' environment, the window closes on the session's tmux socket, and a
repeated call after a server restart does nothing twice.

## Rounds

1. Local, breadth, `dc058f35..7fb0d775` (all lenses, architecture against AGENTS.md):
   F1, F2; external 1 (Claude Code GitHub Action, request 12:04:02Z): F3, E1-E4.
2. The human declined the merge at `merge_ok` to have F1 and F3 fixed.
3. Local, precision, `7fb0d775..92f9f6eb` (5 files, +15/-8): no findings; external 2
   (request 12:25:27Z): no findings.

External rounds used: 2 of 2. Result: converged.

## Findings

- Fixed in `92f9f6eb`: F1 (minor): `mcp_stdio`'s server failure added "check <where>
  before calling it again" to 4xx refusals too, though nothing ran; the advice now follows
  a 5xx only, with a 409 test seen red before the fix.
- Fixed in `92f9f6eb`: F3 (minor): the isolation test waited for hook A with
  `time.sleep(1)`, so B could be measured before the hold began (a false green); the hook
  now writes a `holding` marker the test waits for.
- Declined: F2 (minor): the live case's `state.ANSWERED in {...}` also passes on a single
  `send_message`; the move to the server is proved by the SDK check in `/proc/<pid>/maps`
  and the integration tests.
- Refuted: E1 (the explicit `env=` of `_run_git` is not on `finish_worker`'s path; a trap
  for later moves of run tools), E2 (covered by
  `tests/test_agent_socket.py::test_a_started_call_that_failed_keeps_its_failure_for_a_repeat`),
  E3 (`tests/test_agent_env.py::test_a_resolve_knows_whether_it_acts_for_a_session`
  exists), E4 (a string annotation).

## Checks at `92f9f6eb`

- `make lint`: clean. `make test`: 7216 passed, 14 skipped.
- `tests/integration/test_mcp_tool_calls.py`: default mode 5 passed, 16 skipped; server
  mode 20 passed, 1 skipped.
- CI: 33 of 33 checks green, `ci-ok` included (smoke on Linux and macOS, integration in
  both modes).
- Live: the new case on 4 CLIs (developer's run, before `92f9f6eb`, whose delta does not
  touch the live path).
- Manual: the checklist in LADO's container (Kilo, both modes, `kill -9` for the stop), on
  `lado-check` (Kilo and OpenCode, both modes, all steps passed) and on the human's macOS
  (Claude Code, both modes, steps 1-5 passed; the cleanup finished by hand for a mistake of
  the checklist).

## Residual risk

- F2: the live case's check of the answer is weak.
- The UI's Finish button (`POST /api/sessions/{name}/agents/{agent}/finish`,
  `finish-preview`, agent details) still runs git on the server process's environment;
  older than this change, left to the lead.
- A warm `finish_worker` is about 7 ms slower; accepted by the human.
