# The hook's server half on the launch's data: implementation plan

**Goal:** with `LADO_AGENT_API=server` the hook's server half scrubs a model server's key,
recognises Claude's refusal on a model server, and types into the session's own tmux
socket, all from what LADO recorded and not from `lado server`'s environment. Every Agent
API request names its agent, and a mismatch with the token is refused. A schema error on a
hook's route says why. The default mode is unchanged.

**Architecture:**
- `providers/base.HookLaunch` (the model server and the keys) goes into `parse_event`.
- `agent_api.hook_event(in_server=...)` builds it from the agent's environment or from LADO's
  records.
- `sessions.environment` (schema 47) records the tmux socket.
- `tmux.using` binds it for the server's hook.
- The headers `Lado-Session`/`Lado-Agent`/`Lado-Instance` are checked by the entry.

**Tech stack:** Python 3.10+ standard library (`contextvars`, `urllib.parse`, `sqlite3`),
pytest, the integration tests' fake agent and a real `lado server`.

**Spec:** `openspec/changes/server-half-launch-data/` (proposal, three deltas, `design.md`
D1–D9) and `docs/superpowers/specs/2026-12-04-server-half-launch-data-design.md`.

## Global constraints

- No new dependency (ask the lead). One schema step only, 46 → 47. If a second is needed, ask
  the human: "a step or a new task?".
- The default stays `inprocess`, and its behaviour does not change.
- No key travels in a request. If the server needs anything for the keys beyond `lado.db`
  and `model_settings`, stop and ask the lead.
- Hook time limits, median of 20 runs on the same machine:
  - default mode more than 10 % slower than on `main`: stop and ask the human;
  - `server` mode more than 20 % slower: a finding for the lead in the build report.
- An environment read found off the hook's path whose fix is over 30 lines is not fixed
  here. It is named in the pull request with its owner (design D8).
- Live runs over $1 in total: stop and ask the human.
- No epic numbering, step names or `docs/epics/` links in code, docs, specs or the UI.
- No key's or token's text in any log line, journal line or test output.
- Each negative test is run red before its fix, and the build report says so.
- Temporary folders of sessions and agents are under `/tmp/lado-<uid>/` on both systems.
  Scripts use `python3 -c` where they would use `jq`.

## Review focus

1. **The default mode reads the environment exactly as before.** Task 3's unit tests build
   `HookLaunch` in the agent's process from `os.environ`, and the key changed under a
   running agent is still scrubbed there.
2. **`tmux.using` leaking across threads or events.** The binding must end with the event,
   its `after_commit` included. Task 4 tests that another thread sees no binding and that
   nothing stays bound after the event.
3. **A key in a log of the server.** `server.log` and `hooks.log` must not get the key in a
   trace of `parse_event`. Task 3's integration tests grep every file of the home, as
   `files_holding` already does.
4. **The identity check before any read.** The 400 and 401 come before `lado.db` is opened.
   Task 5 tests this with `lado.db` absent.
5. **`SchemaError` never journaled.** Task 6 checks `errors.jsonl` stays empty.

---

## Task 1: the baseline and the red tests

**Files:**
- a throwaway timing script in `$TMPDIR`;
- `tests/integration/test_provider_refusals.py`, `test_agents.py`, `test_mcp_start.py`;
- `tests/integration/test_hook_events_server.py` (new tests).

- [ ] **Step 1:** Time 20 runs of the hook command on `main`'s commit, as `base.hook_argv`
  writes it, for a `Stop` of an idle agent with an empty queue, in both modes. Use the
  method of the hook-events plan's Task 1. Record median and p95. Keep the script for
  Task 7.
- [ ] **Step 2:** Remove the `agent_api("inprocess")` pins and the `KEYS_IN_THE_AGENT_ENV`
  reason from the five tests:
  - `test_provider_refusals.py`: the Kilo/OpenCode key test (two parameters) and the Claude
    402 test;
  - `test_agents.py::test_a_running_agent_on_an_older_schema_changes_nothing_and_is_told_why`;
  - `test_mcp_start.py::test_a_token_of_another_launch_ends_lado_mcp_before_it_answers`.

  The refusal helper `refused()` runs the hook by hand in an environment it builds. In
  `server` mode it must reach the test's server: the environment's `LADO_AGENT_API` and
  address, as the suite's fixture gives agents. For the Claude test it must also write the
  agent's `settings.json` as a Claude launch on that server would (`claude._server_settings`
  through the provider's own writer, not a copy of its JSON), so `launched_on` finds the
  server.
