# LAD-436 agent-api-server-only: review report

Pull request #494 `feature/lad-436-agent-api-server-only` → `main`. Scale: full.
Head reviewed: `43613a54`. The Agent API has one transport left, `lado server`: the
in-process mode (`LADO_AGENT_API=inprocess`), `lado loop` and the CI dimension of the
mode are removed; sessions of the old mode resume on the server, the variable is ignored,
and agents of an earlier launch after an outside upgrade fail cleanly (one line in
`hooks.log`, `lado mcp` answering every call with the notice). After the human's Linux
check, `lado start` and `lado attach` restart a server of another LADO version on the
same address, and `lado doctor` warns about one.

## Rounds

1. Local, breadth, over `origin/main...8fcdfec8`: F1-F7.
2. Local precision on `8fcdfec8..fc2748b2`: no new finding.
3. External 1 of 2 (Claude Code GitHub Action; read all changed `src/` and CI; not docs,
   specs or tests): F8-F12.
4. Return from `merge_ok` (the human's Linux check): local precision on
   `fc2748b2..43613a54` (`server/run.py` `ensure`/`restart`/`other_version`,
   `loop.ensure`, `cmd_start`/`cmd_attach`, `doctor.check_server`, deltas, docs, tests):
   no new finding beyond F13, which it fixes.
5. External 2 of 2 on the delta (read the changed `src/` in full, not tests or docs):
   F14-F16.

External rounds used: 2 of 2. Result: converged; CI on `43613a54` green (33 checks,
`ci-ok`).

## Findings

- F1 (local, important, fixed in `fc2748b2`): code comments and docs still described two
  Agent API modes or the `lado loop` process.
- F2 (local, important, fixed in `fc2748b2`): delta spec titles named the removed mode and
  a requirement named a removed MCP backend; now RENAMED / REMOVED+ADDED, scenario counts
  compared, trial archive clean.
- F3 (local, minor, fixed in `fc2748b2`): `Keeper._session`'s no-socket branch untested;
  test added.
- F4 (local, minor, fixed in `fc2748b2`): test leftovers of the removed mode.
- F5 (local, minor, fixed in `fc2748b2`): `state.home_not_made`'s unused process-wide
  branch.
- F6 (local, minor, fixed in the PR body): unit count in the description.
- F7 (local, refuted): spec "within a second" vs the test's `KEEP_EVERY + 1`.
- F8 (external, minor, declined): the notice front echoes an empty `protocolVersion` for
  an invalid `initialize`.
- F9 (external, minor, declined): a stale older `lado loop` holding the lock is skipped
  silently; its main effect is handled by F13's fix.
- F10, F12 (external, refuted): old job names in branch protection (only `ci-ok` is
  required); an old record key (no reader left).
- F11 (external, minor, declined): style.
- F13 (the human's Linux check, important, fixed in `43613a54`): after an outside upgrade,
  `lado stop` + `lado start` put the session on the earlier LADO's still-running server;
  `ensure` now restarts a server of another version, `doctor` warns.
- F14 (external, minor, declined): uneven docstring wrapping, one overlong docs line.
- F15 (external, minor, declined): an older install on the same `LADO_HOME` would restart
  a newer server; outside the supported setup.
- F16 (external, refuted): the restart keeps the old address.

## Checks

`make lint` green on `43613a54`; `make test` 7554 passed, 14 skipped (developer); unit
files of the restart 424 passed and `tests/integration/test_server_passes.py` 6 passed
(reviewer). `openspec validate --specs --strict` 103 passed after the archive. PR CI run
51589407253: 33 pass, longest integration shard 516 s.

## Residual risk

- Live tests not run, though the PR changes `providers/`, `agent_client.py`,
  `mcp_server.py`, `runtime.py`, `agent_env.py` and `tests/live/` comments.
- The Linux re-check and the Mac check of the fixed checklist were not yet run at merge.
- One unnamed integration failure in 1 of 7 developer runs, not reproduced.
- A restart of another version's server cuts in-flight calls of other sessions' agents,
  as `lado ui`'s restart does (the human's option).
- The external reviewer read no docs, specs or tests and is of the same model family as
  the kit's agents.
- Size: 896 added non-test lines against the ~600 threshold (one PR by the human's
  choice).

## Found on the way

- `agent_api` keeps a dead tokenless request path (BACKLOG P3, added in `fc2748b2`).
