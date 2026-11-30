## Context

`lado mcp` is `python -m lado.mcp_stdio` (`interpreter.run_module`, written into each
provider's config by `providers.base.mcp_server`; `lado mcp` through `lado.cli` runs the
same `main`). Today `mcp_stdio.main`:

1. reads `LADO_SESSION`, `LADO_AGENT`, `LADO_INSTANCE`;
2. `agent_token.refusal("mcp", os.environ, session, agent, instance)`: a refusal is
   `SystemExit("lado mcp: the agent's token is refused: <why>")`, before anything is
   answered or stdio is claimed;
3. `claim_stdio()`, then `Front(...).run()`.

`Front.run` starts the reader thread (`_read`: `_prepare`, then the client's lines), loads
`lado.mcp_server` in the main thread (`load`, the SDK's import, the slow part), then under
`self._lock`:

- builds the server with the launch's instance, or `""` when the front has already recorded
  `mcp_ready` (`build(session, agent, "" if self._ready else self._instance)`);
- sets `_up`, queues the backlog and the `CHECK` requests;

and then starts the feed thread (queue → pipe into the SDK) and the writer thread (pipe
from the SDK → `_passes` → the client), runs `mcp_server.serve` in the main thread, and
joins the writer. The front's two reads of state:

- `_prepare` calls `state.get_agent` (a `SchemaError` is no row), then `cache_key(tool_set(me))`
  and `read_cache`; an exception there is journaled `mcp:cache` and means no cache this
  time;
- `_record_ready`, under the lock at the first cached `tools/list`, calls
  `state.add_event(session, agent, MCP_READY, instance)` (a `SchemaError` records nothing).

`_cache_folder()` is `state.home() / "mcp-cache"`. `lado.mcp_stdio` imports `state` and
`agent_token` (which imports `state`) at its top. Import times measured on the run's
container, medians of 9–11 fresh processes: `lado.state` + `lado.agent_token` 26–35 ms,
`lado.agent_api` 60 ms (its top imports `hooks` and `providers`), `lado.agent_client` 10 ms;
`lado.state` + `agent_token` + `telemetry` + `agent_client` 27 ms.

`tests/test_mcp_stdio.py` builds `Front(session, agent, instance, wire_in, wire_out,
load=…, die=…)` with a `load` that returns the `mcp_server` module, calls
`mcp_stdio.tool_set`, `read_cache(key)`, `write_cache(key, entry)`, and runs `main` with
`claim_stdio` and `Front.run` replaced. The suite stays unchanged, so these names and
signatures stay.

## Decisions

- D1. The calls of the seam, in `agent_client` (no LADO state, as for the hook):

  ```python
  @dataclass(frozen=True)
  class McpCall:
      session: str
      agent: str
      instance: str  # LADO_INSTANCE, "" when unset


  class Refused(Exception):
      """The server half refused the agent token; its text is the fixed reason."""


  def mcp_refusal(token: str | None, call: McpCall) -> str | None: ...
  def mcp_tool_set(token: str | None, call: McpCall) -> str: ...  # raises Refused
  def mcp_ready(token: str | None, call: McpCall) -> None: ...
  ```

  Each is a lazy `from lado import agent_api` and the same call there, as `hook_event` and
  `hook_done` are. The names say they belong to `lado mcp`, next to the hook's two.
- D2. The server half, in `agent_api`:
  - `mcp_refusal`: `agent_token.refusal("mcp", {TOKEN_VARIABLE: token} if token else {},
    session, agent, instance)`.
  - `mcp_tool_set`: the same check, and a refusal raises `agent_client.Refused(why)`; then
    `state.get_agent` (a `SchemaError` is `None`) and `mcp_stdio.tool_set(me)`.
  - `mcp_ready`: nothing without an instance; the check, and a refusal returns; then
    `state.add_event(..., MCP_READY, instance)`, a `SchemaError` passing.

  The logging of a refusal (the `hooks.log` line, the `mcp:token` journal, the
  no-token line once per launch) is `agent_token.refusal`'s, unchanged. Each call checks
  the token, because a call of the server half trusts no caller (as `hook_done` does). This
  costs one HMAC and a key file read per call; three calls per launch.
- D3. Where the token is checked.
  - `main` asks `agent_client.mcp_refusal` before `claim_stdio`, and raises the same
    `SystemExit` text as today.
  - `_prepare` and `_record_ready` pass the same token.
  - The in-thread backend does not check it again: it runs in the process whose start
    checked it, and its `build` reads state for the identity of that same check. A remote
    backend will check the token it is opened with; that belongs to the transport.
  - A refusal in a later call (only a key file lost under a running agent) goes as an
    error goes today: `mcp_tool_set` raises, `_prepare` journals it `mcp:cache` and goes on
    without the cache; `mcp_ready` records nothing.
- D4. The backend interface, in `mcp_stdio`:

  ```python
  @dataclass(frozen=True)
  class McpStream:
      send_line: Callable[[bytes | None], None]  # a line to the backend; None ends its input
      recv_line: Callable[[], bytes]  # its next line; b"" at its end
      run: Callable[[], None]  # serve until the input ends; raises its error


  class McpBackend(Protocol):
      def load(self) -> None: ...  # the slow part, outside the front's lock
      def open(self, token: str | None, call: McpCall, record_ready: bool) -> McpStream: ...
  ```

  - `open` is called under the front's lock, as `build` is today. `record_ready` is
    `not self._ready`, so `mcp_ready` stays recorded once, by the front or by the SDK.
  - `load` is separate because the front must not hold its lock during the SDK's import
    (the reader answers from the cache meanwhile). The brief's `open(token) -> (send_line,
    recv_line)` grows `run` because the in-thread SDK serves in the calling thread, and
    `run` keeps today's thread layout and the error path (an SDK failure raised from
    `Front.run`, `lado mcp` ending with its traceback).
  - `InThreadBackend(load)`:
    - `load()` calls `load` and keeps the module;
    - `open` calls `module.build(session, agent, instance if record_ready else "")`, makes
      the two pipes, and gives `send_line` (`_write_all` to the pipe; `None` closes it),
      `recv_line` (`readline` of the pipe) and `run` (`module.serve(built, …)`).
  - `Front.__init__` gains `token: str | None = None` and `backend: McpBackend | None = None`
    (default `InThreadBackend(load)`), keyword-only after `die`. `load=` stays, so the
    suite's fronts run unchanged.
  - `Front.run`: reader thread; `backend.load()`; under the lock `stream =
    backend.open(...)`, `_up`, backlog, `CHECK`s; the feed thread sends the queue by
    `stream.send_line`; the writer thread reads `stream.recv_line` until `b""`; the main
    thread `stream.run()`, then joins the writer. These are today's threads in today's
    order.
- D5. `LADO_HOME` without `lado.state`. A new leaf module `lado_home.py` with `path()`:
  `Path(os.environ.get("LADO_HOME") or Path.home() / ".lado")`, the standard library only.
  - `state.home_path` returns it, the one rule of where `LADO_HOME` is.
  - `mcp_stdio._cache_folder()` is `lado_home.path() / "mcp-cache"`, so `read_cache(key)`
    and `write_cache(key, entry)` keep their signatures.
  - The front no longer makes `LADO_HOME` (`state.home()` did). Before the front reads or
    writes the cache, `main`'s token check has run through `agent_api` (`agent_token`,
    `state.home()`), so the folder exists as before, at 700.
  - Options weighed:
    - the server half giving the folder in `mcp_tool_set`'s answer: it changes the
      cache functions' signatures and the suite;
    - a lazy `import lado.state` in `_cache_folder`: the front would load state again,
      what the task removes;
    - a copy of the rule in `agent_client`: two sources.
- D6. `agent_api`'s imports.
  - `hooks` and `providers` move from its top into `hook_event`, `hook_done`, `_failed` and
    `_mark_printed`, as `from lado import hooks, providers`.
  - Its top keeps `agent_client`, `agent_token`, `state`, `telemetry`, and `mcp_stdio` for
    `tool_set`. `mcp_stdio` is light after this change and imports no `agent_api`, so
    there is no cycle.
  - So `main`'s first call costs what today's top imports cost (27 ms against 26–35 ms)
    instead of 60 ms, which would break the 30 ms rule of AC-6. A hook loads both modules
    anyway; its time does not change.
  - Monkeypatches of `hooks.*` in tests still hold: the functions look the module up at
    call time.
- D7. What stays in `mcp_stdio`:
  - `tool_set(me)` (pure; its annotation through `TYPE_CHECKING`), `instructions`,
    `SUPERVISOR`, the cache and its key, `claim_stdio`;
  - the lazy `telemetry` of `_guarded` and `_journal`.

  `mcp_server` keeps calling `mcp_stdio.tool_set` and `mcp_stdio.instructions`.
- D8. Compatibility of an update in place.
  - An `lado mcp` started by the previous release keeps its loaded modules. Only within
    its first second may it import this version's `lado.mcp_server` (the SDK's load).
  - So `mcp_server.build(session, agent, instance="")`, `mcp_server.serve(server, stdin,
    stdout)`, `mcp_stdio.tool_set` and `mcp_stdio.instructions` keep their names and
    signatures.
  - The other way: this version's process imports `agent_client` and `agent_api` in `main`,
    before any install could replace them.
  - The provider configs are unchanged (`base.mcp_server`), so the way back needs no stop.
    The documents and the checklist still give the usual order: `lado stop`, the install,
    `lado start`.
- D9. The journal stays local. `_guarded` (`mcp:stdio`) and `_journal` (`mcp:cache`) import
  `lado.telemetry`, which loads `lado.state`, only on an error, in the front's process.
  - A journal call through the server half would need a decision this task does not have:
    what a client may write to LADO's journal once it is out of process.
  - The hook's client hands its failure to `hook_done` today; the front has no such call.
  - The transport decides it.
- D10. Time. The probe of the change `mcp-server-fast-start`
  (docs/superpowers/specs/2026-11-23-mcp-server-fast-start-design.md) runs 20 times on a
  warm cache:
  - `Popen` of `interpreter.run_module("lado.mcp_stdio")` with a valid token, `initialize`,
    `tools/list`; the median from start to the `tools/list` answer;
  - on main (bf4d0bd1 or the target's head) and on the branch, in the same `LADO_HOME`.

  Both medians go into the pull request. More than 30 ms slower is a stop and a question
  to the human.
- D11. Tests at the lowest layer that can catch the bug:
  - **unit:**
    - the imports (`tests/test_lazy_imports.py`);
    - the three calls, the token before any read (a spy on `state.get_agent` and
      `state.add_event`), the front's use of the calls (replaced by recorders), and the
      backend seam with a fake backend (`tests/test_mcp_halves.py`);
  - **integration**, with the fake agent and a real `lado mcp`
    (`tests/integration/test_mcp_start.py`):
    - an agent whose config is the previous release's lists and calls tools, with a token
      and without one;
    - the existing integration files stay unchanged;
  - **smoke and live:** the real CLIs list and call the tools, unchanged tests;
  - **manual:** the real old process under a new install (the checklist's first part). A
    test that installs an older release from PyPI is left out: the network and a release
    in the suite.
- D12. Size. The code diff without tests and documents is about 160 lines:
  - `mcp_stdio` about 70 (the backend 45, the front 15, `main` 10);
  - `agent_client` about 35, `agent_api` about 40, `lado_home` 10, `state` 2.

  Over 300 is a stop and a question.
- D13. Version. A patch: no schema change, no MCP tool, option or CLI change. No CHANGELOG
  line.
