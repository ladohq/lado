# One interface for agents' processes: implementation plan

**Goal:** every action LADO takes on an agent's process goes through `ExecutionBackend` in
`lado/execution.py`, whose only implementation calls today's tmux; a session's backend
acts on the socket the session recorded, so the UI's composer, answers and terminal reach
a session on another tmux socket.

**Architecture:**
- `src/lado/execution.py` (new): `ExecutionBackend` (ABC), `LocalBackend(socket)`,
  `Viewer`, `Unsupported`, `for_session`, `local`, the host functions (login windows, the
  uninstall's teardown) and the neutral re-exports (D1-D5).
- Callers (D7): `runtime.py`, `terminal.py`, `logins.py`, `runs.py`, `cli.py`,
  `uninstall.py`, `loop.py`, `agent_api.py`, `agent_env.py`, `providers/base.py`,
  `self_update.py`, `mcp_server.py`, `server/run.py`, `server/feed.py`, `server/app.py`.
- Docs (D12): `docs/design/agents.md`, `docs/design/modules.md`, AGENTS.md, BACKLOG.md,
  CHANGELOG.md.

**Tech stack:** Python 3.10+ standard library; pytest; real tmux, the fake agent and a
real `lado server` for the integration test.

**Spec:** `openspec/changes/execution-backend/` (proposal, design.md D1-D12, the delta
`execution-backend`) and `docs/superpowers/specs/2026-12-25-execution-backend-design.md`.

## Global Constraints

- The local backend calls `tmux.<function>` by module attribute at call time, with
  today's arguments: `fake_tmux` (tests/conftest.py) stays unchanged.
- No test changes behaviour; only the eight `runtime.tmux` / `projects.runtime.tmux`
  references become `tmux` (D11), listed in the build report.
- No schema change. No step numbers or links to `docs/epics/` in code, docs or specs.
- `terminal.close_viewers` and `logins.end_windows` stay the functions `runtime` calls (the
  fixture replaces them by attribute).
- Size: past ~600 added non-test lines, ask the human whether to split.
- CHANGELOG: one `### Fixed` line under `## 0.53.0 (unreleased)`, the other-socket case only.

## Review Focus

- A terminal opened for a session on another socket, then its size followed and closed
  from the server's worker thread: every call on the session's socket (Task 4's test
  checks the viewer is gone from that socket after close).
- A session whose record names no socket, inside a hook's server half: still refused with
  `NoSocket`, never typed on the server's socket (Task 1's test, `test_hook_halves.py`
  unchanged).
- `close_viewers(None)` at the server's start with sessions on two sockets: both swept,
  another `LADO_HOME`'s viewers kept (Task 4).
- A tmux missing from PATH: every verb still raises `Missing` where it did, never reads as
  "gone" (Task 1's test).
- `lado attach` and `lado start`'s attach from a shell on another socket: as the
  `session-stop` specs say (the existing `test_session_sockets.py` tests, unchanged).

### Task 0: Baseline and the red integration tests

**Files:** Test: `tests/integration/test_session_sockets.py`

- [ ] Note `main`'s three CI runs of the day: the longest `integration` shard each (run
  ids, seconds) for the build report.
- [ ] Time on Linux, `main`: the UI terminal's open (websocket connect to the first
  output) and a delivery (`POST /api/sessions/<s>/messages` to the text visible in the
  window, `tmux capture-pane`), median of 15 each; the Mac's numbers come with its manual
  check, alternated branch/main.
