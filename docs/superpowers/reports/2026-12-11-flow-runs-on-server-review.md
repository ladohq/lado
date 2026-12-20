# LAD-390 flow-runs-on-server: review report

Pull request #441 `feature/lad-390-flow-runs-on-server` → `main`. Scale: full, review
depth breadth first. Head reviewed: `2a4b3f12`.
With `LADO_AGENT_API=server`, `flow_start` and `flow_cancel` run in `lado server` as long
operations on the session's recorded environment; a run's end in `flow_advance` and the
UI's Finish run their git on the session's environment and tmux socket; a run start
broken by a server restart is found by `flow_status` and not started twice.

## Rounds

1. Local, breadth, `62de0f6e..4938d202` (spec, tests, silent failures, comments, types,
   general, architecture against AGENTS.md): F1-F3. External 1 (Claude Code GitHub
   Action): F4 (important), F5.
2. Local, precision, `4938d202..2a4b3f12` (the fix and its other instances: the spawn
   path shares the rule, `_release` frees only its own claim, a cancel and a start of
   one folder share a key). External 2 (request 08:28:23Z, finished 08:29:26Z): F4 and
   F1 confirmed fixed, F6; it read `src/` only, not tests, spec or docs.

External rounds used: 2 of 2. Result: converged.

## Findings

- Fixed in `e363d3bb`, spec `2a4b3f12`: F4 (important): `flow_start` cleared as a
  leftover the branch of another live run or worker whose folder slugged to the same
  name; a branch any run or agent row has is now never cleared and the start is refused
  with its owner, tests `test_a_start_never_clears_the_branch_of_another_run_of_its_folder`,
  `test_a_spawn_never_clears_the_branch_of_a_run_of_its_name`,
  `test_a_start_of_a_folder_being_started_under_another_name_is_refused`.
- Fixed in `e363d3bb`: F1 (minor): an unnamed start read the taken folders before its
  claim, so a start that had just stored its row could be taken for a leftover; test
  `test_a_start_without_a_name_skips_a_folder_another_run_has`.
- Declined: F2 (the UI's gate answer of a session from before LADO recorded sockets;
  `lado update` restarts such sessions, the message stays queued), F3 (no integration
  test of a restart during `flow_cancel`; the route is shared with the tools that have
  one, and a cancel holds no git), F5 (`forget_session` and the finish locks; forget
  needs a stopped session and deletes its rows first), F6 (a run start and a worker
  start of one folder claimed in two maps; needs two concurrent calls of one supervisor
  with a worker named as a run's folder).

## Checks

- `make lint`: clean. `make test`: 7306 passed, 14 skipped.
- Integration (round 1): default mode 30 passed, 44 skipped; server mode 70 passed,
  4 skipped.
- `openspec validate flow-runs-on-server --strict`, the trial archive and
  `openspec validate --specs --strict`: green.
- CI on `2a4b3f12`: 33 of 33, `ci-ok` included, after two reruns of `unit (3.10)` for
  the timing flake `test_a_session_start_s_wait_for_mcp_ends_within_the_hook_s_deadline`
  (1.74 s and 1.54 s over a 1.5 s bound), task LAD-393.
- Live: the new case on 4 CLIs by the developer (about $0.012), not re-run by review.
- Manual: the checklist in LADO's container (Kilo), on `lado-check` (Kilo 7.8.40 and
  OpenCode 1.19.6, 16 of 16) and on the human's macOS (Claude Code 2.1.341, 8 of 8).

## Residual risk

- F6's race of a run start and a worker start of one folder at the same moment.
- `flow_start` in server mode is about 5 ms (+24 %) slower than the default mode, above
  the brief's 20 %.
- `make test-ui`, `make test-container`, `make test-smoke` and the full integration
  suites ran in CI only.
- Found on the way, as tasks: LAD-393 (the CI timing flake), LAD-394 (`BrokenPipeError`
  from `lado log`).
