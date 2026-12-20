# No retyping after an outage, and no message for a refused launch: implementation plan

**Goal:** a message is never typed twice into a `server`-mode agent because `lado server`
was down or just started; a launch whose hooks LADO refuses (its key gone or unreadable,
its version not served) gets its messages failed at once with the senders told, one feed
notice with the way out, one journal line, and nothing typed again, in both modes. Agents'
error reports stay out of the usage statistics.

**Architecture:**
- `runtime`: `_plan` takes `hold_until`; `_sweep_sent` computes it (D1, D2, D11);
  `hand_over`, `post`/`_deliver` and `_Reasons` honour the mark (D6).
- `state`: `HOOKS_REFUSED`, the mark's query, `mark_refused`'s transaction, the checks in
  `take_pending` and `sweep` (D3, D6).
- `agent_token` and `providers/base`: the launch's `token-key` file, whether a refusal marks
  (D4, D8).
- `agent_api`: `mark_refused`, called in one process and by the entry (D5).
- `server/agent_socket`: the version 409, the token's refusal, a queued entry's refusal call
  the mark (D4, D5); `server/run`: `started` in `server.json` (D2).
- `telemetry.record_client`: the journal only (D9).

**Tech stack:** Python 3.10+ standard library, pytest, the integration tests' fake agent and
a real `lado server`.

**Spec:** `openspec/changes/agent-api-retype-hold-refused-launch/` (proposal, the
`agent-api` delta, `design.md` D1–D11) and
`docs/superpowers/specs/2026-12-04-agent-api-retype-hold-refused-launch-design.md`.

## Global constraints

- No new dependency (ask the lead). No schema change: if one turns out to be needed (D3's
  check of `spawned`), ask the lead; a second, ask the human "a step or a new task?".
- The default mode's delivery does not change but for the refused mark; its hook path gains
  no file read on success.
- Hook time, median of 20 runs on the same machine, against `main`: default mode more than
  10 % slower → stop and ask the human; `server` mode more than 20 % → a finding for the lead.
- Live runs over $1 in total: stop and ask the human.
- No epic numbering, step names or `docs/epics/` links in code, docs, specs or the UI.
- No token's text in any log line, journal line or test output.
- Each negative test is run red before its fix, and the build report says so.
- Tests and manual checks write only under their own temporary folders.

## Review focus

1. **The hold never blocks a requeue or the hook-output waits** (D1): only retype and fail.
2. **A forged id never marks** (D4): the key id compared with the launch's record, the
   launch the current one.
3. **Once per launch** (D3, D8): the mark's transaction checks for itself; a second
   refusal adds no event, no journal line, no notice.
4. **Nothing typed into a marked launch** on every path: `hand_over`, the sweep's retype,
   `_deliver`, a hook's output.
5. **The default mode** pays nothing on its success path (Task 1's timing).

---

## Task 1: the baseline and the red tests

**Files:** a throwaway timing script in `$TMPDIR`; `tests/integration/test_server_outage.py`;
`tests/integration/test_refused_launch.py` (new).

- [ ] **Step 1:** time 20 runs of the hook command on `main`'s commit, both modes, on Linux
  in LADO's container; median and p95 into the build report.
- [ ] **Step 2: red, the hold** (integration, `server` mode; skipped in the default mode):
  - `test_a_message_taken_while_the_server_was_down_is_not_typed_again`: a worker busy; the
    supervisor's message typed; the server stopped; the fake agent submits it (its hook
    retries, then queues); the server stays down past the first retry delay and is started
    again; the message is typed exactly once (`tmux capture-pane`, counted) and confirmed.
  - `test_a_message_sent_while_the_server_is_down_is_typed_once`: as the Mac check: sent
    through `runtime.send_message` while the server is down, its answer too; each typed once.
  - `test_no_receipt_after_the_start_hold_retypes`: no hook from the agent after the start;
    it is typed again after the hold plus the first delay, not before.
- [ ] **Step 3: red, the mark** (integration, both modes):
  - `test_a_removed_key_fails_the_launchs_messages`: the key file removed under a running
    worker; its next prompt-submit hook is refused; a message to it fails at once, the
    supervisor is told once, `lado log` has one `hooks_refused` event with `lado stop`,
    `errors.jsonl` one line; nothing more typed (counted after the retry delays).
  - `test_a_forged_key_id_marks_nothing` (`server` mode: a request with an invented key id
    on the socket): 401, no event, messages delivered.
  - `test_an_earlier_launchs_refusal_marks_nothing`.
- [ ] **Step 4:** run them, see each red for the reason the test names, commit with
  `xfail(strict=True)`; Tasks 3 and 5 remove the marks.

## Task 2: `started` and the hold in `_plan`

**Files:** `src/lado/server/run.py`, `src/lado/runtime.py`; tests `tests/test_runtime.py`,
the server's record test.

