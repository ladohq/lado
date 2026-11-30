## 1. The client module

- [x] 1.1 A unit test in `tests/test_lazy_imports.py`: `import lado.agent_client` loads
  none of `lado.state`, `lado.runtime`, `lado.tmux` (AC-1). Check: red first (no module),
  recorded in the build report.
- [x] 1.2 `src/lado/agent_client.py`: `TOKEN_VARIABLE`, `HookCall`, `Answer`, the reserves,
  `deadline`, `budget`, `take_snapshot`, `hook_event`, `hook_done` (D1, D2, D5);
  `agent_token.VARIABLE` names `TOKEN_VARIABLE`; `hooks` imports the reserves and `budget`
  from it. Check: 1.1 green; `tests/test_read_only_hooks.py`, `tests/test_agent_token.py`
  green.

## 2. The server half

- [x] 2.1 Unit tests in `tests/test_hook_halves.py` (plan, Task 2): `agent_api.hook_event`
  refuses a wrong token before any read of state (a spy on `state.get_agent`), ignores an
  earlier launch and a missing `lado.db`; returns the answer of a turn end with a queue;
  `hook_done` marks it printed only when called, and with a failure logs, journals
  `hook:turn_end` and leaves the messages to be typed in (AC-6). Check: red first,
  recorded.
- [x] 2.2 `src/lado/agent_api.py`: `hook_event`, `hook_done`, `_mark_printed` moved from
  `hooks.py` (D1, D12). `hooks.main` becomes the client (D3).
  Check: 2.1 green; `tests/test_error_journal.py`, `tests/test_runtime.py`,
  `tests/test_liveness.py`, `tests/test_recommendation.py` green unchanged.

## 3. The snapshot in the client

- [x] 3.1 Unit tests in `tests/test_hook_halves.py` (plan, Task 3): `take_snapshot` takes
  the fingerprint of its arguments within `--limit`'s deadline, gives the failed reasons
  with today's texts; `handle` with a snapshot calls no `fingerprint.take`, with a failed
  one tells `repo_check_failed` with its reason; without one takes it as before (AC-3,
  AC-4). Check: red first, recorded.
- [x] 3.2 `hooks._fingerprint(..., snapshot)`, `handle(..., snapshot=None)` passed down to
  `_turn_start` and `_turn_end` (D4, D6). Check: 3.1 green; `tests/test_read_only_hooks.py`
  green unchanged.

## 4. The arguments

- [x] 4.1 Unit tests in `tests/test_hook_halves.py` (plan, Task 4): `base.hook_argv` of a
  read-only agent on Claude Code, Codex, Kilo and OpenCode for every native event: the
  turn's start and end carry `--read-only <cwd> <repo>` and `--limit` when the provider
  limits that hook, the rest and every normal agent's the previous argv; `lado hook`
  parses both arguments and passes them to `hooks.main` (AC-2). Check: red first,
  recorded.
- [x] 4.2 `cli.py` (the two arguments), `providers/base.hook_argv` (D7, D8). Check: 4.1
  green; `tests/test_providers.py`, `tests/test_codex.py` green unchanged; `make test-js`
  green.

## 5. Across processes

- [x] 5.1 `tests/integration/fake_provider.py` writes its hooks by `base.hook_argv`, and the
  previous argv when the test asks for it; a new integration test in
  `tests/integration/test_read_only.py`: a read-only worker on the previous argv still
  reports its turn's commit to the supervisor (AC-4), and the existing test runs on the new
  argv (AC-5). Check: the new test red with the server's own fingerprint disabled (shown
  once, recorded), then `uv run pytest -m integration -n0
  tests/integration/test_read_only.py` green; the plan's protecting integration files green.
- [x] 5.2 The hook's time, main against the branch (D13, AC-7). Check: the medians in the
  build report.

## 6. Documents and checks

- [x] 6.1 docs/design/agents.md (the hooks: the two halves, who takes the fingerprint, where
  the token is checked, the arguments, the way back), docs/design/modules.md
  (`agent_api.py`, `agent_client.py`, `hooks.py`), AGENTS.md's Layout lines (AC-8). Check:
  read against the spec; `tests/test_agents_md.py` green.
- [x] 6.2 `make lint`, `make test`, the integration tests, `make test-js`, `openspec
  validate hook-client-server-halves --strict`; the pull request with the manual checklist
  (design doc, section 6) from its first push.
- [x] 6.3 `make test-live-local` for the four CLIs on the pull request's head; `ci-ok` green
  (AC-8).
- [x] 6.4 The manual check on macOS by the human and on the Linux host by the supervisor
  with Kilo: update in place, restart, way back with the session stopped first (AC-9).
  Not by the developer: the human and the supervisor run it from the pull request's
  checklist before the merge.
