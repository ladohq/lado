## 1. The red tests

- [ ] 1.1 The negative tests of D6 on `main`'s code: `lado update` and its rollback from
  another socket move the session to the updater's socket; `lado attach` from another
  socket says `No running session`; `lado start` over a session on another socket starts
  a second copy. Check: the command and red output in the build report and the pull
  request, or `xfail(strict=True)` committed first.

## 2. The fix

- [ ] 2.1 `lado loop` runs its passes on the recorded socket (D4). Check:
  `tests/test_loop.py`.
- [ ] 2.2 `lado attach` on the recorded socket (D3). Check: `tests/test_cli.py`,
  `tests/integration/test_session_sockets.py` (attach, the loop brought back).
- [ ] 2.3 `lado start`'s refusal on the recorded socket, the socket named (D5). Check:
  `tests/test_runtime.py`, `tests/integration/test_session_sockets.py`.
- [ ] 2.4 `lado update`'s resume and rollback with the recorded socket; `resume_command` in
  every printed resume line (D1, D2). Check: `tests/test_self_update.py`,
  `tests/integration/test_update_process.py` in both modes (update, rollback, one server,
  the socket kept).

## 3. Docs

- [ ] 3.1 docs/cli.md (`lado update`, `lado attach`, `lado start`), docs/design/modules.md
  where it describes these modules, the docstrings, CHANGELOG.md under 0.52.0 Fixed.
  Check: `make lint`; each doc true to the code.

## 4. End to end

- [ ] 4.1 `make test`, the changed integration files with `-m integration` in both modes
  (`--agent-api server`), `openspec validate commands-follow-session-socket --strict`
  and the trial archive. Check: the numbers in the build report.
- [ ] 4.2 The live run on four CLIs, OpenRouter's balance checked first, the cost reported
  (D7). Check: the result and the cost in the build report; a CLI not run named with its
  reason.
- [ ] 4.3 CI green (`ci-ok`).
- [ ] 4.4 The manual checklist in the pull request from the start, run word for word by the
  developer in LADO's container on a real agent before the review; then on `lado-check`
  (Kilo, OpenCode), the checklist corrected, then the human on macOS (Claude Code,
  `DISABLE_AUTOUPDATER=1`, `--model haiku`). Both modes, two sockets of its own: update
  (a trial install) from socket B resumes on A, `lado ls` from A shows it running and B
  has no windows of it, no message typed twice; attach from B; start from B refused, no
  second copy; a session without a recorded socket as before; the default socket as
  before; `cat errors.jsonl` whole. Check: the reports of both machines.