- [ ] Add to `test_session_sockets.py`, reusing its `elsewhere` fixture and the `api` /
  `server` fixtures of `tests/integration/conftest.py` (a server started on the test's own
  socket, so the session's socket is another):

```python
def test_the_ui_composer_reaches_a_session_on_another_socket(elsewhere, api):
    api.post(f"/api/sessions/{SESSION}/messages", json={"text": "hello from the ui"})
    agent_helpers.wait_for(
        lambda: "hello from the ui" in pane_text_on(elsewhere, SESSION, "supervisor"),
        "the message typed on the session's socket",
        SESSION,
    )


def test_an_answer_reaches_a_session_on_another_socket(elsewhere, api):
    question = ask_as_supervisor(
        SESSION, "which?", choices=["a", "b"]
    )  # the fake agent's ask_human
    api.post(
        f"/api/sessions/{SESSION}/answers",
        json={"answers": [{"question": question, "choice": "a"}]},
    )
    agent_helpers.wait_for(
        lambda: f"Answer to #{question}: a" in pane_text_on(elsewhere, SESSION, "supervisor"),
        "the answer typed on the session's socket",
        SESSION,
    )


def test_the_terminal_of_a_session_on_another_socket_opens_and_closes_there(elsewhere, api):
    with api.websocket_connect(f"/api/sessions/{SESSION}/agents/supervisor/terminal") as ws:
        assert ws.receive_bytes()  # the window's output
        assert viewers_on(elsewhere) == 1
    agent_helpers.wait_for(lambda: viewers_on(elsewhere) == 0, "the viewer removed", SESSION)


def test_a_stop_removes_the_viewers_on_the_session_s_socket(elsewhere, api):
    with api.websocket_connect(f"/api/sessions/{SESSION}/agents/supervisor/terminal") as ws:
        ws.receive_bytes()
        api.post(f"/api/sessions/{SESSION}/stop")
    assert viewers_on(elsewhere) == 0
    assert viewers_on(os.environ[tmux.VARIABLE]) == 0
```

  with helpers in the file: `pane_text_on(socket, session, window)` (`tmux -L <socket>
  capture-pane -p -t =<session>:=<window>`), `viewers_on(socket)` (`list-sessions -F
  '#{@lado-viewer}'` counting `1`), and the question asked the way
  `test_human_messages.py::test_the_agents_question_is_answered_through_the_api` asks it.
  Adapt names to the fixtures as they are; the assertions stay.
- [ ] Run on `main`'s code: `uv run pytest -m integration -n0
  tests/integration/test_session_sockets.py -k "ui_composer or answer_reaches or terminal_of
  or removes_the_viewers"`. Expected: the four FAIL (nothing typed, no viewer on the other
  socket). Commit them with `xfail(strict=True, reason="the UI acts on the server's socket")`;
  the red output goes into the build report.

### Task 1: `lado/execution.py`

**Files:** Create `src/lado/execution.py`; Test: `tests/test_execution.py`

**Produces:** `ExecutionBackend`, `LocalBackend`, `Viewer`, `Unsupported`,
`for_session(session: str | state.Session) -> ExecutionBackend`, `local() ->
ExecutionBackend`, the host functions, `ExecutionError`, `Missing`, `NoSocket`,
`SOCKET_VARIABLE`, `socket`, `using`, `without_agent_vars`, `clean_env`.

- [ ] Write the tests first:

```python
def test_a_session_s_backend_runs_each_verb_on_the_recorded_socket(monkeypatch, home):
    seen = []
    monkeypatch.setattr(tmux, "send_text", lambda *a: seen.append(tmux.socket()))
    make_session("pay", environment={tmux.VARIABLE: "lado-a"})
    execution.for_session("pay").type_text("pay", "supervisor", "hi")
    assert seen == ["lado-a"]


def test_the_backend_keeps_its_socket_in_another_thread(monkeypatch, home):
    seen = []
    monkeypatch.setattr(tmux, "window_size", lambda t: seen.append(tmux.socket()) or (80, 24))
    make_session("pay", environment={tmux.VARIABLE: "lado-a"})
    backend = execution.for_session("pay")
    t = threading.Thread(target=backend.terminal_size, args=("lado-view-1",))
    t.start()
    t.join()
    assert seen == ["lado-a"]


def test_a_session_with_no_recorded_socket_acts_on_the_context_s(monkeypatch, home):
    make_session("old", environment={})
    with tmux.using(None, "old"):
        with pytest.raises(execution.NoSocket):
            execution.for_session("old").type_text("old", "supervisor", "hi")


def test_a_missing_tmux_is_missing_not_gone(monkeypatch, home):
    monkeypatch.setattr(tmux, "has_session", raise_(tmux.TmuxMissing("no tmux")))
    with pytest.raises(execution.Missing):
        execution.local().alive("pay")


def test_a_backend_without_a_verb_cannot_be_made():
    class Half(execution.ExecutionBackend):
        def alive(self, session):
            return True

    with pytest.raises(TypeError):
        Half()


def test_a_backend_without_popup_refuses_it_by_name():
    backend = minimal_backend_without_popup()  # every required verb, no popup
    with pytest.raises(execution.Unsupported, match="popup"):
        backend.popup("pay", "t", ["true"], {})
```

