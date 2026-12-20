# LAD-370 server-half-launch-data: review report

Pull request #416 `feature/lad-370-server-half-launch-data` → `main`. Scale: full, review
depth breadth. Head reviewed: `8ba2aff8`, base `414b5f4d`. With `LADO_AGENT_API=server` a
hook's server half no longer reads the server process's own environment: the model
server's key and Claude's server come from the launch's data (`providers/base.HookLaunch`
passed to `parse_event`), a request names its session and agent in headers checked against
the token (400 without them, 401 for another launch), each session records its tmux socket
(schema 46→47) and the server types on it (`tmux.using`), and a schema error through the
server is answered as in one process.

## Rounds

1. Local, breadth, `414b5f4d..8ba2aff8`: `agent_api`, `tmux`, `state`, `runtime`,
   `agent_socket`, `agent_client`, `agent_token`, `mcp_stdio`, `providers/*`,
   `model_settings`, the docs and the tests read by hand against the spec, `tasks.md` (all
   tasks checked) and AGENTS.md's design principles. Findings m1-m3.
2. External 1, Claude Code GitHub Action (request 07:42:56Z, finished 07:43:16Z, updated
   07:44:17Z): E1-E4, no blockers. It read the diff of 7 files (`agent_api`,
   `agent_token`, `agent_client`, `mcp_stdio`, `runtime`, `agent_socket`, `tmux`); `state.py`
   (the migration), `providers/base.py`, `claude.py`, `codex.py`, `opencode_family.py` and
   the tests were read only by the local round.

External rounds used: 1 of 2. Result: converged.

## Findings

- Declined: m1 (minor): the BACKLOG entry "The UI's server types on its own tmux socket" is
  under P3 while the build report calls it P2; the tier is the human's choice.
- Declined: m2 (minor): the server calls `provider.launched_on(agent)` on every hook event
  (Claude reads `settings.json`), needed only on `StopFailure`; the hook's median in server
  mode is 39 ms before and after.
- Declined: m3 (minor): the two "no recorded tmux socket" lines differ in format
  (`runtime._type` names no event).
- Declined: E1 (minor, latent): `tmux.NoSocket` is a `TmuxError`, so the wrappers that
  let only `TmuxMissing` through (`has_session`, `window_names`, `pane_pids`, `popup`,
  `loop.tmux_gone`) would read it as "the session is gone"; no path of the hook reaches
  them with `NoSocket` today. To heed when later steps wrap the UI's and the loop's calls in
  `tmux.using`.
- Declined: E2 (minor, latent): `report_error` without names would get 401; all four
  callers pass names.
- Declined: E4 (minor): no client test for a 409 without `versions`; the server side is
  pinned.
- Refuted: E3 ("old clients get 400"): Agent API v1 is not released yet, and the client
  and the server are installed together.

Metrics: 1 local round, 1 external, 0 substitute; confirmed locally 3 (minor), externally 3
(minor, two latent); refuted externally 1; 0 findings in code changed by the developer's
clean-up.

## Found on the way

Nothing new outside the task; the developer's BACKLOG entry (the UI's server types on its
own tmux socket) is confirmed, its tier is m1.

## Checks at `8ba2aff8`

- `make lint` clean; unit tests of the touched files 1482 passed; the developer's full
  `make test` 6785 passed, 14 skipped.
- Integration (`test_hook_events_server`, `test_provider_refusals`, `test_mcp_start`,
  `test_agents`): inprocess 52 passed, 3 skipped; `--agent-api server` 53 passed,
  2 skipped.
- `openspec validate server-half-launch-data --strict` valid; trial archive with
  `validate --specs --strict` 99 passed.
- Live: the developer's `make test-live-local` 4/4 (about $0.176).
- CI: 33/33, `ci-ok` green; the pull request `CLEAN`.

## Residual risk

- `lado update <0.50.x>` with the backup's restore did not run (refused in the container);
  only the manual restore of the copy and the unit test of step 46→47.
- The manual check on a Mac (Claude Code) and on Linux with Kilo/OpenCode in both modes is
  left to the human and the lead.
- One line of errors.jsonl in the developer's manual server-mode check was not read; the
  integration test of an older schema in server mode checks that the journal is empty and
  is green.
