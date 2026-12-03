# Hook events through the server, processed once: implementation plan

**Goal:** with `LADO_AGENT_API=server` every hook event is processed exactly once by
`lado server` (a stored answer per event id, G4), the server keeps the client's `Lado-Wait`,
one session's held hook never slows another's, and in both modes a turn's end that arrives
after the next turn's start leaves the agent busy.

**Architecture:** a new table `agent_requests` holds each processed event's id and answer;
`state.transaction()` runs an event's database work in one transaction, with tmux typing
and the agent's files after the commit (`state.after_commit`); the server's entry keeps an
in-memory registry of events in flight and bounds its waits by `Lado-Wait`; `agents.turn_at`
records the latest turn's start by the event's own time. Schema 45 → 46.

**Tech stack:** Python 3.10+ standard library (`sqlite3`, `threading`), pytest, the
integration tests' fake agent and a real `lado server`.

**Spec:** `openspec/changes/agent-api-hook-events/` (proposal, three deltas, `design.md`
D1–D12) and `docs/superpowers/specs/2026-12-03-agent-api-hook-events-design.md`.

## Global constraints

- No new dependency (ask the lead). One schema step only, 45 → 46. A need for a second:
  ask the human, "a step or a new task?".
- The default stays `inprocess`. A client in `server` mode never calls `agent_api` in its
  process.
- The hook's time in the default mode more than 10 % slower than on `main` (median of 20,
  same machine): stop and ask the human. In `server` mode more than 20 % slower than on
  `main`: a finding for the lead in the build report.
- The isolation test passes only with a lock or thread shared across sessions: stop and ask
  the lead.
- Live runs over $1 in total: stop and ask the human.
- No epic numbering, step names or `docs/epics/` links in code, docs, specs or the UI.
- No token's text in any log line, journal line or test output.
- Each negative test is run red before its fix, and the build report says so.
- Session and agent temporary folders are under `/tmp/lado-<uid>/` on both systems, not
  `$TMPDIR`. Scripts and checklists use `python3 -c` where they would use `jq`.

## Review focus

1. **A state call that opens its own connection inside the transaction.** It would wait 10 s
   for the write lock and fail. Task 2's guard test runs `handle` for every neutral event
   with a guard on `_open()`.
2. **tmux typing before the commit.** Text would be typed for a hand-over that then rolls
   back. Task 2's test checks that `after_commit` runs after `COMMIT`, and Task 3's test
   checks typing order on a turn's end.
3. **A repeat during a long MCP wait.** Claude Code retries a session-start after a broken
   connection, and the repeat must wait on its own key, never on a shared lock. Task 5's
   test sends the repeat while the first waits.
4. **The late turn's end at equal times.** A turn's end and the next turn's start a few
   microseconds apart in one process. Only a strictly earlier end is late, and Task 4 tests
   equality.
5. **A replay after the messages were typed.** The client gave up and the sweep typed the
   queue, then a late retry replays the stored answer. `HOOK_OUTPUT_WAIT` (75 s) is longer
   than any client's 25 s, so this cannot happen. Task 5's test holds the inequality.

---

## Task 1: the baseline and the red test

**Files:** a throwaway timing script in `$TMPDIR` (not committed);
`tests/integration/test_hook_events_server.py` (new).

