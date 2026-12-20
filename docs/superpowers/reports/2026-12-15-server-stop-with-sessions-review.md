# LAD-406 server-stop-with-sessions: review report

Pull request #449 `feature/lad-406-server-stop-with-sessions` → `main`. Scale: full,
review depth breadth. Head reviewed: `816cc333`. In `server` mode `lado server stop`
refuses while sessions run and names them (`lado stop --all` stops everything, `--force`
stops the server anyway); `lado ui` moves a running server; `lado update` and
`lado uninstall` stop the sessions and the server, do their work and resume; a hook does
not wait on the held lock during an update; whoever removes a dead server's
`server.json` removes its socket too.

## Rounds

1. Local, breadth (spec, tests, silent failures, comments, types, general, architecture
   against AGENTS.md; UI screenshots against `docs/design/ui.md` and the mockup),
   `origin/main..816cc333`: F1-F4. External 1 (Claude Code GitHub Action): E1-E4, one of
   them the same as F4.

External rounds used: 1 of 2. Result: converged.

## Findings

- Confirmed, declined (all minor, none breaks behaviour): F1 (a blank line inside
  CHANGELOG's Fixed list), F2 (the uninstall integration test does not measure "each hook
  within 1 s"; the client's yield is pinned by unit tests and measured in
  `test_update_process.py`), F3 (the scenario "a hook's call cut by the stop" has no
  integration test of its own; the stop's waits did not change, and a repeated call under
  the same id is pinned by `test_hook_events_server.py`), F4 (`lado server` with a server
  running still suggests `lado server stop`, whose refusal names `--force`), E1 (the first
  start stamp of `restart` is outside the `try`: a traceback in a `LADO_HOME` without
  write access), E4 (a session started in the same milliseconds as
  `lado server stop --force` is missing from its warning).
- Refuted: E2 (the update and uninstall take `update.lock` with a wait, so the shared
  probe cannot break them), E3 (`--port 0` keeps the port by design, documented).

## Checks

- `make lint`: clean. Unit tests of the changed modules: 831 passed.
- `-m integration` `test_server_stop_sessions.py`, `test_uninstall_process.py`,
  `test_update_process.py`: 23 passed, 1 skipped in each mode.
- `openspec validate server-stop-with-sessions --strict` valid; trial archive and, after
  the archive, `openspec validate --specs --strict`: 100 passed.
- CI run 49505987431 on `816cc333`: `ci-ok` green on attempt 2; attempt 1 failed
  `integration (3.10, server, 1)` on
  `test_event_stream.py::test_the_server_stops_with_a_stream_open` (0.802 s against a
  0.8 s limit), a flake outside the change (LAD-401).
- Live (four CLIs: claude, codex, kilo, opencode) passed on `8a541b1b`; `816cc333` after
  it changes only `tasks.md`.

## Residual risk

- Not run locally: the full unit, integration, UI, container and smoke suites (CI ran
  them green).
- The scenarios of F2 and F3 have no tests of their own.
- The human's manual macOS check (Claude Code) by the pull request's checklist was still
  ahead at review.
- Found on the way: inside LADO's container (`LADO_CONTAINER=1` on the whole image) a
  server that a trial session's hook starts with another `LADO_HOME` takes itself for
  the container's server and stops all sessions when it stops; not seen in the supported
  container setup.