- [ ] **Step 3:** New tests:
  - `test_a_session_on_its_own_tmux_socket_gets_its_messages_there`: the test's server runs
    on the suite's socket. A second session is started with `LADO_TMUX_SOCKET=<test
    socket>-other` in the starting process's environment. A message to its idle worker is
    typed on that socket: `tmux -L <other> capture-pane` shows it, and the suite's socket
    has no such session.
  - `test_a_hook_with_another_agent_s_token_changes_nothing`: w2's hook argv with w1's
    token. Neither agent's status or messages change, and `hooks.log` and `errors.jsonl`
    have one line each.
  - In the default mode both pass already; that is the check that the default is unchanged.
- [ ] **Step 4:** Run each in `server` mode (`uv run pytest -m integration -n0 --agent-api
  server <node id>`). Expected: FAIL. The key is found in the files, the 402 is not told,
  the message is not on `other`, the token is served, and `hooks.log` says "500 internal
  error". Copy the output into the build report. Commit the tests with
  `xfail(strict=True)` in `server` mode only; each later task removes its own marks.

## Task 2: schema 47 and the session's record

**Files:** `src/lado/state.py`, `src/lado/runtime.py`, `tests/agent_helpers.py`,
`tests/test_state.py`, `tests/test_runtime*.py` (where `start_session` is unit-tested).

**Produces:**
- `state.SESSIONS_ENVIRONMENT` (the `ALTER TABLE`);
- `MIGRATIONS[46] = [SESSIONS_ENVIRONMENT]`;
- `Session.environment: dict[str, str]`;
- `state.SCHEMA_VERSION = 47`;
- `runtime.SOCKET_VARIABLE = "LADO_TMUX_SOCKET"`, or the name `tmux` already has.

- [ ] **Step 1: tests first.** A home at 46 migrates to 47 with the column, `'{}'` in old
  rows, and the copy `backups/lado.db.schema-46`. `add_session` and `resume_session` write
  `environment`, and `get_session` reads it back. A row with `'{}'` reads as `{}`.
- [ ] **Step 2:** Implement. `schema_before` gets the assertion line for `MIGRATIONS[46]`
  and drops the column (SQLite 3.35+ `ALTER TABLE … DROP COLUMN`, as earlier steps do, or
  their table rebuild if that is what they use).
- [ ] **Step 3:** `start_session` puts `{"LADO_TMUX_SOCKET": tmux.socket()}` into the
  `Session` it adds or resumes. Unit test: a start with `LADO_TMUX_SOCKET=a`, a stop, a
  resume with `b`; the record says `b`.
- [ ] **Step 4:** `make test` green. Commit.

## Task 3: the launch context

**Files:**
- `src/lado/providers/base.py`, `claude.py`, `opencode_family.py`, `codex.py`;
- `src/lado/model_settings.py`, `src/lado/agent_api.py`, `src/lado/server/agent_socket.py`;
- `tests/test_providers.py`, `tests/test_model_settings.py`, `tests/test_hook_halves.py`.

**Produces:**
- `base.HookLaunch(server: str | None, keys: Callable[[], tuple[str, ...]])`;
- `Provider.parse_event(native, payload, launch)`;
- `base.without_keys(text, keys)`;
- `model_settings.kept_keys() -> tuple[str, ...]`;
- `agent_api.hook_event(token, call, in_server=False)`.

- [ ] **Step 1: tests first** (`tests/test_providers.py`), with `os.environ` free of
  `LADO_MODEL_KEY_*` and `LADO_MODEL_SERVER` (monkeypatch):
  - Kilo/OpenCode `parse_event` of an error whose message holds a canary key, with a launch
    whose keys give it: `***` in `error` and `details`;
  - Claude `StopFailure` with `API Error: 402 Insufficient credits` and a launch on a
    server: a refusal, not transient;
  - Claude on no server: the kind, as before;
  - Claude details with a key: `***`.
- [ ] **Step 2:** Implement D1. Every `parse_event` takes `launch`, and the base class
  documents it. `without_keys` loses its environment read. Its callers pass
  `launch.keys()`, called only when there is text to scrub.
- [ ] **Step 3:** `kept_keys()` with its test: two servers with keys, one without, one whose
  key file is a link (`Refused`, skipped). Implement on `state.list_model_servers()` (or the
  name `state` has) and `server_key`.
- [ ] **Step 4:** `agent_api.hook_event` builds the launch (D2). `store` becomes `in_server`
  and `agent_socket` passes `in_server=True`. Unit tests in `tests/test_hook_halves.py`:
  - in one process the keys come from `os.environ`;
  - in the server they come from `kept_keys`, `server` from `launched_on`, and nothing from
    `os.environ` (a canary there must not be used).
- [ ] **Step 5:** Remove the refusal tests' `xfail`. Run
  `uv run pytest -m integration -n auto tests/integration/test_provider_refusals.py` and the
  same with `--agent-api server`. Both green. Commit.

## Task 4: the tmux socket in the server

**Files:** `src/lado/tmux.py`, `src/lado/agent_api.py`, `src/lado/runtime.py` (only where
`NoSocket` needs its line), `tests/test_tmux.py`, `tests/test_hook_halves.py`.

**Produces:**
- `tmux.using(socket: str | None) -> ContextManager[None]`;
- `tmux.NoSocket(TmuxError)`.

- [ ] **Step 1: tests first** (`tests/test_tmux.py`):
  - unbound, `socket()` is the environment's;
  - bound to `x`, it is `x`, and the command recorder sees `-L x`;
  - bound to `None`, it raises `NoSocket` naming `lado stop` and `lado start`;
  - a thread started inside the binding without copying the context sees the environment's;
  - after the `with`, the environment's again.
- [ ] **Step 2:** Implement D4.
- [ ] **Step 3:** `hook_event(in_server=True)` binds `session.environment.get(
  "LADO_TMUX_SOCKET")` around the event and its `after_commit` work. A `NoSocket` while
  typing gives one `hooks.log` line and no journal line. What was handed over stays
  unconfirmed for the sweep. Unit test with the tmux recorder: a hand-over of a session
  recorded on `x` is typed with `-L x`, and one without a record types nothing and logs
  one line.
- [ ] **Step 4:** Remove the own-socket test's `xfail`. Add the integration test of a
  session without a record: in `server` mode, set `environment` to `'{}'` by SQL after the
  start. The message is typed by the session loop after `HOOK_OUTPUT_WAIT` (the suite
  shortens it as other tests do), with one `hooks.log` line. Both modes green. Commit.

## Task 5: the request names its agent

**Files:** `src/lado/agent_client.py`, `src/lado/server/agent_socket.py`,
`src/lado/agent_token.py`, `tests/test_agent_client.py`, `tests/test_agent_socket.py`.

**Produces:**
- `agent_client` sends `Lado-Session`, `Lado-Agent`, `Lado-Instance` on every request;
- `agent_token.matches(claims, session, agent, instance) -> bool`, used by `refusal` and the
  entry.

- [ ] **Step 1: tests first.**
  - `tests/test_agent_socket.py`, for each route:
    - a missing header is 400 naming it, with no `lado.db` read (the home without
      `lado.db`);
    - a header that is not valid percent-encoded UTF-8 is 400;
    - another agent's name with a valid token is 401 "another launch", with one
      `hooks.log` line under the request's session and agent and one journal line
      `<where>:token`;
    - matching headers go on.
  - `tests/test_agent_client.py`: the headers sent, including a session named `проект`.
- [ ] **Step 2:** Implement D5. Order in the entry: route, version, token present, signature,
  identity headers, size, body, launch.
- [ ] **Step 3:** Remove the token tests' `xfail`. Run both modes on
  `test_mcp_start.py` and `test_hook_events_server.py`. Commit.

## Task 6: the schema error on the hook's routes

**Files:** `src/lado/server/agent_socket.py`, `tests/test_agent_socket.py`.

- [ ] **Step 1: test first.** With `lado.db` at the previous schema, `POST /hook/event` and
  `/hook/done` are each answered 200 with `{"answer": null}` / `{}`. `hooks.log` has the
  line with "LADO was upgraded under a running session", and `errors.jsonl` has none.
- [ ] **Step 2:** Implement D6. Remove the older-schema test's `xfail`. Both modes green.
  Commit.

## Task 7: the grep, the documents, the measurement

- [ ] **Step 1:** `grep -n "os.environ\|getenv" src/lado/{agent_api,hooks,runtime,state,tmux,telemetry,loop,artifacts,runs,gui_session}.py src/lado/providers/*.py src/lado/server/agent_socket.py`.
  Classify each hit as on the hook's or `lado mcp`'s server path or not, and compare with
  design D8. Fix new finds on the path that are under 30 lines; name the rest in the pull
  request with their owner.
- [ ] **Step 2:** Documents:
  - `docs/design/agent-api.md`:
    - decision 8's status: built for hooks;
    - "The entry as built": the identity check, step 4b;
    - "Hook events in the server": the launch's data, the socket's binding, a session
      without a record, a schema error;
    - the telemetry choice (D7);
    - the key changed under a running agent.
  - `docs/design/modules.md`: `tmux.using`, `sessions.environment`, `HookLaunch`.
  - `docs/design/agents.md` where it says a hook's server half reads its environment.
- [ ] **Step 3:** The timing of Task 1 again, on the branch. Check against the thresholds.
- [ ] **Step 4:** Commit.

## Regression run

- `make lint`; `make test`.
- `uv run pytest -m integration -n auto` on the changed and new files under
  `tests/integration/`, in both modes (`--agent-api server` for the second run).
- `openspec validate server-half-launch-data --strict` and the trial archive (`.lado/sdlc.md`,
  Checks).
- CI runs the whole integration suite in both modes, the UI, container and smoke tests;
  `ci-ok` must be green.
- Live: `make test-live-local`, all four CLIs, in LADO's container (the developer or the
  lead).
- By hand: Claude Code on the Mac by the human's checklist; Kilo and OpenCode by the lead on
  `lado-check`; both modes on each. Each run's cost goes to the lead.

## The way back

1. On a trial home, a 0.50.x wheel (`uvx --from lado==0.50.<latest>`) makes `lado.db` at 45.
   No release is at 46: 0.51.0, which brings 46 and 47, is unreleased.
2. The branch's wheel migrates it 45 → 46 → 47. `backups/lado.db.schema-45` and
   `lado.db.schema-46` exist.
3. `lado update 0.50.<latest> --yes` restores the schema-45 copy. `PRAGMA user_version` is 45,
   and the session made before the migration starts on it.
4. Unit level: `tests/test_state.py` holds the 46 → 47 step and its copy.

The commands and their output go into the build report.

## The pull request's manual check

The pull request's description carries a checklist for an agent on each machine (the
human's Mac with Claude Code; `lado-check` with Kilo or OpenCode on OpenRouter). Each step
has its expected result. The developer runs it word for word on Linux in LADO's container
before the review. Every command, cleanup included, has its own `LADO_HOME` and
`LADO_TMUX_SOCKET`, and the working `lado` socket is never touched. A command kept in a
variable is written as a shell function, since zsh does not run `$S`. Typing into an agent's
terminal through the UI is "Take control", and the checklist says so.

1. **Setup.**
   - A fresh folder under `/tmp/lado-<uid>/`.
   - Run `env | grep LADO_` and `unset` what a past test left.
   - Clone the pull request's branch on its own; the human's working copy is not used.
2. **The build** by LAD-321's rules: `make dist`, the wheel into a trial tool folder, and
   `lado --version` shows the branch's build.
3. **A local server that repeats the key** (a short `python3` script in the pull request,
   written for it; OpenRouter does not repeat a key, as checked on 2026-12-04):
   - on an OpenAI-shaped request, it answers 401 with
     `{"error":{"message":"Incorrect API key provided: <the Authorization header's key>"}}`;
   - on an Anthropic-shaped request (`/v1/messages`), it answers 402 with
     `{"type":"error","error":{"type":"billing_error","message":"Insufficient credits"}}`.

   Add it in Settings → Model servers with the canary key `sk-lado-canary-370`, and add a
   model of it for the CLI under test.
4. **Both modes**, each with its own trial `LADO_HOME`, `LADO_TMUX_SOCKET` and UI port, and
   `LADO_AGENT_API=server` for the second:
   - **The key.** A worker on the local server's model gets a prompt. The chat's line and
     `lado log` show `***` and not `sk-lado-canary-370`. `grep -r sk-lado-canary-370
     "$LADO_HOME"` finds only the key's own file and the agent's own logs.
   - **402 (the Mac, Claude Code).** The supervisor on the local server's model gets a
     prompt. The human sees the refusal at once, and no resume is planned (`lado log`).
   - **Its own socket.** A second session started from a shell with
     `LADO_TMUX_SOCKET=<trial>-other`, while the server runs on `<trial>`. A message from
     the UI to its supervisor is typed into its window (`tmux -L <trial>-other
     capture-pane`).
   - **Another agent's token** (`server` mode). From a worker's own shell (Take control),
     start `lado mcp` with `LADO_AGENT=supervisor` and the worker's token. It exits with
     "the agent's token is refused", and `hooks.log` names it.
   - **An upgrade under a running session.** Install `main`'s wheel over the trial tool
     while a session runs on the branch's schema (or the reverse, per "The way back"), then
     type into the agent. `hooks.log` says "LADO was upgraded under a running session", not
     "500".
   - **The ordinary run.** A turn on OpenRouter's cheap model: as on `main`, and `hooks.log`
     without errors.
5. **The way back**, as above.
6. **The hook's timing script**, both modes, `main`'s wheel and the branch. The numbers go to
   the lead.
7. **Cleanup.**
   - Stop the trial sessions, servers and the local server.
   - Remove the model server from the trial home with the home itself. Also remove the
     trial tool folder, the scratch repositories and the trial folders under
     `/tmp/lado-<uid>/` this run made, by exact path.
   - `unset` the variables.