- [ ] Run `uv run pytest -n0 tests/test_execution.py`: FAIL (no module).
- [ ] Write the module:

```python
"""Where agents run: ExecutionBackend, the one interface every action on an agent's process
goes through (docs/design/agents.md, "Where agents run"). Its only implementation,
LocalBackend, runs them in tmux on a socket: a session's backend (for_session) on the one
its record names, so a call reaches that session's tmux server whoever makes it and in
whatever thread; local() on this process's own."""

import abc, contextlib, dataclasses
from lado import gui_session, state, tmux

ExecutionError, Missing, NoSocket = tmux.TmuxError, tmux.TmuxMissing, tmux.NoSocket
SOCKET_VARIABLE = tmux.VARIABLE
socket, using = tmux.socket, tmux.using
without_agent_vars, clean_env = tmux.without_agent_vars, tmux.clean_env


class Unsupported(ExecutionError):
    """An optional verb this backend does not have."""

    def __init__(self, verb: str, backend: "ExecutionBackend"):
        super().__init__(f"{type(backend).__name__} has no {verb}")
        self.verb = verb


@dataclasses.dataclass(frozen=True)
class Viewer:
    name: str
    argv: list[str]
    size: tuple[int, int]


class ExecutionBackend(abc.ABC):
    socket: str | None

    @abc.abstractmethod
    def start_host(self, session: str, agent: str, cwd: str, command: list[str]) -> list[str]: ...
    @abc.abstractmethod
    def launch(self, session: str, agent: str, cwd: str, command: list[str]) -> None: ...
    @abc.abstractmethod
    def alive(self, session: str) -> bool: ...
    @abc.abstractmethod
    def agents(self, session: str) -> list[str]: ...
    @abc.abstractmethod
    def kill(self, session: str, agent: str) -> None: ...
    @abc.abstractmethod
    def kill_session(self, session: str) -> None: ...
    @abc.abstractmethod
    def type_text(self, session: str, agent: str, text: str) -> None: ...
    @abc.abstractmethod
    def open_terminal(
        self,
        session: str,
        agent: str,
        labels: dict[str, str],
        options: dict[str, str],
        ignore_size: bool,
    ) -> Viewer: ...
    @abc.abstractmethod
    def terminal_size(self, viewer: str) -> tuple[int, int]: ...
    @abc.abstractmethod
    def close_terminal(self, viewer: str) -> None: ...
    @abc.abstractmethod
    def close_viewers(
        self, labels: tuple[str, str, str], home: str, session: str | None
    ) -> list[str]: ...
    @abc.abstractmethod
    def attach_command(self, session: str) -> list[str]: ...
    def popup(self, session: str, title: str, argv: list[str], env: dict[str, str]) -> int:
        raise Unsupported("popup", self)


class LocalBackend(ExecutionBackend):
    def __init__(self, socket: str | None):
        self.socket = socket

    def _on(self):
        return tmux.using(self.socket) if self.socket else contextlib.nullcontext()

    def type_text(self, session, agent, text):
        with self._on():
            tmux.send_text(session, agent, text)

    # ... every verb the same way, calling the tmux function of design.md D3
```

  `open_terminal` moves `terminal.open`'s tmux part (version check, `new_viewer`,
  `link_viewer`, `window_size`, `attach_viewer_argv`, the viewer's kill on a failure) and
  raises `Unsupported` with today's text for a tmux before 3.2 and `ExecutionError` otherwise, as today; `terminal.py` keeps `VIEWER`, `HOME`, `SESSION`,
  `_options` (with `tmux.VIEWER_TABLE` passed as `execution.VIEWER_TABLE`) and turns the
  error into `NoTerminal`. `start_host` passes `before_attempt=lambda:
  gui_session.ensure_server(tmux.socket())` inside its binding. `for_session` reads
  `state.get_session` for a name, takes `environment.get(SOCKET_VARIABLE)`; no row →
  `local()`. Host functions: `host_login_windows(*labels)` (`sessions_with`),
  `host_pane_text`, `host_open_window(name, cwd, cmd, options)` (`new_labelled_session`
  with `ensure_server`), `host_kill(name)`, `host_server_running()`, `host_sessions()`,
  `host_pane_pids(session)`, `host_kill_server()`.