- [ ] **Step 1:** On `main`'s commit of the branch, time 20 runs of the hook command as
  `base.hook_argv` writes it, for a `Stop` of an idle agent with an empty queue (the fake
  agent's payload on stdin), wall time from spawn to exit, in both modes. The `server` mode
  runs against a running `lado server` of the trial home. Record median and p95 in the
  build report. Keep the script for Task 7.
- [ ] **Step 2:** Write the default mode's late turn's end test:

```python
@pytest.mark.parametrize("mode", [agent_client.INPROCESS])  # server added in Task 6
def test_a_turn_end_from_before_the_next_turn_start_leaves_the_agent_busy(repo, monkeypatch, mode):
    monkeypatch.setenv(agent_client.MODE_VARIABLE, mode)
    runtime.start_session(str(repo), SESSION, None, "fake")
    wait_for(lambda: status("supervisor") == state.IDLE, "the supervisor idle")
    worker = runtime.spawn_worker(SESSION, "wait", name="w1")
    wait_for(lambda: status("w1") == state.IDLE, "w1 idle")
    # A turn's end whose hook began 2 s ago, then the next turn's start that began 1 s ago
    # and reached LADO first: the hooks run by hand with the worker's argv and env.
    run_hook("w1", worker, "UserPromptSubmit", {"prompt": "next"}, age=1.0)
    assert status("w1") == state.BUSY
    runtime.send_message(SESSION, "supervisor", "w1", "queued meanwhile")
    run_hook("w1", worker, "Stop", {}, age=2.0)
    assert status("w1") == state.BUSY
    assert not any("queued meanwhile" in str(t) for t in inputs("w1"))
    assert any("from before its latest turn's start" in line for line in hooks_log())
```

  `run_hook` spawns `interpreter.run_module("lado.hook_entry", ...)` with the argv
  `base.hook_argv` gives the fake provider's native event and the worker's launch
  environment. The age is simulated by a test-only environment variable read only by the
  tests' fake hook wrapper, or by calling `agent_api.hook_event` with a `HookCall` whose
  `began`/`started` lie in the past. The second is simpler for the default mode, and the
  `server` variant sends the request to the socket with `Lado-Age`. Use the fake
  provider's own names for the turn-start and turn-end events.
- [ ] **Step 3:** Run it: `uv run pytest -m integration -n0
  tests/integration/test_hook_events_server.py -k turn_end_from_before`. Expected: FAIL,
  the agent idle and the message typed. Copy the output into the build report.
- [ ] **Step 4:** Commit the test marked `xfail(strict=True, reason="a late turn's end")`.
  Task 4 removes the mark.

## Task 2: schema 46 and the transaction

**Files:** `src/lado/state.py`, `tests/agent_helpers.py`, `tests/test_state.py`.

**Produces:** `state.transaction() -> ContextManager[None]`;
`state.after_commit(fn: Callable[[], None]) -> None`; `state.AGENT_REQUESTS_TABLE`,
`state.AGENTS_TURN_AT`; `state.store_request(session, agent, instance, id, kind, answer:
str) -> None`; `state.stored_request(session, agent, instance, id, kind) -> str | None`;
`state.prune_requests(before: float) -> int`; `state.set_turn_at(session, agent, at)`;
`Agent.turn_at: float | None`.

- [ ] **Step 1: tests first** (`tests/test_state.py`):
  - the migration: a home at 45 (`agent_helpers.previous_schema()`) migrates to 46 with
    the table and the column, backing up `lado.db.schema-45`;
  - `transaction()`: two `state` writes inside commit together; a `BaseException` raised
    inside rolls both back; a function inside that does `BEGIN IMMEDIATE` … `ROLLBACK`
    undoes only its own writes; `after_commit` functions run in order after the commit,
    never on a rollback, and at once outside a transaction; another thread's `connect()`
    during the transaction opens its own connection and sees nothing uncommitted;
  - `store_request`/`stored_request` round trip, keyed by all five fields;
    `prune_requests` deletes `hook` rows older than its argument and keeps newer ones.
- [ ] **Step 2:** Run red: `uv run pytest -n0 tests/test_state.py -k "transaction or
  request or schema"`.
- [ ] **Step 3: build.**

```python
AGENT_REQUESTS_TABLE = """CREATE TABLE IF NOT EXISTS agent_requests (
    session TEXT NOT NULL,
    agent TEXT NOT NULL,
    instance TEXT NOT NULL,
    id TEXT NOT NULL,
    kind TEXT NOT NULL,  -- hook; later tool, operation
    state TEXT NOT NULL,  -- answered; later started
    answer TEXT,  -- the JSON body the server answered
    at REAL NOT NULL,  -- the server's time.time() at the commit
    PRIMARY KEY (session, agent, instance, id, kind)
)"""
AGENTS_TURN_AT = "ALTER TABLE agents ADD COLUMN turn_at REAL"
MIGRATIONS[45] = [AGENT_REQUESTS_TABLE, AGENTS_TURN_AT]
SCHEMA_VERSION = 46
```

  The ambient connection:

```python
_ambient = threading.local()


class _Nested:
    """The ambient connection as connect() gives it inside transaction(): a caller's own
    transaction is a savepoint of the outer one."""

    def __init__(self, conn: sqlite3.Connection, depth: int):
        self._conn, self._name, self._open = conn, f"sp{depth}", False

    def execute(self, sql: str, *args):
        word = sql.strip().upper()
        if word == "BEGIN IMMEDIATE":
            self._open = True
            return self._conn.execute(f"SAVEPOINT {self._name}")
        if word == "COMMIT" and self._open:
            self._open = False
            return self._conn.execute(f"RELEASE {self._name}")
        if word == "ROLLBACK" and self._open:
            self._open = False
            self._conn.execute(f"ROLLBACK TO {self._name}")
            return self._conn.execute(f"RELEASE {self._name}")
        return self._conn.execute(sql, *args)

    def executemany(self, sql: str, rows):
        return self._conn.executemany(sql, rows)

    def close(self) -> None:  # a savepoint left open is undone, as closing a connection does
        if self._open:
            self.execute("ROLLBACK")
```

  `connect()` yields `_Nested(_ambient.conn, depth)` (depth counted per thread) when
  `_ambient.conn` is set and closes it with `_Nested.close`, never the connection.
  `transaction()` opens a connection with `_open()` and the schema check of `connect()`,
  runs `BEGIN IMMEDIATE`, and sets `_ambient.conn` and `_ambient.after = []`. It
  `COMMIT`s on a normal exit, or `ROLLBACK`s on any exception (a `BaseException` too) and
  re-raises. Then it clears the ambient connection, closes it, and after a commit runs
  `_ambient.after` in order, each in its own `try` that journals a failure
  (`telemetry.record("state:after-commit", ...)`). A nested `transaction()` raises
  `RuntimeError`: nothing needs one. Check how each `state` function reads rows
  (`.fetchone()` on the cursor `execute` returns, `row_factory` set on the connection), so
  the wrapper passes every use through. Grep `with connect() as` for any other method it
  needs.
- [ ] **Step 4:** `tests/agent_helpers.schema_before`: assert `MIGRATIONS[45] ==
  [state.AGENT_REQUESTS_TABLE, state.AGENTS_TURN_AT]`, then for `version == 46` run
  `DROP TABLE agent_requests`, `ALTER TABLE agents DROP COLUMN turn_at`,
  `PRAGMA user_version = 45` and return. Shift the range assertion to `== 46`.
- [ ] **Step 5:** Run green: `uv run pytest -n auto tests/test_state.py`, then `make test`
  (other tests may assert the schema version).
- [ ] **Step 6:** Commit: `lado.db gets schema 46: agent_requests and agents.turn_at, and a
  transaction for a hook event's writes (LAD-356)`.

## Task 3: effects outside lado.db after the commit; handle in one transaction

**Files:** `src/lado/runtime.py` (`hand_over`, `_sweep_sent`, `agent_ended`),
`src/lado/hooks.py`, `src/lado/agent_api.py`, `tests/test_hook_halves.py`,
`tests/test_read_only_hooks.py`.

**Consumes:** `state.transaction`, `state.after_commit`.
**Produces:** `hooks.prepare(provider, event, session, agent, call) -> Prepared` (the
snapshot and the MCP wait done); `hooks.handle(provider, event, session, agent, deadline,
snapshot, at: float | None = None) -> str | None` without the MCP wait inside.

- [ ] **Step 1: tests first.**
  - `tests/test_hook_halves.py`: a turn-end with one message queued, where a
    `BaseException` subclass is raised by a patched `runtime.sweep` (after the hand-over).
    Afterwards the agent is busy, the message pending, nothing typed (the tmux recorder is
    empty), and in `server` mode's call (Task 5) no row. The same with an `Exception`:
    idle, the message `sent`, typed in by the sweep later, the error in `hooks.log`.
  - A guard test: for each neutral event the fake provider maps, `agent_api.hook_event` runs
    with `state._open` patched to fail on a second call in the thread.
  - Typing order: the tmux recorder sees the hand-over's text after the transaction's
    `COMMIT`. Wrap `state.transaction` to record "commit" in the same list.
- [ ] **Step 2:** Run red.
- [ ] **Step 3: build.**
  - In `runtime.hand_over`: `state.after_commit(lambda: tmux.send_text(session, recipient,
    text))`. The same in `_sweep_sent` for `swept.typed`. `_report_failure` stays, since it
    queues messages in `lado.db`.
  - `agent_ended`: `providers.base.remove_config_dir` through `after_commit`.
  - `hooks._write_baseline` through `after_commit`.
  - `hooks.handle`: move `_wait_for_mcp` out, into `hooks.prepare`. It reads the agent,
    and when the event is `SESSION_START` and `provider.capabilities.hold_first_turn`, it
    waits (Task 5 bounds it). It takes the fingerprint when a read-only agent's turn hook
    has no snapshot (`_fingerprint` without a snapshot, the previous argv), and returns the
    snapshot for `handle`.
  - `agent_api.hook_event`: after the token and launch checks, parse the event, run
    `prepare`, then `with state.transaction():` run `handle`. The `try/except Exception`
    that logs and journals sits inside the `with`, so an exception commits what was done
    before it (D2).
- [ ] **Step 4:** Run green: `uv run pytest -n auto tests/test_hook_halves.py
  tests/test_read_only_hooks.py tests/test_hooks*.py tests/test_runtime*.py`.
- [ ] **Step 5:** Commit: `A hook event's writes commit together, and tmux and files follow
  the commit (LAD-356)`.

## Task 4: the late turn's end

**Files:** `src/lado/hooks.py`, `src/lado/agent_api.py`, `tests/test_hook_halves.py`,
`tests/integration/test_hook_events_server.py`.

- [ ] **Step 1: tests first** (unit, `test_hook_halves.py`):
  - `prompt_submit` at `at=100.0` sets `turn_at` 100.0;
  - a `turn_end` at `at=99.0` leaves the agent busy, a queued message pending, no
    `TURN_ERROR` event, no message to the lead, the output `None`, and one `hooks.log`
    line;
  - at `at=100.0` (equal) and `at=101.0`, the turn's end is handled as before;
  - with `turn_at` NULL, it is handled as before.
- [ ] **Step 2:** Run red.
- [ ] **Step 3: build.** `agent_api.hook_event` passes `at=call.started`. In `handle`:

```python
    if event.kind == providers.TURN_END and at is not None:
        me = state.get_agent(session, agent)
        if me and me.turn_at is not None and at < me.turn_at:
            _log(
                f"{event.native or event.kind} {session}/{agent}: a turn's end from before"
                f" its latest turn's start ({me.turn_at - at:.3f} s earlier); ignored"
            )
            return None
```

  This runs before `state.seen` and every other effect. At `PROMPT_SUBMIT`, call
  `state.set_turn_at(session, agent, at)` when `at` is not `None`. Use the event's native
  name if `providers.Event` carries it, else the kind.
- [ ] **Step 4:** Remove the `xfail` of Task 1. Run unit and the integration test green.
- [ ] **Step 5:** Commit: `A turn's end from before the agent's latest turn start leaves it
  busy (LAD-356)`.

## Task 5: the server's entry: Lado-Wait, the store, the registry

**Files:** `src/lado/server/agent_socket.py`, `src/lado/agent_client.py` (`HookCall`),
`src/lado/agent_api.py`, `src/lado/hooks.py`, `tests/test_agent_socket.py`.

**Produces:** `HookCall.wait_until: float | None = None` (monotonic); `agent_api.hook_event(
token, call, store: bool = False) -> Answer | None`.

- [ ] **Step 1: tests first** (`tests/test_agent_socket.py`, a real `Entry` on a temp
  socket, `agent_api` patched where it needs holding):
  - `/hook/event` and `/hook/done` without `Lado-Wait`, and with `Lado-Wait: soon`: 400
    `Lado-Wait: ...`, and nothing changes. Without `Lado-Event-Id`, or with one that is not
    32 hex digits: 400 naming it.
  - The same id twice: the second answer equals the first, and the patched server half ran
    once.
  - A repeat while the first is held on an `Event`: answered with the first's answer once
    released. With `Lado-Wait: 0.5` and the first still held, 503 `event in progress`
    within 0.5 s.
  - Another launch's same id: processed, with its own answer.
  - A client that closes before the answer: the row is stored, and a repeat gets it.
  - `Lado-Wait: 8.5` on a session-start of a `hold_first_turn` agent whose MCP is never
    ready: answered within 8.5 s, and `hooks.log` has the "not ready" line. A shortened
    `hooks.MCP_READY_TIMEOUT`/`MCP_READY_POLL` may scale this down, the ratio kept.
  - An MCP ready 15 s after the request (scaled the same way): answered when it is ready.
  - `runtime.HOOK_OUTPUT_WAIT > agent_client.ANSWER_WITHIN`.
- [ ] **Step 2:** Run red.
- [ ] **Step 3: build.**
  - Parse `Lado-Wait` (`_SECONDS`) and `Lado-Event-Id` (`[0-9a-f]{32}`) on the hook's
    routes, required, after `Lado-Age`. Record the arrival (`time.monotonic()` once the
    headers are read). Then `wait_until = arrival + wait - WAIT_MARGIN` (0.25 s).
  - The route's call gains the request's headers: give `_Route.call` one more argument, a
    small `_Request(age, wait_until, event_id)`.
  - A module-level registry:

```python
_in_flight: dict[tuple[str, str, str, str], "_Flight"] = {}
_flights = threading.Lock()  # held only for the dict's lookup and update


@dataclass
class _Flight:
    done: threading.Event = field(default_factory=threading.Event)
    answer: dict | None = None
```

  - `_hook_event`: key from the claims and the id. Under `_flights`, take the flight or
    register a new one. If taken: `flight.done.wait(max(0, wait_until -
    time.monotonic()))`, then return `flight.answer`, or raise `_Refused(503, "event in
    progress")` when it is unset. Otherwise read
    `state.stored_request(*key, "hook")`; when found return `json.loads` of it. Otherwise
    call `agent_api.hook_event(token, call, store=True)` and return its body. In a
    `finally`, set `flight.answer`, `flight.done.set()` and remove the key under
    `_flights`.
  - `agent_api.hook_event(..., store=True)` writes `state.store_request(..., "hook",
    json.dumps(body))` as the last statement inside `state.transaction()`, the answer's
    body in the route's form, `None` after a caught exception (D2). Keep the route's body
    form in one function both use.
  - `hooks.prepare`'s MCP wait ends at `min(time.monotonic() + MCP_READY_TIMEOUT,
    call.wait_until)` when `wait_until` is set, and its log line says "within the hook's
    deadline" then.
- [ ] **Step 4:** Run green: `uv run pytest -n auto tests/test_agent_socket.py
  tests/test_agent_client.py tests/test_hook_halves.py`.
- [ ] **Step 5:** Commit: `The server answers a repeated hook event with its first answer
  and keeps the client's Lado-Wait (LAD-356)`.

