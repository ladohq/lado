# The hook in two halves: implementation plan

**Goal:** `lado hook` runs as a client half (`hooks.main`, `agent_client.py`) and a server
half (`agent_api.py`) in one process; a read-only agent's fingerprint is taken by the client
from two new hook arguments; the previous argv keeps working; nothing a user sees changes.

**Architecture:** `agent_client` (no LADO state) holds the call's data, the fingerprint for
the client and two calls, `hook_event` and `hook_done`, that import `agent_api` lazily and
call it. `agent_api` holds today's checks and error handling of `hooks.main`. `hooks.handle`
takes the client's snapshot. `providers.base.hook_argv` writes `--read-only CWD REPO
[--limit N]` on a read-only agent's turn hooks.

**Tech stack:** Python 3.10+ standard library, pytest, the fake agent of
`tests/integration/`, Node's test runner for the plugins.

**Spec:** `openspec/changes/hook-client-server-halves/` (proposal, the delta of
`agent-hook-halves`, `design.md` D1–D14) and
`docs/superpowers/specs/2026-11-30-hook-client-server-halves-design.md`.

## Global constraints

- `agent_client` imports only the standard library and `lado.fingerprint`; `agent_api` is
  imported only inside `agent_client`'s two calls.
- The texts of `hooks.log`, the error journal (`hook:<neutral or native>`), the hook's
  output, statuses and events are unchanged; so is every test of the suite.
- The snapshot is `None`, `{"fingerprint": fp}` or `{"failed": reason}`; the reasons are
  `no time left in the hook` and the `FingerprintError`'s text.
- Arguments: `--read-only CWD REPO` (`nargs=2`), `--limit SECONDS` (`type=float`, written
  `f"{limit:g}"`), written only for `agent.read_only` and `provider.events.get(event) in
  (PROMPT_SUBMIT, TURN_END)`, `--limit` only when `hook_limit(event)` is not None.
- `agent_token.VARIABLE is agent_client.TOKEN_VARIABLE`; `hooks.STARTUP_RESERVE`,
  `hooks.QUEUE_RESERVE`, `hooks.budget` are `agent_client`'s.
- No token in any log, argv, artifact or test output. No schema change, no CHANGELOG line,
  a patch. No epic numbering, step names or `docs/epics/` links in code, docs or specs.
- Code diff without docs and tests: about 200 lines, moves counted; over 350, stop and say
  what makes it grow.

## Task 1: the client module (tasks 1.1–1.2)

Files: `tests/test_lazy_imports.py`, `src/lado/agent_client.py` (new),
`src/lado/agent_token.py`, `src/lado/hooks.py`.

1. Add `test_the_hook_client_loads_no_lado_state`: `_modules_after("import
   lado.agent_client")` holds none of `lado.state`, `lado.runtime`, `lado.tmux`. Run
   `uv run pytest -n0 tests/test_lazy_imports.py -k client`: red (no module). Record.
2. Write `agent_client.py` (D1, D2, D5): `TOKEN_VARIABLE`, `HookCall`, `Answer`,
   `STARTUP_RESERVE = 0.5`, `QUEUE_RESERVE = 1.0` (moved), `deadline(limit, began)`,
   `budget(by)` (moved), `take_snapshot`, `hook_event`, `hook_done`.
3. `agent_token.VARIABLE = agent_client.TOKEN_VARIABLE`; `hooks` imports the reserves and
   `budget`, and `hooks.deadline` calls `agent_client.deadline`.
4. Run the test of 1, `tests/test_read_only_hooks.py`, `tests/test_agent_token.py`: green.
   Commit.

## Task 2: the server half (tasks 2.1–2.2)

Files: `tests/test_hook_halves.py` (new), `src/lado/agent_api.py` (new),
`src/lado/hooks.py`.

1. Tests, each with `repo`, `fake_tmux`, `lado_home` as in `tests/test_error_journal.py`:
   - `hook_event` with a token of another launch returns `None` and `state.get_agent` is
     never called (monkeypatched spy), `hooks.log` has the refusal line without the token;
   - an earlier instance, a missing `lado.db`: `None`, nothing written;
   - a Claude Code `Stop` of a supervisor with a queued message returns an `Answer` whose
     `output` holds it and `where == "turn_end"`, and the message is not yet marked printed;
     `hook_done(..., None)` marks it;
   - `hook_done(..., failure=OSError())` logs it, journals `hook:turn_end` and the message
     waits to be typed in (`state.output_not_taken`).
   Run: red. Record.
2. Move `_mark_printed` to `agent_api`; write `hook_event` and `hook_done` from
   `hooks.main`'s body (D12), calling `hooks.handle` as a module attribute and with
   positional arguments only (the tests replace it by functions of `*args`). `_wait_for_mcp` stays in `hooks.py` (D1).
3. `hooks.main(event, session, agent, instance, read_only=None, limit=None)` as D3.
4. Run Task 2's tests and `tests/test_error_journal.py`, `tests/test_runtime.py`,
   `tests/test_liveness.py`, `tests/test_recommendation.py` (`-n auto`): green. Commit.

## Task 3: the snapshot in the client (tasks 3.1–3.2)

Files: `tests/test_hook_halves.py`, `src/lado/hooks.py`.

1. Tests (a read-only agent as in `tests/test_read_only_hooks.py`):
   - `take_snapshot(cwd, repo, None, now)` equals `fingerprint.take(cwd, repo, BUDGET)` of
     a clean repository; with a limit that leaves less than `MIN_BUDGET`: `{"failed": "no
     time left in the hook"}`; with `fingerprint.take` raising `FingerprintError("git took
     longer than 2 s")`: that text;
   - `handle` of a `PROMPT_SUBMIT` with a snapshot: `fingerprint.take` never called
     (monkeypatched to raise), the baseline `open` with the snapshot's fingerprint;
   - with `{"failed": reason}`: `repo_check_failed` with that reason, baseline `closed`;
   - without a snapshot: as today (the existing tests).
   Run: red. Record.
2. `_fingerprint(session, me, by, snapshot=None)`; `_turn_start`, `_turn_end` and `handle`
   pass it (D4, D6).
3. Run Task 3's tests and `tests/test_read_only_hooks.py`: green. Commit.

## Task 4: the arguments (tasks 4.1–4.2)

Files: `tests/test_hook_halves.py`, `src/lado/cli.py`, `src/lado/providers/base.py`.

1. Tests:
   - for each of `claude`, `codex`, `kilo`, `opencode` and each native event of its
     `events`: a read-only agent's `hook_argv` ends with `--read-only <cwd> <repo>` (and
     `--limit <hook_limit:g>` when not None) exactly when the neutral event is
     `PROMPT_SUBMIT` or `TURN_END`; else, and for a normal agent, it equals the previous
     `lado_command("hook", event, "--session", …, "--instance", …)`;
   - a cwd with a space survives `hook_command` and `shlex.split`;
   - `cli.main(["hook", "Stop", "--session", "s", "--agent", "a", "--instance", "i",
     "--read-only", "/w", "/r", "--limit", "600"])` calls `hooks.main` with
     `read_only=("/w", "/r")`, `limit=600.0` (monkeypatched); without them `None`, `None`.
   Run: red. Record.