- [ ] Run `uv run pytest -n0 tests/test_execution.py`: PASS. `make lint`.
- [ ] Commit `src/lado/execution.py tests/test_execution.py`: "One interface for agents'
  processes, its local backend on a session's socket (LAD-438)".

### Task 2: The grep-style test

**Files:** Test: `tests/test_execution_imports.py`

- [ ] Write it now; it passes only once Tasks 3-5 are done, so it is run and committed
  at Task 5's end:

```python
ALLOWED = {
    "execution.py": None,
    "tmux.py": None,
    "gui_session.py": None,  # None: any name
    "doctor.py": (
        {"parse_version", "POPUP_VERSION", "POPUP_BORDER_VERSION"},
        "the doctor checks the installed tmux program itself, no agent verb",
    ),
}


def test_only_the_execution_module_reaches_tmux():
    wrong = []
    for path in sorted(SRC.rglob("*.py")):
        names = tmux_names_used(path)  # None if it does not import lado.tmux
        if names is None:
            continue
        entry = ALLOWED.get(path.name) if path.parent == SRC else None
        if path.name in ("execution.py", "tmux.py", "gui_session.py") and path.parent == SRC:
            continue
        extra = names - (entry[0] if entry else set())
        if extra:
            wrong.append(f"{path.relative_to(SRC)}: {sorted(extra)}")
    assert not wrong
```

  `tmux_names_used` walks `ast` for `import lado.tmux`, `from lado import tmux` (anywhere,
  aliases too) and `from lado.tmux import a, b`, then collects `tmux.<attr>` attributes and
  the names imported. Add a test that the helper catches each form on a small source string.

### Task 3: `runtime.py` and its sessions' verbs

**Files:** Modify `src/lado/runtime.py`; tests unchanged but D11's references.

- [ ] Replace each use of design.md's Context row for `runtime.py`: `recorded_environment`,
  `session_environment`, `on_socket`, `on_its_socket`, `foreign_socket`, `resume_command`
  through `execution.SOCKET_VARIABLE`, `socket`, `using`; `_start_session` →
  `execution.for_session(name).start_host(...)` after the record; `_spawn_worker` →
  `launch`, rollback `kill`; `migration_due`, `session_status`, `stop_session`, `_alive`
  → `alive`; `close_worker` → `kill` (its error line names `backend.socket or
  execution.socket()`); `_deliver` reads the session once and passes it to `_type`
  (`type_text`) and `_window_missing` (`agents`); `check_windows` → `agents`;
  `stop_for_container`, `_kill_for_migration`, `_mark_stopped` → `alive`, `kill_session`,
  `terminal.close_viewers(name)`; `REFUSALS` and the `except`s → `execution.Missing`,
  `ExecutionError`, `NoSocket`.
- [ ] Change the eight test references `runtime.tmux` / `projects.runtime.tmux` to `tmux`
  (import `from lado import tmux` where missing).
- [ ] `make test` green. Commit.

### Task 4: The terminal, logins and the viewers

