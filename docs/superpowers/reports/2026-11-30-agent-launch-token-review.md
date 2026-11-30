# LAD-327 agent-launch-token: review report

Pull request #374 `feature/lad-327-agent-launch-token` → `main`. Scale: full, review
breadth-first, then precision. Head reviewed: `6f05c049`. Every launch of an agent carries
its own HMAC token in `LADO_AGENT_TOKEN`; `lado hook`, `lado mcp` and the login wait check
it. A wrong token is refused with a journal entry and the way out; a launch without a token
works as before, with one journal entry per agent.

## Rounds

1. Local, breadth-first, `7359fa86..8cad4f65` (lenses: spec, tests, silent failures,
   descriptions, types, general and AGENTS.md architecture): F1-F3 minor.
2. External 1, Claude Code GitHub Action: E1-E3 minor, E4 refuted. The human sent the pull
   request back from `merge_ok` to fix E1 (`0540f564`).
3. Local, precision, `8cad4f65..0540f564`: no new findings.
4. External 2: X1 important, X2 minor. The round cap (2 of 2) was reached; the human chose
   to fix X1 and X2 and close with a local precision round only.
5. Local, precision, `0540f564..6f05c049`: no new findings; `_read_key` is the only place
   that reads keys.

External rounds used: 2 of 2.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| F1 | The test "a key id that is a path" is refused by the part count before the key id check; the `builtins.open` spy does not see `Path.read_text` | minor | declined: the key id check is covered by the case `short key id` |
| F2 | The pull request description named CI on `eae7c501` | minor | resolved: the description was updated to `ci-ok` on `6f05c049` |
| F3 | The plan names the old name `confirm` | minor | declined: the plan is history; the deviation is recorded in design.md |
| E1 | An unreadable key file (a folder, mode 000) gave a traceback instead of a refusal | minor | fixed in `0540f564` (the human's decision at `merge_ok`), tests in `test_agent_token`, `test_mcp_stdio`, `test_login_wait` |
| E2 | A login window with empty `LADO_SESSION`/`LADO_AGENT` creates `LADO_HOME/agents/token-missing` | minor | declined: only on a manual launch; the clean-up counts folders only |
| E3 | The first `agent_env()` call creates the key | minor | declined: every caller is a launch path (D1) |
| E4 | Two concurrent first `mint` calls choose the key unstably | — | refuted: described in `_make_key`'s docstring, covered by `test_two_keys_made_at_once_both_verify` |
| X1 | A key file that is not UTF-8 raised `UnicodeDecodeError` in `refusal` and `mint`; a restart did not help | important | fixed in `6f05c049`: `_read_key` catches `(OSError, UnicodeDecodeError)`; test case "not UTF-8", red on `0540f564` |
| X2 | An empty key file was accepted as the key `""` | minor | fixed in `6f05c049`: refused as `unknown key`, `mint` skips it; test case "empty" |

## Checks

- On `6f05c049`: `make lint` green; unit tests of `test_agent_token`, `test_mcp_stdio`,
  `test_login_wait`, `test_runtime` 396 passed; `openspec validate agent-launch-token
  --strict` valid; trial archive 95 passed; `ci-ok` SUCCESS (run 46366199092).
- On `8cad4f65`: `make test` 6396 passed, integration `test_agents` 37 passed.
- Live run of the four CLIs on `50431552`: all green; later commits change only the refusal
  paths of a bad key, tests and docs.
- Manual check (AC-10, task 5.4) on `6f05c049`: the human's macOS (Claude Code) and the
  Linux host (Kilo): update in place, restart, a lost key, way back to 0.49.0, all passed.
  Seen, not blocking: `lado stop` of an old session writes one more `no agent token` line
  (D4 allows it); a refused token's message is delivered again, up to 4 times.

## Residual risk

- The live check "no line without a token" was never shown red.
- The live run was not repeated after `50431552`.
- An `agent-api` folder owned by another user (a restore with sudo) cannot get a new key,
  and the launch stops with an error; outside the task.
- `os.link` on unusual file systems was not checked.
- Sensitive modules changed: `providers/base.py`, `hooks.py`, `tests/live/conftest.py`,
  `mcp_stdio.py`, `login_wait.py`.
