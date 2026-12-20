# LAD-408 commands-follow-session-socket: review report

Pull request #452 `hotfix/lad-408-session-socket-commands` → `main`. Scale: hotfix, review
depth precision, widened for `self_update.py`, `loop.py`, `cmd_attach` and
`_start_session`. Head reviewed: `ab036fca`. `lado update`, its resume after a failed
install and its rollback resume each session on its recorded tmux socket; `lado attach`
and the session's `lado loop` act on that socket; `lado start` over a session running on
another socket refuses and names it; every printed resume command starts with
`LADO_TMUX_SOCKET=<sock> ` when the socket is not the shell's.

## Rounds

1. Local, precision over `origin/main...cd1b6680` (spec, tests, silent failures, docs,
   architecture against AGENTS.md): F1-F3. The new unit tests run on `main`'s `src/`:
   9 failed, 6 passed (red first reproduced).
2. Local, precision over `cd1b6680..ab036fca` (the fixes, a BACKLOG entry): nothing new.

External round 1 (Claude Code GitHub Action) on `origin/main..ab036fca`: read the whole
`src/` diff, not the docs, openspec files or tests; no blocker, one nit (E1).

External rounds used: 1 of 1 (hotfix cap). Result: converged.

## Findings

- Confirmed, fixed in `89e3caf4`: F1 (important: the UI's update plan built the "its tmux
  session is gone" resume command by hand, without the socket prefix; now through
  `runtime.resume_command`, test
  `tests/test_server_system.py::test_the_plan_names_the_socket_in_a_gone_session_s_resume_command`),
  F2 (minor: an unwrapped paragraph in `docs/cli.md`), F3 (minor: a test name promised a
  resume it does not check).
- Refuted: E1 (`loop.run` reads the recorded socket once at its start; no running loop
  can meet a re-record, since a hand resume needs the session stopped or its tmux gone,
  and `lado start` over a running session is refused).
- Declined: none.

## Checks

- `make lint`: clean. `tests/test_server_system.py tests/test_self_update.py`: 104 passed
  on `ab036fca`.
- `-m integration` changed files on `cd1b6680`: 24 passed in each mode (default and
  `server`); the later commits touch no integration path.
- `openspec validate commands-follow-session-socket --strict` and the trial archive
  green; after the archive `openspec validate --specs --strict`: 100 passed.
- CI on `ab036fca`: `ci-ok` green.
- Live (four CLIs, by the build report): Codex 13, Kilo 12, OpenCode 12, Claude Code 11
  plus 2 known skips, about $0.25; not rerun by the reviewer.
- Manual checklist: the developer in LADO's container, `lado-check` (Kilo, OpenCode), then
  the human on macOS (Claude Code): passed.

## Residual risk

- Not run locally: the full unit, integration, UI, container and smoke suites (CI ran
  them green).
- Out of scope by design: a resume by hand of a stopped session from another shell takes
  that shell's socket; a resumed session's Agent API mode follows the updater.
- Found on the way: the supervisor-ended notice's `lado start` names no socket (BACKLOG,
  P3). CI cell `integration (3.10, server, 3)` ran close to its 15-minute limit (14:56 on
  the first head, 13:20 on `ab036fca`).
