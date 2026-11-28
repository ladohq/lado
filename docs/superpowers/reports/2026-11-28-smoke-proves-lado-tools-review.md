# LAD-322 smoke-proves-lado-tools: review report

Pull request #370 `feature/lad-322-smoke-catches-breakage` → `main`. Scale: full, review
breadth-first. Head reviewed: `643e78f8`. The smoke now proves, for all four CLIs, that each
reaches LADO with its hooks and that `lado mcp` lists its tools and runs them: a fake chat
completions server drives Kilo and OpenCode as the Anthropic and Responses fakes drive
Claude Code and Codex, through one scenario (shell, `list_agents`, `send_message` to the
human, end of turn), and `check_lado_tools` checks the `list_agents` answer and the message
in LADO's database. Each smoke cell's log names each test's own time (`--durations=0`). No
product code changed.

## Rounds

1. Local, breadth-first, `origin/main...643e78f8` (lenses: spec, tests for false greens,
   silent failures, comments, general and AGENTS.md architecture): F1, F2 minor declined.
   External 1, Claude Code GitHub Action (request 20:21:12Z, "Claude finished" 20:22:05Z):
   read `tests/fake_endpoint.py`, `tests/smoke/test_smoke.py`, `scripts/smoke_ci.py`,
   `tests/test_smoke_ci.py`; not `tests/test_fake_endpoint.py`, the docs or openspec, read
   locally. E1, E2 minor declined, E3 refuted.

External rounds used: 1 of 2.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| F1 | The docstring of `tests/fake_endpoint.py` and `docs/testing.md` promise `RUN_MCP` for Codex too; `Responses` has no such branch | minor | declined: no test sends it to Codex |
| F2 | Test times in the PR description come from the previous head's run; on the last head macOS Kilo took 49.6 s, OpenCode 50.0 s | minor | declined: the 60 s limit holds, about 10 s to spare |
| E1 | The answer of `send_message` is not read | minor | declined: the row in LADO's database is checked, which is stronger (D4) |
| E2 | `ChatCompletions` takes the first offered tool ending in `_<tool>` | minor | declined: by design (D2); the smoke has one MCP server |
| E3 | `_lado_step` looks only at the last message's result ids | — | refuted: `SEND_CALL`/`MCP_CALL` are checked before `SHELL_CALL`, so a batch of results advances right |

Metrics: 1 local round, 1 external, 0 substitute; 2 local findings confirmed (minor), 2
external confirmed (minor), 1 refuted; no fixing commits; 0 findings in code changed by the
developer's clean-up.

## Checks at `643e78f8`

- `make lint`: clean
- `make test`: 6268 passed, 14 skipped
- `tests/test_fake_endpoint.py`, `tests/test_smoke_ci.py`, `tests/test_ci_workflow.py`: 150
  passed
- `openspec validate smoke-proves-lado-tools --strict`: valid; trial archive and `openspec
  validate --specs --strict`: 92 passed
- CI: 27/27 pass, `ci-ok` pass; eight smoke cells without a skip (claude 21, codex 18, kilo
  15, opencode 15 passed, Linux and macOS); `mergeStateStatus: CLEAN`
- Each new check was shown red on a deliberate breakage (build report): `list_agents`
  raising, `send_message` not writing, Claude without LADO's MCP server, the fake without
  its guard.

## Not checked, residual risk

- The smoke was not run locally (it needs the real CLIs; CI runs it); the breakages were
  not reproduced by the reviewer, who relies on the build report's commands.
- Kilo and OpenCode on macOS vary from run to run on the same code (24.6 → 49.6 s, 37.2 →
  50.0 s): a slower runner may cross the 60 s limit.
- `make check`, integration and UI as a whole not run locally (CI green).
- `providers/`, `hooks.py`, `mcp_server.py`, `runtime.py`, `agent_env.py` and `tests/live/`
  unchanged: no live tests needed before the merge.

Found on the way: the smoke fixture does not clear `OPENROUTER_API_KEY`, so
`test_each_clis_login_is_read_from_its_own_command[kilo|opencode]` fails locally when it is
set (to BACKLOG.md).
