## 1. Timings and the red tests

- [x] 1.1 Timings on `main`, Linux in LADO's container, `LC_ALL=C`, successful calls only:
  `spawn_worker` with the fake agent in the default and in `server` mode (median of 10);
  the turn-end hook and `list_agents` in the default mode (median of 20); one real start
  per CLI against the 120 s deadline. Check: the numbers in the build report; a start that
  may pass 120 s stops the build (ask the human).
  Done (medians of 30 and 60, three runs): `spawn_worker` 43.3 ms default, 43.8 ms
  `server`; the hook 99.6 ms; `list_agents` 5.6 ms. A real start: Kilo's call 1.7 s (the
  manual check), Codex's and OpenCode's under 100 s with the supervisor's turn (7.1);
  Claude Code's not measured on its own (7.1). None near 120 s.
- [x] 1.2 The negative tests, red on `main`'s code (plan, task 1): no login shell, secret
  layer read or `git worktree add` in the supervisor's process tree; the worker's
  environment is the record's (`MARK`, the record's `LADO_ENV_DIR`), not the server's
  (`SERVER_ONLY`) nor the front's (`LADO_REPOS`); a spawn held 55 s reaches its result; the
  server killed during the poll: "restarted during spawn_worker", one worker, no second
  `git worktree add`. Check: the command and red output in the build report and the pull
  request, or `xfail(strict=True)` committed first.

## 2. The call route

- [x] 2.1 `spawn_worker` in `SERVER_TOOLS`, `ENVIRONMENT_TOOLS`, `WHERE_SEEN` (`list_agents`)
  and `LONG_TOOLS` (120 s) (D1); the front's "tool the server does not run yet" test moves
  to `flow_start`. Check: `tests/test_agent_client.py`, `tests/test_agent_socket.py`,
  `tests/test_mcp_stdio.py`; `TOOL_TIMEOUT` still 150.

## 3. The start's environment in the server

- [x] 3.1 `agent_env.setting`; `providers.base.agent_api_env`, `agent_env`, `temp_path` and
  Codex's environment from the bound record while acting; `LADO_TEMP_PARENT` recorded when
  set (D3). Check: `tests/test_agent_env.py`, the providers' tests, `tests/test_codex.py`,
  `tests/test_runtime.py` (the record).
- [x] 3.2 `runtime.spawning`: one resolve per call, git bound to it, a run's worktree restore
  included, the refusal of a session without the record naming `spawn_worker` (D2);
  `mcp_server`'s tool opens it. Check: `tests/test_runtime.py` (one login shell per call,
  the bound git, the refusal before any git), `tests/test_agent_api*.py` (an `inherit`
  session's sent environment journaled nowhere).
- [x] 3.3 The spawn path grepped for `os.environ` / `os.getenv`; each hit read through the
  binding or named in the build report with its reason.

## 4. One start per name

- [x] 4.1 `_starting` and its lock; the name chosen and added under it; the refusal (D4).
  Check: `tests/test_runtime.py` (the same name while held, two without a name, the pair
  released after an exception).

## 5. The leftover of a cut start

- [x] 5.1 `_clear_leftover` before `git worktree add` (D5). Check: `tests/test_runtime.py`
  with a real repository (empty leftover cleared, worktree folder gone, a commit or an
  uncommitted or ignored file refused, no name leaves it).

## 6. End to end

- [x] 6.1 `tests/integration/test_mcp_tool_calls.py`, `server` mode: task 1.2's tests green,
  the deadline (shortened in the test) with "still running" and the worker started, the
  same name refused while held, a run's worktree restored on the session's environment,
  the isolation case of D6 (A held in `post-checkout` with its mark; B within 2× its
  baseline and under 1 s).
- [x] 6.2 `tests/integration/test_agents.py` and the canaries
  `test_project_secrets_canary.py`, `test_model_settings_canary.py` in both modes. Check:
  `uv run pytest -m integration -n auto <files>` with and without `--agent-api server`;
  CI's `make test-integration` and `make test-integration AGENT_API=server`.
- [x] 6.3 The regression run: `make lint`, `make test`, `openspec validate --specs
  --strict`; `ci-ok` green.

## 7. Live and timings

- [x] 7.1 `tests/live/`: a `server`-mode case per CLI where the supervisor spawns a worker
  that works and answers. Run with `make test-live-local` in LADO's container on the four
  CLIs, OpenRouter's account balance checked first, the cost reported (over $1: ask).
  Done: run with `scripts/live_run.py` on the new case only; Codex, Kilo and OpenCode
  passed, each start under 100 s with the supervisor's turn; Claude Code skips it: with the
  live token (`CLAUDE_CODE_OAUTH_TOKEN`) a Claude Code supervisor's own `spawn_worker` is
  refused "not logged in", in the default mode too (seen on this branch and in the default
  mode, not a change of this one).
- [x] 7.2 Timings after, as in 1.1, on the branch: the default mode's hook and
  `list_agents` within 10 % of main's (else stop and ask the human); `spawn_worker` in
  `server` mode within 20 % of the default mode's (else a finding for the lead).
  Done: the hook 99.6 → 106.2 ms (+6.6 %), `list_agents` 5.6 → 5.6 ms; `spawn_worker`
  with the fake agent 47.5 ms in the default mode, 82.5 ms in `server` mode (+74 %): a
  finding for the lead.

## 8. Docs

- [x] 8.1 `docs/design/agent-api.md` (decision 8's row, "Not built yet", the long tools),
  `docs/design/agents.md`, `docs/design/modules.md`. Check: read against the code.

## 9. Manual checklist

- [x] 9.1 In the pull request from the start, by the brief's standing rules; run word for
  word on Linux in LADO's container with a real agent before the review, then on
  `lado-check` (Kilo and OpenCode), fixed, then by the human on macOS (Claude Code): a
  real supervisor spawns a worker with the session's mark and secrets; a spawn held over
  50 s reaches its result; the server killed mid-spawn three times in a row ("check
  list_agents", one worker, the retry clears the empty leftover); the default mode as
  before; `cat errors.jsonl` whole; on macOS the keychain read by a worker of a server a
  hook started, and the login window only if the human agrees to log out.
  Run in LADO's container with Kilo (all as expected, after four fixes of the checklist
  itself), on `lado-check` with Kilo and OpenCode (7 of 7, three more fixes of the
  checklist: step 3 kills the server once git's hold began) and by the human on macOS
  with Claude Code 2.1.341 at `7cdd6bda` (7 of 7, no deviation; the keychain read by a
  worker of a server an agent's process started). Not checked: the optional login window
  and its write to the keychain (step 6b), by the human's choice.