## Task 6: pruning, end to end, isolation

**Files:** `src/lado/server/run.py`, `tests/test_server.py` (or the file that tests
`housekeeping`), `tests/integration/test_hook_events_server.py`.

- [ ] **Step 1:** Pruning, test first: `housekeeping` calls
  `state.prune_requests(time.time() - 24 * 3600)` at its first round and each round after.
  A raising prune is journaled (`server:prune`), and the loop goes on. Build, run green.
- [ ] **Step 2:** Integration, in `test_hook_events_server.py`, with the `server` fixture
  of `test_server_launch_process.py` and `LADO_AGENT_API=server`:
  - **A lost answer:** w1 idle, one message queued. Send w1's turn-end to the socket with
    a fixed id and close the connection before reading. Then send it again with the same
    id and read it. The answer's output carries the message once, the message's row has
    one hand-over (`attempts == 1`), and after the confirmation it is delivered once.
  - **A late turn's end in `server` mode:** Task 1's test parametrized with
    `agent_client.SERVER`. The ages are sent as `Lado-Age`.
- [ ] **Step 3:** The isolation test (D10):

```python
def test_a_session_held_in_the_server_does_not_slow_another_session_s_hooks(...):
    # Sessions A and B started in server mode with the fake agent.
    baseline = median(time_hook(B_worker) for _ in range(10))
    held = hold_session_start(A_worker, wait=20)  # a thread: POST /hook/event with A's
    # token, a session-start of a hold_first_turn agent, MCP never ready, Lado-Wait 20
    during = median(time_hook(B_worker) for _ in range(10))
    assert held.is_alive()  # A is still held
    print(f"baseline {baseline * 1000:.0f} ms, while A is held {during * 1000:.0f} ms")
    assert during <= 2 * baseline and during < 1.0
```

  `time_hook` spawns B's prompt-submit hook process exactly as `hook_argv` writes it, with
  B's launch environment, and returns its wall time. If the fake provider has no
  `hold_first_turn`, give the test a provider variant with it (the fake provider's
  capabilities are the test's to set). Never patch the server's code to hold.
- [ ] **Step 4:** Run: `uv run pytest -m integration -n auto
  tests/integration/test_hook_events_server.py`. Copy the isolation test's printed numbers
  into the build report.
- [ ] **Step 5:** Commit: `The server prunes event ids after a day; end-to-end tests of a
  lost answer and of one session not slowing another (LAD-356)`.

## Task 7: the measurement after

Run Task 1's script on the branch, both modes, 20 runs each, on Linux. Apply the thresholds
of the Global constraints. The numbers (Linux, and macOS from the human's checklist) go
into the pull request's description.

## Task 8: documents

- `docs/design/agent-api.md`:
  - "The entry as built": the checks gain `Lado-Wait` and `Lado-Event-Id`, the registry
    and the stored answer.
  - "The client as built": the line "The server ignores the last two until it keeps event
    ids" goes.
  - "Not built yet" without the event ids and `Lado-Wait`.
  - Decision 11's waits now bounded.
- `docs/design/agents.md`:
  - Notes, finding 2, resolved by the turn start's time.
  - The hook's server half in one transaction, waits before it.
- `docs/design/modules.md`: `state.transaction`, `after_commit`, `agent_requests`;
  `agent_socket`'s registry.
- `docs/testing.md`: the isolation test and what it measures.
- CHANGELOG.md under `## 0.51.0 (unreleased)`, `### Fixed`, the line the human approved.
- Commit: `Docs: hook events through the server, once (LAD-356)`.

## Regression run

`make lint`; `make test`; `uv run pytest -m integration -n auto
tests/integration/test_hook_events_server.py tests/integration/test_agent_api_client.py
tests/integration/test_server_process.py tests/integration/test_mid_turn_messages.py`;
`openspec validate agent-api-hook-events --strict` and the trial archive. CI runs the whole
integration suite (`make test-integration`), the UI, container and smoke tests; `ci-ok`
green. Live: `make test-live-local`, all four CLIs, in LADO's container (the developer or
the lead). Claude Code in `server` mode by the human's checklist on the Mac. Kilo and
OpenCode in `server` mode by the lead on `lado-check`. Each run's cost goes to the lead.

## The way back

On a trial home: a 0.50.x wheel (`uvx --from lado==0.50.<latest>`) makes `lado.db` at 45.
The branch's wheel migrates it (`lado --version` with no session, or `lado start` of a
scratch repository, then `lado stop`). `backups/lado.db.schema-45` exists. Then `lado
update 0.50.<latest> --yes` restores it: `PRAGMA user_version` is 45, and the session made
before the migration starts on it. The commands and their output go into the build report.

