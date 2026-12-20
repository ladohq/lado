# The hook's on-disk queue and the receipt apart from the answer: implementation plan

**Goal:** with `LADO_AGENT_API=server`, what a hook learned while `lado server` could not be
reached waits in its launch's queue on disk and is applied once when the server reads it:
the agent is never left busy by a lost turn's end, a message sent meanwhile is delivered
once, the print of a hook's output is confirmed by the messages' ids, a database failure
outside an event's handling is tried again, and the feed gets one notice per agent and
outage. The default mode is unchanged.

**Architecture:**
- `lado/agent_queue.py` (new, standard library only): the entry's format, the client's
  writer with its caps and `dropped` count, the server's strict reader.
- `agent_client`: queues the event, `/hook/done` and `/errors` after the budget.
- `providers/base` and `runtime`: `LADO_AGENT_API_QUEUE` and the launch's folder.
- `server/agent_socket` and `server/run`: the reads (start, before a request, every 2 s),
  the per-launch lock, the batch's dating, applying, moving aside, the notice; 503 `event
  not processed`.
- `agent_api`, `hooks`, `runtime`, `state`: a queued event without an answer; the print by
  ids.

**Tech stack:** Python 3.10+ standard library (`os.scandir`, `os.replace`, `json`,
`threading`), pytest, the integration tests' fake agent and a real `lado server`.

**Spec:** `openspec/changes/agent-api-hook-queue/` (proposal, the deltas of `agent-api` and
`turn-end-hand-over`, `design.md` D1–D12) and
`docs/superpowers/specs/2026-12-04-agent-api-hook-queue-design.md`.

## Global constraints

- No new dependency (ask the lead). No schema change: if one turns out to be needed, ask the
  lead; a second, ask the human "a step or a new task?".
- The default stays `inprocess`, and its behaviour does not change. The one shared change
  there is the print by ids (D8): its existing tests stay green unchanged.
- Hook time, median of 20 runs on the same machine, against `main`:
  - default mode more than 10 % slower: stop and ask the human;
  - `server` mode more than 20 % slower: a finding for the lead in the build report.
- The queue's caps are D3's numbers; a change of them is a question for the human.
- Live runs over $1 in total: stop and ask the human.
- No epic numbering, step names or `docs/epics/` links in code, docs, specs or the UI.
- No token's text in any log line, journal line, refused file's name or test output.
- Each negative test is run red before its fix, and the build report says so.
- Tests and manual checks write only under their own temporary folders; temporary folders
  of sessions and agents are under `/tmp/lado-<uid>/` on both systems.

## Review focus

1. **Applied twice.** A live event, its retry and its queued copy share one id; the queued
   path must go through the same in-flight table and stored ids as the live one (Task 5).
   The gate test counts each fact's effect.
2. **The order of a queued turn end and a live turn start** (D7). Task 5's unit tests and
   the integration test of a late `session.idle`.
3. **Nothing new on the default path.** `agent_api_env` gives no queue variable unset; the
   client never touches the disk on success; Task 1's timing.
4. **The token on disk.** File mode 600, folder 700; never in `hooks.log`, `errors.jsonl` or
   the refused file's name.
5. **A failure inside `handle` is not turned into 503** (D9): Task 4 has a test for each
   side.

---

## Task 1: the baseline and the red tests

**Files:** a throwaway timing script in `$TMPDIR`; `tests/integration/test_server_outage.py`
(new); `tests/test_agent_queue.py` (new, empty of code under test yet).

- [ ] **Step 1:** Time 20 runs of the hook command on `main`'s commit, both modes, on Linux
  in LADO's container, as LAD-370's Task 1 did; median and p95 into the build report.
- [ ] **Step 2: the gate's red test** (integration, fake agent, `server` mode only:
  `pytest.mark.skipif` in the default mode, which has no server):
  `test_a_turn_end_lost_while_the_server_was_down_is_applied_once_it_is_back`. A worker
  starts a turn; the test stops the session's `lado server` (`stop_server`); the fake agent
  ends its turn; the hook exits 0 within its budget and prints nothing; the supervisor's
  message to the worker is sent while the server is down (`runtime.send_message`, as
  LADO's tool does in `lado mcp`'s own process, which needs no server yet); the server starts
  again (`start_server` on the same home); within a few seconds the worker is idle and the
  message is typed into its window exactly once (`tmux capture-pane`, counted); `lado log`
  has at most one `server_unreachable` event of the worker; no `agent_requests` id has two
  effects (the worker's status events counted).
- [ ] **Step 3: the socket's red test**:
  `test_a_queue_is_read_when_the_socket_is_made_again`. The server keeps running; the test
  removes its socket file; the fake agent ends its turn (queued); the watcher makes the
  socket again; the worker becomes idle with no live event of it.
- [ ] **Step 4:** Run both red on `main`'s code; their output into the build report; commit
  them with `xfail(strict=True)`, removed by the task that makes each pass.

## Task 2: the entry's format and the writer

**Files:** `src/lado/agent_queue.py` (new); `tests/test_agent_queue.py`;
`tests/test_lazy_imports.py`.

- [ ] **Step 1: tests first.**
  - An entry written whole: the file appears only under its final name (a reader that lists
    the folder during a slow write sees only `.tmp`), mode 600, the folder untouched.
  - The caps (D3): an entry of 1 MiB + 1 byte is not written and `dropped` gets one line; the
    1001st entry and the entry that would pass 16 MiB likewise; 200 KiB is written whole.
  - `dropped` stops at 64 KiB and the count says "at least".
  - The reader: entries in order of `written`, then the name; a `.tmp` file older than a
    minute removed, a younger one left.
  - The strict parse (D11), each refused with its reason: not JSON, a list, a field missing,
    an unknown field, a wrong type, `format` 2, `api` not served, `kind` unknown, over 1 MiB,
    the 1001st by age, a name other than the folder's launch.
  - `lado.hook_entry` still imports none of `lado.cli`, `state`, `runtime`, `tmux`
    (`tests/test_lazy_imports.py`), with `agent_queue` imported.
- [ ] **Step 2:** Implement D2, D3, D11's parse (the token's check stays the server's: Task 5).
- [ ] **Step 3:** `make test` green. Commit.

## Task 3: the launch's folder and the client's queueing

**Files:** `src/lado/providers/base.py`; `src/lado/runtime.py`; `src/lado/agent_client.py`;
`tests/test_providers.py`; `tests/test_runtime.py`; `tests/test_agent_client.py`.

- [ ] **Step 1: tests first.**
  - `agent_env` in `server` mode has `LADO_AGENT_API_QUEUE` = `queue_path(agent)`; unset or
    `inprocess`, no such variable (D1).
  - The launch makes the folder (700) and removes the agent's other launches' folders; in the
    default mode it makes none.
  - The client (with a fake socket path): a needs-answer hook whose server is unreachable
    queues one `event` entry after its budget and prints nothing; a notification queues at
    once; `NoAnswer` queues; 401, 409 and 500 do not; `/hook/done` unreachable queues a
    `printed` entry with the event's id; `report_error` unreachable queues an `error` entry;
    no variable: `hooks.log` says "not queued: no queue folder"; a write that fails is one
    `hooks.log` line and the hook still exits 0.
- [ ] **Step 2:** Implement D1 and D4. Remove "no queue yet" from `_outcome`.
- [ ] **Step 3:** `make test` green. Commit.

## Task 4: 503 `event not processed`

**Files:** `src/lado/agent_api.py`; `src/lado/server/agent_socket.py`;
`tests/test_hook_halves.py`; `tests/test_agent_socket.py`; `tests/test_agent_client.py`.

- [ ] **Step 1: tests first (red on `main`).**
  - `state.transaction` raising `sqlite3.OperationalError("database is locked")` at its
    begin, and at its commit: the entry answers 503 `event not processed`, no
    `agent_requests` row, the agent's status unchanged, one journal line.
  - `hooks.prepare` raising: the same.
  - An error inside `hooks.handle`: 200 `{"answer": null}`, the id kept, as before.
  - The client gets 503 then 200: it prints the second answer; 503 to the end of its budget:
    it queues the event.
- [ ] **Step 2:** Implement D9.
- [ ] **Step 3:** `make test` green. Commit.

## Task 5: the server reads, dates and applies

**Files:** `src/lado/server/agent_socket.py`; `src/lado/server/run.py`; `src/lado/agent_api.py`;
`src/lado/hooks.py`; `src/lado/state.py` (the event kind); `tests/test_agent_socket.py`;
`tests/test_hook_halves.py`; `tests/test_agent_queue.py`.

- [ ] **Step 1: tests first.**
  - Dating (D7): the spec's "A batch dated by its read" numbers; a batch's dates are never
    after the read; a client clock 40 s off changes no date.
  - A queued turn end dated before the agent's `turn_at` changes nothing but its `hooks.log`
    line; one dated after it makes the agent idle and types its queue (`by_output` false:
    nothing in any output, the messages typed).
  - A queued prompt-submit confirms the messages typed in it; again from the queue after a
    live one: nothing changes.
  - Once: an entry whose id is stored applies nothing and is removed; an entry whose id is in
    flight waits for it.
  - The token: an entry with a forged token, or one of another agent or launch, is moved to
    `refused/`, `hooks.log` and `errors.jsonl` say why without the token, nothing changes;
    `refused/` keeps the 20 newest.
  - An earlier launch's folder is removed unread with a `hooks.log` line.
  - A failure of D9's kind leaves the entry; the third failed read moves it aside.
  - The reads: at the server's start; before a live request of the launch (on `/hook/event`,
    `/hook/done`, `/mcp/tools`); in the watcher's 2 s pass; the per-launch lock (a live
    request during a pass waits, then 503 past its `Lado-Wait`).
  - The notice (D10): one `server_unreachable` event per batch with entries, its `n` from the
    client's times; a second batch within 10 s of the first's newest write adds none; `k` from
    `dropped`, then `dropped` removed and one journal line.
  - A queued session start waits for no MCP and takes no fingerprint.
- [ ] **Step 2:** Implement D5, D6, D7, D10, D11's token and launch checks. Share the live
  path's in-flight and stored-id logic with the queued one; do not copy it.
- [ ] **Step 3:** Remove the `xfail` of Task 1's tests; run them in `server` mode.
- [ ] **Step 4:** `make test` green. Commit.

## Task 6: the print by ids

**Files:** `src/lado/runtime.py` (`hand_over`); `src/lado/hooks.py` (`_idle`, `handle`);
`src/lado/agent_client.py` (`Answer.messages`); `src/lado/agent_api.py` (`answer_body`,
`hook_done`); `src/lado/state.py` (`output_printed`, `output_not_taken` by ids);
`src/lado/server/agent_socket.py` (`_hook_done` takes the ids from the kept answer);
`tests/test_hook_halves.py`; `tests/test_state.py`; `tests/test_agent_socket.py`.

- [ ] **Step 1: tests first.**
  - The spec's "Only the messages the answer carried": #7 printed, #9 handed over later is
    not.
  - `/hook/done` for an id whose kept answer has no `messages`: marks by `since`, as before.
  - A queued `printed` entry marks the ids of the answer kept under its event's id.
  - A failure after the answer makes those ids typed.
  - The default mode's existing hook-halves tests unchanged and green.
- [ ] **Step 2:** Implement D8.
- [ ] **Step 3:** `make test` green. Commit.

## Task 7: the end-to-end tests

**Files:** `tests/integration/test_server_outage.py`.

- [ ] **Step 1:** Beside Task 1's two tests, in `server` mode:
  - `test_a_message_typed_during_an_outage_is_confirmed_from_the_queue`: a message typed
    into the worker's window, the server stopped before the fake agent's prompt-submit hook,
    the server back within the first retry delay: the message is delivered (confirmed) and
    typed once.
  - `test_a_print_confirmed_from_the_queue_is_not_typed_again` (a provider whose output is
    taken once printed; the fake provider's capability set so): the server stopped between
    the turn-end hook's answer and its `/hook/done`; back; no second typing after
    `LADO_HOOK_OUTPUT_WAIT` (set short in the test).
  - `test_a_late_turn_end_from_the_queue_changes_nothing`: the fake agent's turn-end hook of
    a non-waiting kind queued after a live turn start: the agent stays busy.
  - `test_a_full_queue_is_told_in_the_notice`: a tiny cap through the test's environment is
    not offered (D3's caps are constants); instead the test writes 1000 entries into the
    folder before the hook, then the hook's entry is dropped, and the notice says "1 of its
    events were lost".
  - `test_the_default_mode_has_no_queue`: in the default mode the launch has no variable and
    no folder.
- [ ] **Step 2:** Run the new file in both modes: `uv run pytest -m integration -n auto
  tests/integration/test_server_outage.py` and with `--agent-api server`. Commit.

## Task 8: the documents and the measurement

- [ ] **Step 1:** Documents, true to the code:
  - `docs/design/agent-api.md`: a section "The on-disk queue" (D1–D11 as built); "The client
    as built" (the queueing, no more "not queued: no queue yet"); "Hook events in the
    server" (503 `event not processed`, the print by ids); the line "Not built yet" without
    the queue.
  - `docs/design/agents.md`: finding 2's last sentences (a queued turn end is dated by its
    batch and takes part in the order); the variable `LADO_AGENT_API_QUEUE` where the launch's
    variables are listed.
  - `docs/design/modules.md`: `agent_queue.py`; AGENTS.md's layout line for it.
  - `docs/cli.md`: the `server_unreachable` event in `lado log`.
- [ ] **Step 2:** The timing of Task 1 again, on the branch. Check against the thresholds.
- [ ] **Step 3:** Commit.

## Regression run

- `make lint`; `make test`.
- `uv run pytest -m integration -n auto` on the changed and new files under
  `tests/integration/`, in both modes (`--agent-api server` for the second).
- `openspec validate agent-api-hook-queue --strict` and the trial archive (`.lado/sdlc.md`,
  Checks).
- CI runs the whole integration suite in both modes, the UI, container and smoke tests;
  `ci-ok` must be green.
- Live: `make test-live-local`, all four CLIs, in LADO's container (the hook's client
  changes). Its cost goes to the lead.
- By hand: Claude Code on the Mac by the human's checklist; Kilo and OpenCode by the lead on
  `lado-check`; both modes on each.

## The way back

No schema change. An earlier release ignores `agent-api-queue/` folders; they go with the
agent's state. The build report says so after a check on a trial home: the branch's wheel,
a session in `server` mode with one queued entry, then `main`'s wheel: the session resumes,
the folder stays, nothing fails.

## The pull request's manual check

The pull request's description carries a checklist for an agent on each machine (the
human's Mac with Claude Code; `lado-check` with Kilo and OpenCode on OpenRouter), each step
with its expected result. The developer runs it word for word on Linux in LADO's container
before the review. Every command, cleanup included, has its own `LADO_HOME` and
`LADO_TMUX_SOCKET`; the working `lado` socket is never touched. A command kept in a variable
is a shell function (zsh does not run `$S`); in zsh, `${var}` before a colon. Typing into an
agent's terminal through the UI is "Take control". `jq` may be missing: `python3 -c`.

1. **Setup.** A fresh folder under `/tmp/lado-<uid>/`; `env | grep LADO_` and `unset` what a
   past test left; the pull request's branch cloned on its own.
2. **The build:** `make dist`, the wheel into a trial tool folder, `lado --version`.
3. **`server` mode** (`LADO_AGENT_API=server`, its own trial home, socket and UI port):
   - Start a session; tell the supervisor (in the UI's chat): "spawn a worker w1 whose task
     is to run `sleep 60` in its shell and then answer done; 20 s after the spawn send w1 the
     message ping". LADO's tools still run in `lado mcp`'s own process, so the supervisor's
     `send_message` works while the server is down.
   - While w1 sleeps: stop the trial home's server (`lado server stop`, with the trial
     `LADO_HOME`).
   - Wait for w1's turn to end. Expected: w1's window shows the turn ended within about 10 s
     of its last step, with no hook error on the screen.
   - `ls "$LADO_HOME"/agent-state/<session>/w1/agent-api-queue/*/`: one or more `.json`
     entries.
   - Start the server again (`lado ui` or `lado server` with the trial home). Expected within
     a few seconds: w1 is idle, then "ping" is typed into its window once (Take control is
     not needed: watch the terminal); `lado log <session>` has one "LADO server was
     unreachable from w1 for <n> s"; the queue folder is empty; `hooks.log` has no
     traceback.
4. **The default mode** (unset, its own home): the same scenario with the UI server stopped
   mid-turn: w1 ends its turn and gets "ping" as on `main`, and no `agent-api-queue` folder
   exists. This step would pass on `main` too, and says so.
5. **The hook's timing script**, both modes, `main`'s wheel and the branch. The numbers go
   to the lead.
6. **Cleanup:** stop the trial sessions and servers; remove the trial home, tool folder,
   repositories and the folders this run made under `/tmp/lado-<uid>/`, by exact path;
   `unset` the variables.