**Files:** Modify `src/lado/terminal.py`, `src/lado/logins.py`, `src/lado/server/run.py`
(the start's `close_viewers`), `src/lado/uninstall.py`.

- [ ] `terminal.open`: `backend = execution.for_session(session)`, `viewer =
  backend.open_terminal(...)`, `_attach(viewer.argv, viewer.size)`, `Terminal(...,
  backend=backend)`; `follow_window` → `self.backend.terminal_size(self.viewer)`; `close`
  → `self.backend.close_terminal(self.viewer)` unless `keep`; `ended` → `alive` / `agents`;
  `open_login` → `execution.local()` and `host_*`; `close_viewers(session=None)`: with a
  session on `for_session(session)`, with none on `local()` and each distinct socket of
  `state.list_sessions()` not stopped. `_attach`'s environment from `execution.clean_env()`.
- [ ] `logins.py` through the host functions; `end_windows` keeps its name.
- [ ] `uninstall.py`: pane pids per session through `for_session(sess)`; the server's
  teardown through the host functions; names through `execution`.
- [ ] Remove the `xfail` of Task 0's terminal and stop tests; run `uv run pytest -m
  integration -n0 tests/integration/test_session_sockets.py`: they PASS. Add a unit test in
  `tests/test_terminal.py` for `close_viewers(None)` over two recorded sockets (a fake
  `sessions_with` recording `tmux.socket()`), another home's viewer kept.
- [ ] `make test` green. Commit.

### Task 5: The other callers

**Files:** Modify `runs.py`, `cli.py`, `loop.py`, `agent_api.py`, `agent_env.py`,
`providers/base.py`, `self_update.py`, `mcp_server.py`, `server/run.py`, `server/feed.py`,
`server/app.py`.

- [ ] `runs._popup`: `backend = execution.for_session(session)`; env
  `LADO_TMUX_SOCKET` from `backend.socket or execution.socket()`; `backend.popup(...)`;
  `except execution.Unsupported as error: telemetry.record("runs:popup", error,
  session=session)`. Unit test in `tests/test_runs.py`: a session whose `for_session` is
  monkeypatched to a backend without popup opens the gate, the gate is listed open, and
  `errors.jsonl` has one line naming `popup`.
- [ ] `cli.py` (`cmd_attach`, `_attach`: `alive`, `attach_command` on
  `for_session(sess)` inside `on_its_socket`, and the lines' socket), `loop.tmux_gone`
  (`alive`, names), `agent_api` (`execution.using`, `NoSocket`), `agent_env`
  (`execution.without_agent_vars`), `providers/base` (`execution.socket()`),
  `self_update`, `mcp_server`, `server/*` (names, `_tmux_there` → `alive`).
- [ ] Run Task 2's test: PASS. Remove the `xfail` of Task 0's composer and answer tests; run
  them: PASS. `make lint`, `make test` green. Commit.

### Task 6: Docs, measurements, the manual check

- [ ] `docs/design/agents.md` "Where agents run: the execution backend"; `docs/design/modules.md`
  (`execution.py` new, `tmux.py`, `terminal.py`, `logins.py` changed); AGENTS.md's
  `tmux.py` line names `execution.py` (still 200 lines, `tests/test_agents_md.py`);
  BACKLOG's entry removed; CHANGELOG `### Fixed`:
  "**The UI reaches a session started on another tmux socket.** Messages, answers to
  questions and the agent's terminal reach a session whose `LADO_TMUX_SOCKET` differs from
  the UI server's."
- [ ] Integration files changed: `uv run pytest -m integration -n auto
  tests/integration/test_session_sockets.py`; the whole suite by CI (unit, integration,
  UI, smoke).
- [ ] Measure Task 0's two timings on the branch (Linux), alternated with `main`; the
  longest `integration` shard of three CI runs of the pull request against Task 0's.
  Past +20 % / +5 %: find why and tell the human before going on.
- [ ] The pull request's manual check (Linux first, then the Mac) by the epic's standing
  rules: a real session; spawn a worker (ask the supervisor not to finish it); the UI's
  composer; an answer to a question; the terminal; `lado attach`; a popup (a flow gate);
  stop and resume; finish; then a session started with another `LADO_TMUX_SOCKET` than the
  server's: composer, answer, terminal, stop (no viewer left on either socket). Report in
  Markdown to `"${TMPDIR:-/tmp}/lad-438-report-$(date +%s).md"`.
