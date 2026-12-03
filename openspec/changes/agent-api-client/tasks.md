## 1. Shared pieces and the baseline

- [ ] 1.1 The hook's time on `main` before any change: median and p95 of 20 runs of
  `lado.cli hook` on Linux (plan Task 1); the Mac's numbers come from the human's checklist.
  Check: the numbers in the build report.
- [ ] 1.2 `lado/error_lines.py`: the bounded append and the error's scrubbed form moved from
  `telemetry.py`, re-exported there (D11). Check: `uv run pytest -n auto
  tests/test_telemetry*.py tests/test_lazy_imports.py`; a lazy-import test that the module
  loads no `lado.state`, red first.

## 2. The light entry and the argv

- [ ] 2.1 `lado/hook_entry.py` with `main` moved from `hooks.py`; `lado.cli hook` calls it
  (D6). Check: the lazy-import test of the entry red first, then green; `tests/
  test_hook_halves.py` green.
- [ ] 2.2 `hook_argv` writes `lado.hook_entry`, `--class` and `--limit` for every hook (D7);
  Claude Code's `SessionEnd` timeout 4 s (D14). Check: the argv and timeout tests in
  `tests/test_providers.py` and `tests/test_read_only_hooks.py`, red first.

## 3. The transport

- [ ] 3.1 The switch and the address: `agent_client.mode()`, `base.agent_env`'s variables
  and its refusal (D2, D3). Check: unit tests of both modes and the refusal, red first.
- [ ] 3.2 The HTTP client over the socket, the headers and the event id (D1, D4). Check:
  `tests/test_agent_client.py` against a fake server: the headers and their values.
- [ ] 3.3 The budgets per class, the refusals, G1 and the log lines (D5, D8, D9, D10).
  Check: the retry, single-attempt, refusal and G1 tests, red first.
- [ ] 3.4 The front of `lado mcp` in `server` mode (D15). Check: unit tests of the refusal,
  the tool set, `mcp_ready` and the unreachable start.
- [ ] 3.5 `report_error` in both modes (D12). Check: unit tests of the body it sends and of
  the in-process journal line.

## 4. The server

- [ ] 4.1 `POST /errors` (D12). Check: `tests/test_agent_socket.py`, red first.
- [ ] 4.2 503 while stopping (D13). Check: a unit test of `Entry.stopping()`; the shutdown's
  callback in `run.serve` and `app.Server`.

## 5. End to end

- [ ] 5.1 Integration tests with the fake agent in `server` mode: a turn end's queue through
  the socket, `lado mcp`'s tools and `mcp_ready`, a client's error in the server's journal,
  the server stopped mid-session. Check: `uv run pytest -m integration -n auto <files>`,
  each new test red first where it can be.
- [ ] 5.2 Integration: a hook of the old argv through `lado.cli` works in `inprocess` mode.
  Check: the test.
- [ ] 5.3 The smoke test of Claude Code's `SessionEnd` with its new bound and window
  (D14). Check: written, run in CI's smoke; never claimed as passed locally.
- [ ] 5.4 `make test-js`: the plugins pass the new argv as given. Check: green.

## 6. Measurement

- [ ] 6.1 The hook's time after the change, both modes, Linux; the Mac's in the checklist
  (D16). Check: the default mode not more than 10 % slower than 1.1 (else stop and ask the
  human); `server` mode over 150 ms is a finding for the lead.

## 7. Documents

- [ ] 7.1 `docs/design/agent-api.md` (the client as built, decision 9 built),
  `docs/design/agents.md` (the hook's entry and argv, `SessionEnd`'s row and finding 1),
  `docs/design/modules.md`, `docs/testing.md` (the switch for tests), AGENTS.md's Layout
  (`hook_entry.py`, `error_lines.py`). Check: read them; `tests/test_agents_md.py` and the
  hook events table's test green.
- [ ] 7.2 CHANGELOG.md under `## 0.51.0 (unreleased)`: hooks start faster (with the
  measured numbers). Check: read it.

## 8. Checks

- [ ] 8.1 `make lint`, `make test`, the changed integration files with `-m integration -n
  auto`, `openspec validate agent-api-client --strict`, the trial archive. Check: exit
  statuses read from logs.
- [ ] 8.2 The pull request with the manual checklist for both machines and both modes
  (plan, "The pull request's manual check"), the measurements, the live runs' costs;
  `ci-ok` green. Check: `gh pr checks`.
