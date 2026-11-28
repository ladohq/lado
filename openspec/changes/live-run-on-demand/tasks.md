Plan: `docs/superpowers/plans/2026-11-28-live-run-on-demand.md` (each task's steps and tests).

## 1. What a real CLI sees

- [ ] 1.1 `tests/real_clis.py`: `is_credential`, `clear_credentials`, `TEST_HOMES`,
  `files_holding` in place of `LOGIN_VARIABLES` (D7, D11); `tests/smoke/conftest.py` clears
  by the rule before its setup. Check: `tests/test_real_clis.py` seen red first, then green.
- [ ] 1.2 Leftover (a) in LADO's container with `OPENROUTER_API_KEY` set:
  `test_each_clis_login_is_read_from_its_own_command[kilo|opencode]` red on the code before
  1.1, green after, no `env -u`; then `make test-smoke` green for all four, each test under
  60 s by `--durations`. Check: both exit codes and summary lines in `build-report`.

## 2. Claude Code on the subscription in the live tests

- [ ] 2.1 `tests/live_models.py`: `CLAUDE_TOKEN`, `subscription`, `secrets`, `same_model`;
  `endpoint_problem` and `_claude` in subscription mode; each setup returns its credential
  (D6, D12). Check: the new tests of `tests/test_live_models.py` seen red first, then green.
- [ ] 2.2 `tests/live/conftest.py`: `live_provider` sets up, clears, sets; `no_secret_left`
  after each test; the evidence redacts both secrets (D7, D11). `tests/live/test_live.py`:
  `check_models` takes a dated id, its key check removed. Check: `uv run pytest -m live
  --collect-only -q` collects with no error; a secret in LADO's own state stops the build for
  the human.

## 3. The command

- [ ] 3.1 `scripts/live_run.py` (D1–D5, D8–D10) and `tests/test_live_run.py` (D14): the
  command and environment per provider, the token file's rules, the models from `live.yml`,
  the cost and its failure, the pass rule, the report, a CLI off its pin, and both secrets
  redacted whole and torn. Check: the tests seen red first; the redaction test red again
  with `smoke_ci.redact` patched to do nothing; then green.
- [ ] 3.2 `Makefile`: `test-live-local` with `PROVIDER`. Check: `make help` lists it.

## 4. The docs

- [ ] 4.1 `docs/testing.md`: the credential rule, Claude Code's subscription mode, the section
  on a live run here before a merge (the command, the report, the human's token setup, the
  cost's caveat, the rule of D15), the secrets check, `RUN_MCP` as the fakes do it (D13).
  `tests/fake_endpoint.py`'s docstring the same. `AGENTS.md`'s `make test-live` line names the
  local command. Check: `make lint` green; `tests/test_agents_md.py` green; no epic step or
  `docs/epics/` link in the diff.

## 5. The run

- [ ] 5.1 With the human's token file in place, `make test-live-local` for all four on the
  branch's head in LADO's container: exit 0, no skip, at most 30 minutes; neither secret in
  its output folder or log (`grep -rlF`, the values never echoed). Check: the report's table,
  time, cost and the key's remaining limit in `build-report`.
- [ ] 5.2 The budget: the three OpenRouter costs × 8 against what is left of $10, debugging
  runs included; past it, or debugging past $2, the supervisor is told with the numbers
  before anything else. Check: the sum and the decision in `build-report`.

## 6. Regression

- [ ] 6.1 `make lint`, `make test`, `openspec validate live-run-on-demand --strict`, the trial
  archive; CI's `ci-ok` green with the smoke on Linux and macOS, each smoke test under 60 s.
  Check: the counts and the run's id in `build-report`.
