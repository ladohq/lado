## 1. The token module

- [x] 1.1 Unit tests in `tests/test_agent_token.py` (plan, Task 1): the round trip, also
  with `|`, `.` and non-ASCII names; the same launch the same token, another launch
  another; every changed part refused with its reason; a key id that is a path; a key
  that is gone; the first key of mode 600 in folders of 700 under umask 022; `verify`
  makes no key; two keys both verify; `refusal`'s three answers, its log lines without the
  token, the no-token line once per launch and with no folder; a gone key's refusal names
  the way out, restart the session (D14) (AC-1, AC-2, AC-6). Check: red first (no module),
  recorded in the build report.
- [x] 1.2 `src/lado/agent_token.py`: `VARIABLE`, `mint`, `verify`, `Refused`, `refusal`,
  `keys_dir` (D1-D5, D14). Check: 1.1 green.

## 2. The token in the environment only

- [x] 2.1 Unit tests (plan, Task 2): every provider's launch environment has the token and
  no argv, hook command or file under `LADO_HOME/agents/` holds it; Codex names it in
  `env_vars`; `tmux.without_agent_vars` drops it; a worker spawned under
  `LADO_AGENT_ENV=inherit` gets its own; the key file is no artifact (AC-3, AC-7). Check:
  red first but the artifact guard, recorded.
- [x] 2.2 `providers.base.agent_env` adds the token, `mcp_server` leaves it out,
  `tmux._INHERITED_AGENT_VARS` names it (D6, D7). Check: 2.1 green, the four test files
  whole.

## 3. The three entries

- [x] 3.1 Unit tests (plan, Task 3) in `tests/test_runtime.py`, `tests/test_mcp_stdio.py`,
  `tests/test_login_wait.py`: a hook with another launch's or a forged token changes
  nothing, exits 0 and logs once to `hooks.log` and the journal; with its own it works;
  without works and logs once; `lado mcp` with a wrong token ends before it claims stdio;
  the login wait with a wrong token starts no CLI and writes no state; at each entry a
  token whose key is gone is refused with the way out (D14) (AC-4, AC-5, AC-6).
  Check: red first, recorded.
- [x] 3.2 The check in `hooks.main`, `mcp_stdio.main` and `login_wait.main` (D8-D10).
  Check: 3.1 green; `tests/test_error_journal.py`, `tests/test_read_only_hooks.py`,
  `tests/test_lazy_imports.py` green.

## 4. Across processes

- [x] 4.1 The fake agent's `FAKE_AGENT_LAUNCH_TOKEN` (D11) and three integration tests in
  `tests/integration/test_agents.py`: forged, own, none (AC-8). Check: the forged-token test
  red on `origin/main` in a separate worktree, then `uv run pytest -m integration -n0
  tests/integration/test_agents.py -k token` green.
- [x] 4.2 The live tests' end check: no `no agent token` and no `agent token refused` line
  in `hooks.log` (D12). Check: `uv run pytest -m live --collect-only -q`; "written, not
  run" until 5.3.

## 5. Documents and checks

- [x] 5.1 docs/design/agents.md (environment, hooks, `lado mcp`, the login wait),
  docs/design/modules.md (`agent_token.py`), AGENTS.md's Layout line (AC-9). Check: read
  against the spec; `tests/test_agents_md.py` green.
- [x] 5.2 `make lint`, `make test`, the integration tests of the plan's Task 7, `openspec
  validate agent-launch-token --strict` and the trial archive; the pull request with the
  manual checklist (design doc, section 6) from its first push.
- [x] 5.3 `make test-live-local` for the four CLIs on the pull request's head; `ci-ok`
  green (AC-9).
- [x] 5.4 The manual check on macOS by the human and on the Linux host by the supervisor:
  update in place, restart (with `lado ui` restarted), way back (AC-10). Done on
  `6f05c049`: macOS by the human (Claude Code), the Linux host by the supervisor (Kilo).
  Passed: update in place (one `no agent token` line per launch), restart (tokens set, key
  600, folders 700), a lost key (refused with the way out, no traceback, a new key after a
  restart), way back to 0.49.0. Seen, not blocking: `lado stop` of an old session writes
  one more `no agent token` line (D4 allows it); a refused token's message is delivered
  again, up to 4 times.