2. `cli.py`: the two arguments, passed on. `base.hook_argv` as D7.
3. Run Task 4's tests, `tests/test_providers.py`, `tests/test_codex.py`, `make test-js`:
   green. Commit.

## Task 5: across processes (tasks 5.1–5.2)

Files: `tests/integration/fake_provider.py`, `tests/integration/test_read_only.py`.

1. The fake provider writes `"hooks": {e: base.hook_argv(agent, e) for e in EVENTS}`, or
   the previous shape when the test sets `FakeProvider.previous_argv` (a class attribute
   the test sets through its fixture, as the provider's other switches). Its `events`
   map onto `PROMPT_SUBMIT` and `TURN_END` as a CLI's do, so a read-only fake agent gets
   `--read-only`.
2. New test `test_a_read_only_worker_on_the_previous_argv_still_reports_its_commit`: the
   read-only worker on the previous argv commits in its turn; the supervisor gets `lado`'s
   line. Seen red once with `handle`'s own fingerprint disabled (a local edit, not
   committed), recorded; then green.
3. Run `uv run pytest -m integration -n auto` on `test_read_only`, `test_agents`,
   `test_mid_turn_messages`, `test_human_messages`, `test_session_loop`,
   `test_agent_liveness`: green. Commit.
4. Time (D13): `python -m timeit`-style loop of 20 `lado hook` runs with a payload, on
   main and on the branch, a normal agent's `Stop` and a read-only agent's
   `UserPromptSubmit`; medians in the build report.

## Task 6: documents and checks (tasks 6.1–6.4)

1. docs/design/agents.md: in the hooks part, the two halves, where the token is checked
   (the server half, before any state), who takes the fingerprint (the client with
   `--read-only`, else the server), the arguments and which hooks carry them, the way back
   (stop first); in the read-only part, `hooks.deadline` → the client's deadline from
   `--limit`. docs/design/modules.md: `agent_api.py`, `agent_client.py`, `hooks.py`'s
   line. AGENTS.md's Layout: one line for the two modules. `tests/test_agents_md.py` green.
2. `make lint`, `make test`, `make test-integration`, `make test-js`, `openspec validate
   hook-client-server-halves --strict`. Push; the pull request carries the design doc's
   section 6 as its manual checklist.
3. `make test-live-local` for the four CLIs on the head; `ci-ok` green.
4. The manual check on two machines; their results go to the integrator with the merge.

## Regression run

Before the review: `make lint`, `make test`, `make test-integration`, `make test-js`,
`make test-ui` not needed (no UI change), `openspec validate --specs --strict`.