- [ ] **Step 1 (red):** unit tests of `_plan` with `hold_until`: held before it; retyped at
  `max(sent_at, hold_until) + delay`; a requeue (a hook since, agent idle) not held; a
  `HOOK_OUTPUT` wait not held; a fail held as a retype; `None` as today.
- [ ] **Step 2:** `_plan(..., hold_until=None)`; base `max(sent_at, hold_until)` for the
  retype and fail branches.
- [ ] **Step 3 (red, then green):** `_sweep_sent` computes `hold_until`: default-mode launch
  (no queue folder) None; `server`-mode with no server `inf`; `seen_at < started`
  `started + START_HOLD`; else None; `server.json` read at most once per call and only when
  a retry or fail of such a launch is due. `START_HOLD` from `LADO_START_HOLD` (D11).
- [ ] **Step 4:** `server/run.serve` records `started` (time after the lock, before the
  start's queue read) in `server.json`; a unit test.
- [ ] **Step 5:** Task 1's hold tests pass; remove their `xfail`.

## Task 3: the launch's key id and whether a refusal marks

**Files:** `src/lado/providers/base.py`, `src/lado/agent_token.py`; tests
`tests/test_agent_token.py`, `tests/test_providers.py`.

- [ ] **Step 1 (red):** the launch writes `<config folder>/token-key` (600) with the id of
  the key its token was made with; `agent_token.marks(reason, token, session, agent,
  instance)` (or the name the code prefers) is True only for "unknown key" with the token's
  key id equal to the file's, False for an invented id, a missing file, any other reason.
- [ ] **Step 2:** implement; the token's text is never logged.

## Task 4: the mark in `state` and `runtime`

**Files:** `src/lado/state.py`, `src/lado/runtime.py`; tests `tests/test_state.py`,
`tests/test_runtime.py`.

- [ ] **Step 1 (red):** `state.mark_refused(session, agent, instance, text)`: once per
  launch (no event if the latest `hooks_refused` has no `spawned` after it); in one
  transaction the event, status `waiting`, `pending` and `sent` messages `failed`; returns
  the failed messages. `state.refused(session, agent)` → the text or None.
- [ ] **Step 2 (red):** `take_pending` and `sweep` take nothing for a marked launch; `post`
  to it stores the message `failed` and `send_message` returns the reason; LADO's own
  message to it is reported to the supervisor; `_Reasons` shows the mark's text for the
  `waiting` agent.
- [ ] **Step 3:** check every launch path writes `spawned` (D3); report the result.
- [ ] **Step 4:** implement.

## Task 5: marking from the hook paths

**Files:** `src/lado/agent_api.py`, `src/lado/server/agent_socket.py`; tests
`tests/test_hook_halves.py`, `tests/test_agent_socket.py`.

- [ ] **Step 1 (red):** one process: a hook with a token whose key was removed marks the
  current launch, tells the senders after the commit, journals once; a second hook
  journals nothing and adds no event.
- [ ] **Step 2 (red):** the entry: a 401 "unknown key" for the current launch with the
  recorded key id marks; an invented id does not; "another launch" does not; a 409 with a
  valid token of the current launch marks with the version reason; a queued entry of the
  current launch refused for "unknown key" marks.
- [ ] **Step 3:** `agent_api.mark_refused` (D5): binds the session's tmux socket for the
  notices, never raises (logged, journaled `agent-api:mark`).
- [ ] **Step 4:** Task 1's mark tests pass; remove their `xfail`.

## Task 6: `/errors` out of the statistics and the dating boundary

**Files:** `src/lado/telemetry.py`; tests `tests/test_telemetry.py`,
`tests/test_agent_socket.py`.

- [ ] **Step 1 (red):** `record_client` with sending on writes its line and queues nothing.
- [ ] **Step 2:** the boundary test of D7: a queued turn start read by a live turn end whose
  age is just under, at and just over `RETRY_FOR`; the test states which is taken as late,
  so a later change of the dating shows in it.

## Task 7: docs and CHANGELOG

- [ ] `docs/design/agent-api.md`: the hold, the mark, `/errors`; "Not built yet" shrinks.
- [ ] `docs/design/agents.md`: delivery, the hold and the refused launch.
- [ ] `docs/design/modules.md`, `docs/cli.md` (`lado log`'s `hooks_refused`;
  `server.json`'s `started`).
- [ ] CHANGELOG `### Fixed`: the line the human approved at the design.

## Task 8: the regression run and the checks

- [ ] `make lint`, `make test`; each changed integration file with `-m integration` in both
  modes (`AGENT_API=server`); `openspec validate agent-api-retype-hold-refused-launch
  --strict` and the trial archive.
- [ ] The hook's timing again, both modes, against Task 1.
- [ ] A live run, `make test-live-local`, the four CLIs, in LADO's container; its cost to
  the lead.
- [ ] The manual checklist in the pull request (both machines, both modes): the key removed
  under a running agent; the server stopped longer than 15 s while the agent takes a
  message. The developer runs it word for word on Linux in LADO's container first.
- [ ] CI's `ci-ok` green.
