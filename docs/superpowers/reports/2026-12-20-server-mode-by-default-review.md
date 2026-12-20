# LAD-412 server-mode-by-default: review report

Pull request #456 `feature/lad-412-server-mode-by-default` → `main`. Scale: full. Head
reviewed: `8c374d0e`. `LADO_AGENT_API` defaults to `server`: a normal install runs `lado
server` in the background while a session runs; `LADO_AGENT_API=inprocess` stays the
temporary way back; CI runs server mode by default with the `inprocess` dimension kept;
the docs say the server always runs and why. A return from `merge_ok` fixed `lado mcp`
starting while `lado update` from 0.51.0 moves the server: its front now waits up to 10 s
for the server LADO keeps down, the hook still queues at once.

## Rounds

1. Local, breadth over `origin/main...945e0929` (spec, tests, silent failures, comments
   and docs, types and invariants, general, architecture against AGENTS.md): F1-F5.
2. Local, precision over `945e0929..b82bb208`: no new defect. External round 1 (Claude
   Code GitHub Action, read the full `src/` diff): E1-E4.
3. Local, precision over `b82bb208..cdde986e`: no defect. External round 2: no findings,
   E5 an aside.
4. Return from `merge_ok` (the lead's run on the Linux check host found `lado mcp` ending
   on `KeptDown` during 0.51.0's server move). Local, precision over
   `cdde986e..8c374d0e`: F6, R1. No external round: the cap was used.

External rounds used: 2 of 2. Result: converged; CI on `8c374d0e` 33/33.

## Findings

- Confirmed, fixed:
  - F1 (important): `docs/design/agent-api.md` called `inprocess` the default mode in five
    places, `docs/cli.md` misstated the UI server's mode after an update (`b82bb208`).
  - F2 (important): the delta's failed-resume scenario promised a mode the code does not
    name (`b82bb208`, test
    `tests/test_self_update.py::test_a_failed_resume_names_the_session_s_mode_when_the_updater_s_start_takes_another`).
  - F3 (minor): test texts and skip reasons called `inprocess` the default (`b82bb208`).
  - F4 (minor): modules.md on `agent_api_mode` and `lado attach` (`b82bb208`).
  - E1 (important): doctor created `lado.db` in a home without one (`5fd5204d`, test
    `tests/test_doctor_server.py::test_server_mode_with_a_home_without_lado_db_tells_and_makes_none`).
  - E3 (minor): `_resume`'s defaulted parameters passed positionally (`5fd5204d`).
  - Not a review finding: the lado-check defect above, fixed in `8c374d0e`, red tests in
    `82f216f6`.
- Refuted:
  - E4: `cmd_attach` reads the shell's variable on purpose: an unset shell starts no
    server for a session whose passes are not in the server.
  - E5: `state.connect()` never migrates; another schema is a `SchemaError` that
    `sessions_needing` catches.
- Declined:
  - F5 (minor): the UI's update plan for a downgrade lacks the resume-mode line; a UI
    change was out of scope, the CLI plan says it.
  - E2 (minor): `print_plan` prints a mistyped `LADO_AGENT_API` as a mode; each resume
    then fails loudly with its resume command.
  - F6 (minor): the living spec's requirement title "A client gives up at once while
    LADO keeps the server down" no longer matches its body; a rename needs a RENAMED
    operation.

## Checks

Reviewer: `make lint` each round; `make test` 7488 passed (round 1); changed integration
files server 31 / inprocess 24; doctor and update tests 312 passed (round 3);
`tests/test_agent_client.py` 137 passed and `tests/integration/test_mcp_tool_calls.py`
57 passed, 1 skipped (round 4). Developer on `8c374d0e`: `make test` 7491 passed;
integration server 476, inprocess 391 passed; live Kilo 12, OpenCode 12, Codex 13 passed.

## Residual risk

- R1: right after 0.51.0's server move, a waiting `lado mcp` front may ask for a server at
  the moment 0.51.0's `lado ui --port` starts its own: two starters for one home. Hooks
  could already do so; only the real update shows it.
- Round 4's delta had no external reviewer.
- Not run by the reviewer: full integration in both modes and the UI suite (CI green),
  smoke and live. Claude Code takes the new `lado mcp` path only in the human's Mac check.
- Task 5.4 (manual checks after the review: the Linux check host's repeat, the human's
  Mac, the Docker image) was run by others, outside the change.
- An agent launched by an older LADO whose package is replaced by hand under a running
  session has no `LADO_AGENT_API`; its in-process launches would take `server` mode.
- The external reviewer is the same model family as the kit's agents.