## The pull request's manual check

The pull request's description carries a checklist for an agent on each machine (the
human's Mac, `lado-check`). Each step has its expected result. The developer runs it word
for word on Linux (LADO's container or a copy) before the review.

1. **Setup.** A fresh folder under `/tmp/lado-<uid>/` (not `$TMPDIR`). Run
   `env | grep LADO_` and `unset` whatever a past test left (`LADO_AGENT_API`,
   `LADO_AGENT_API_ADDRESS`, `LADO_HOME`, `LADO_TMUX_SOCKET`). Fetch and check out the pull
   request's branch in a clone of its own, never the human's working copy.
2. **The build** by LAD-321's rules: `make dist`, the wheel into a trial tool folder; the
   branch's build told from the release (`lado --version`).
3. **Both modes**, each in its own trial `LADO_HOME`, `LADO_TMUX_SOCKET` and UI port: a
   session (Claude Code on the Mac, Kilo or OpenCode on `lado-check`) in a scratch
   repository with its own commit author.
   - A turn; `spawn_worker` and a message to it; an MCP tool (`list_agents`); `lado stop`.
     Expected: as on `main`; `hooks.log` without errors.
   - `server` mode: `python3 -c` over `lado.db` shows `agent_requests` rows for the
     session's hooks. Expected: one row per hook event, `kind` `hook`.
   - `server` mode: `lado server stop` while the worker is busy, `lado ui` again within a
     few seconds. Expected: the worker's turn ends, `hooks.log` names the unreachable server,
     the next turn's hooks reach the server, and no message is handed over twice.
   - Both modes, the late turn's end: type a prompt into the worker's window right after its
     turn ends on an error. On Claude Code, a model name that does not exist makes
     `StopFailure`; or use the plugin's `session.idle` on Kilo. Expected: the worker shows
     busy, and if the late end came after the prompt, `hooks.log` has "a turn's end from
     before its latest turn's start". This step depends on timing, so the report says
     whether the race was hit.
4. **The way back**, on a trial home: from 0.50.x to the branch and back, as "The way back"
   above. Expected: schema 46, then 45 and the copy restored.
5. **The hook's timing script** (in the pull request, run from the trial folder): both
   modes, the `main` wheel and the branch. The numbers go back to the lead.
6. **Cleanup.** Stop the trial sessions and servers. Remove the trial homes, the trial tool
   folder, the scratch repositories and the trial folders under `/tmp/lado-<uid>/` this run
   created, by their exact paths. `unset` the variables. Nothing else.
