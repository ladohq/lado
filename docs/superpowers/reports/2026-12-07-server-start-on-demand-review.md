# LAD-374 server-start-on-demand: review report

Pull request #419 `feature/lad-374-server-start-on-demand` → `main` (with LAD-373). Scale:
full, review depth full. Head reviewed: `cd9cdbe9`. With `LADO_AGENT_API=server` LADO
starts `lado server` itself when an agent's hook, `lado mcp`, `lado start` or `lado attach`
needs it and it is down (once per process, through one starter in `server_start.py`);
`lado doctor` shows the server; `lado update` and `lado uninstall` keep a server from
starting while they work; an agent's stop hook (`--stop`) starts no server; `lado server
stop` stops a server still starting; the error journal records `server:died` and
`server:start`; the LAD-373 flake is fixed in its test.

## Rounds

1. Local, breadth, `origin/main...a628bb57^`: findings F1-F4.
2. Local, precision, `..a628bb57`, `cfad0e15`; external 1 (Claude Code GitHub Action,
   https://github.com/ladohq/lado/pull/419#issuecomment-7424033351): E1-E4.
3. Local, precision, `..8412065a`; external 2
   (https://github.com/ladohq/lado/pull/419#issuecomment-7424334923): G1; the lead's manual
   check on a real Linux machine: H1, H2, C1.
4. Local, precision, `8412065a..cd9cdbe9`: no new findings; CI green.

External rounds used: 2 of 2; the delta `07c1a290` was read by the local round only.
Result: converged.

## Findings

- Fixed: F1 (important): `lado update` held no server lock when no server ran at the plan,
  so in server mode a session-end hook could start the old version (`a628bb57`).
- Fixed: F2 (important): the agent-api delta said "once per call" where the code starts
  once per process (`a628bb57`, `8412065a`).
- Fixed: F3 (minor): an `OSError` of the starter printed a traceback in `lado start` and
  `lado attach` (`a628bb57`).
- Fixed: E1 (important): restarting an old-version server could leave `lado ui` on the
  default address; `keep_down()` now holds the server until the new start, and a foreign
  address is refused (`8412065a`).
- Fixed: E2 (minor): `lado mcp`'s front spent its one start on an idle call (`8412065a`).
- Fixed: H1 (important): `lado server stop` during a server's start said "not running" and
  left it running; `run.stop_starting` waits for `server.json` and stops it, and says "not
  running" only with the lock free (`07c1a290`).
- Fixed: H2 (important, the human's option A): an agent's stop hook started the server on
  `lado stop`; `hook_argv` adds `--stop` for SESSION_END of every provider and the event
  goes to the queue (`07c1a290`, integration test `test_an_agents_stop_starts_no_server`).
- Fixed: C1 (important): the manual checklist in the PR description differed from the
  product; corrected item by item, step 9 added.
- Declined: F4 (minor): `lado doctor` shows `[FAIL] not running` for the fraction of a
  second a server starts; a second run shows `ok`.
- Declined: E3 (minor): two racing starters both print `started lado server`; the lock
  decides the outcome.
- Declined: G1 (minor): a starter returning `None` re-opens `server.lock` on each attempt;
  one cheap check per attempt, the budget does not grow.
- Refuted: E4: notes without a defect.

## Checks at `cd9cdbe9`

- `make lint`: clean. `make test`: 6999 passed, 14 skipped.
- Integration, six files, server mode 52 passed / 3 skipped, default mode 39 passed / 16
  skipped.
- `openspec validate server-start-on-demand --strict`: valid.
- CI run 47764198452: 33/33 pass, `ci-ok` and container ×4 included.

## Residual risk

- The live run was on `192ce370`, before the hook client, `server/run.py`, `cli.py` and
  `self_update.py` changed.
- The manual checklist was not rerun whole after `07c1a290`; its step 9 was not run on
  real Kilo and OpenCode.
- Agents launched before the update send their stop hook without `--stop` and may still
  start the server until their session restarts (expected for the old argv).
- macOS: the hook's start time (task 9.2) not measured; checklist steps 7 (macOS) and 8
  (Docker) left to the human.
- That H1 and H2 were red first is known from the developer's report only.
