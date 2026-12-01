Task: LAD-317

## Why

Symptom: the smoke test `tests/smoke/test_smoke.py::test_each_clis_login_is_read_from_its_own_command[kilo]`
failed in the cell `smoke macos-latest kilo` of PR #363 (run 45802135090, job 139847880315,
attempt 1, 2026-11-26) with `assert 'unknown' == 'yes'` (`tests/smoke/test_smoke.py:815`); the
rerun of the cell passed. The test's own print names the cause: `kilo: with logins
LoginStatus(state='unknown', ..., problem='`kilo auth list` timed out after 10 s')`. In the
first attempts of the CI runs from 2026-10-27 to 2026-11-30 (about 900) it is the only failure
of a CLI's login status in the smoke.

Cause: LADO's behaviour is as specified, and the test's limit is too tight for its machine.
LADO gives a CLI's login status command `base.LOGIN_TIMEOUT` (10 s), then kills it and reports
the state `unknown` with "timed out" (provider-logins). The test asserts `yes`. Measured by the
analyst in LADO's container (Linux, Kilo 7.8.8, OpenCode 1.18.35, a fresh home each time):
`kilo auth list` takes 1.2 s, with or without a login; `opencode auth list` 0.5 s. On every
call Kilo connects to models.dev (its models database) and to posthog (telemetry), with a cache
or without; through a proxy that accepts and never answers it waits about 1.5 s for them and
goes on (2.7 s in all), so a stalled network alone does not explain 10 s. In the failed test
the call before it (no login) ended within about 4 s (the test ran 14.2 s, 10 s of it the
timeout); beside it, on the same macOS runner, two other pytest-xdist workers (LAD-280) were
running real Kilo sessions. Which part of the call stalled is not recorded: Kilo's own log at
its default level holds one line per run. It is the class of LAD-295 (`kilo models` over its
15 s on the same cell), which the smoke answered by giving the list command 60 s.

For users the limit stays as it is: `unknown` never holds an agent or refuses a start (the
start warns "cannot tell whether Kilo is logged in"), and a longer limit would make a hanging
CLI hold the start and Settings that much longer, on evidence from one CI flake.

Options weighed:

- A (taken): the smoke gives a CLI's login status command 60 s (`base.LOGIN_TIMEOUT` patched
  in the fixture every smoke test goes through), and the test keeps its strict assertion. A
  slow command passes; one that never answers still fails the test, with `timed out after
  60 s`, 50 s later. Long-term cost: one line in the fixture beside LAD-295's; the smoke no
  longer proves the users' 10 s on a CI runner, which no test claimed to (the unit test
  `test_run_status_kills_a_command_that_runs_too_long` proves the timeout itself).
- B: raise `LOGIN_TIMEOUT` for everyone (e.g. 20 s). It changes what users wait for when a CLI
  hangs, on one CI flake against 0.5-1.2 s measured.
- C: the test accepts `unknown` with "timed out" for kilo. The test would stay green if
  `kilo auth list` hung on every call: the check of LADO's parser on the real output would
  silently go away, against "No silent drops".

Related: the BACKLOG.md entry "A local smoke of kilo or opencode is red when the shell has
`OPENROUTER_API_KEY`" (the same test, `'yes' == 'no'`) had another cause, a key variable the
smoke did not clear; LAD-323 fixed it and removed the entry. Nothing is shared.

## What Changes

- `tests/smoke/conftest.py`: the fixture `smoke_provider` sets `base.LOGIN_TIMEOUT` to 60 s for
  the test (`monkeypatch`), for every provider, with a comment naming why, beside the list
  command's 60 s.
- `docs/testing.md`: the smoke paragraph says that the smoke gives a login status command 60 s,
  not the users' 10 s, and why.
- A requirement in continuous-integration says the same.
- Neither a minor nor a patch of its own: tests and docs only, users see nothing, so no
  CHANGELOG.md line, and no API, schema, MCP, CLI or UI change.

## Scope

- `tests/smoke/conftest.py`, `docs/testing.md`. Nothing in `src/` or `web/`.

## Out of scope

- `src/lado/providers/base.py` (`LOGIN_TIMEOUT` stays 10 s): option B, see above; the product
  behaves as its spec says when a status command is slow.
- Accepting `unknown` in the test (option C): it would hide a status command that never
  answers.
- Stopping Kilo's calls to models.dev and posthog in the smoke: Kilo 7.8.8 names no switch for
  them that LADO could rely on, and the users' Kilo makes them too, so the smoke runs it as they
  do (as LAD-295 decided for `kilo models`).
- Keeping the CLI's own log in a failed smoke test's evidence: Kilo's log at its default level
  holds one line per run and would not name the stalled part.
- Fewer smoke workers on macOS: it would slow every cell (LAD-280) for one rare flake.
- A rerun inside pytest: the settings forbid automatic retries in pytest.
- `src/lado/hooks.py`, `mcp_server.py`, `mcp_stdio.py` and the hook events of `providers/`
  (the neighbouring session's epic M1): untouched.

## Acceptance criteria

- AC-1: Every smoke test runs with `base.LOGIN_TIMEOUT == 60`; the assertions of
  `test_each_clis_login_is_read_from_its_own_command` are unchanged.
- AC-2: The limit is shown to reach the check: with the fixture's value set by hand to a value
  below kilo's time (0.5 s) the test fails with `timed out after 0.5 s`, and with 60 it passes
  (`uv run pytest -m smoke -n0 -k "login_is_read_from_its_own_command and kilo"`). The build
  report quotes both; the probe is not committed.
- AC-3: `make test-smoke PROVIDER=kilo` and `make test-smoke PROVIDER=opencode` pass locally,
  each exit status read (not piped).
- AC-4: `make lint`, `make test` and `openspec validate smoke-login-status-time --strict` pass;
  the pull request's CI is green, the cells `smoke macos-latest kilo` and `smoke macos-latest
  opencode` on their first attempt, and the result is in the pull request.

## Impact

- `tests/smoke/conftest.py`, `docs/testing.md`, the continuous-integration spec.
- Users: nothing changes.

## Decisions for the record

- Scale hotfix: a defect of a test with a clear symptom; review by precision.
- 60 s: six times the users' limit, 50 times the call's time measured here and 15 times the
  slowest call of the failed test that ended; the same value as the list command's, so the
  smoke has one rule for a CLI's read-only commands; a hanging CLI costs a minute, not the
  cell.
- In the fixture `smoke_provider`, not in the one test: every smoke test that reads a login or
  starts a session that checks one goes through it, so no other test can flake the same way.
- `monkeypatch.setattr` on `base.LOGIN_TIMEOUT`, not an environment variable: the smoke calls
  `login_status` and `runtime.start_session` in pytest's own process, so the patch reaches
  them, and no product knob is added for a test ("Only what is used").
- No new unit test: `test_run_status_kills_a_command_that_runs_too_long` already proves that
  a slow status command gives `unknown` honestly explained ("timed out after N s"); the flake
  is the real CLI's time, which only the smoke has.
- Neutral core: the value applies to every provider's smoke (`claude auth status`, `codex login
  status`, `kilo auth list`, `opencode auth list` go through the same limit); OpenCode runs the
  same code as Kilo, at 0.5 s, and has not failed so.
