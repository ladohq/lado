## Context

The code at `c2f065a7` (main after 0.52.0):

- `agent_client.mode()` reads `LADO_AGENT_API` (`inprocess` when unset); nine calls branch
  on it (`hook_event`, `hook_done`, `report_error`, the `mcp_*` calls): `inprocess` imports
  `agent_api` or `telemetry` and answers in the agent's process, `server` sends the call to
  `LADO_AGENT_API_ADDRESS` (`_request`). `_request` raises `NoServer` for a mode other than
  `server` or a missing address; a hook's `_call_hook` logs it to `hooks.log`
  (`_outcome`, "unreachable: ...") and tries the queue, which says "not queued: no queue
  folder" without `LADO_AGENT_API_QUEUE`.
- `mcp_stdio.Front` relays every request to the server in `server` mode (`relay`); in
  `inprocess` mode it answers the handshake and lists from a cache under
  `LADO_HOME/mcp-cache` and loads the SDK in a thread (`InThreadBackend`). `main` asks
  `mcp_refusal` first and exits "LADO server is unreachable" when it ends `Unreachable`.
- `agent_env.agent_api_mode()` (default `server`) feeds `providers/base.agent_api_env`
  (writes `LADO_AGENT_API` and, in `server` mode, the address), `tool_timeout`,
  `agent_env` (the queue folder only in `server` mode), `make_queue_dir`;
  `runtime.recorded_environment` records the mode in the session's record;
  `runtime.passes_in_server` hands a session's passes to the server only when it recorded
  `server` and a tmux socket, else `runtime.start_session` launches `lado loop`
  (`loop.start`) and `loop.ensure` restarts it; `runtime.resume_command` prefixes
  `LADO_AGENT_API=<mode>`; `cli attach` starts a server only for a shell set to `server`;
  `server/run.sessions_needing` counts only server-mode sessions; `doctor.check_server`
  says "INFO" in `inprocess`; `self_update` replays the recorded mode (`_resume_mode`,
  `keeps_modes`, `_server_first`) and prints a mode line in the plan for an update to a
  release before `SERVER_DEFAULT_SINCE` (0.52.0rc1).
- At 0.52.0 (`a3e3230f`) `providers/base.agent_env` writes `LADO_AGENT_API_ADDRESS` and
  `LADO_AGENT_API_QUEUE` only in `server` mode; the hook argv (`hook_argv`:
  `python -m lado.hook_entry <event> --session … --class …`) and the `lado mcp` command are
  the same in both modes. So an in-process agent running new code is told apart by one
  fact: no address in its environment.
- CI: `integration` runs `--agent-api {server: 6 shards, inprocess: 3}` per Python;
  `tests/agent_api_mode.py` adds `--agent-api` and the `agent_api(<mode>, reason=…)`
  marker (about 105 uses), `tests/integration/test_agent_api_modes.py` and
  `tests/test_agent_api_mode.py` test the plugin.

## Goals / Non-Goals

Goals: one way for agents to reach LADO, no mode anywhere in the product; sessions of
either old kind resume with no word about modes; an agent left on old in-process settings
by an outside upgrade fails cleanly with one clear line; CI loses the in-process shards
without the longest shard growing.

Non-goals: where agents' files live, their environment, the server's git (later changes);
any fallback for old agents; Docker.

## Decisions

### D1. One pull request, the whole removal

The mode, the variable, `lado loop`, the cache, the CI dimension, the plugin, the docs and
specs go together (option A of the proposal). A split (option B) only if the added
non-test lines pass ~600; the estimate is well under it: the additions are the old-launch
notice (about 30 lines in `agent_client`), the front's notice answers (about 50 lines in
`mcp_stdio`), the CHANGELOG lines and the docs' rewording; everything else is deletion.
The developer counts them (`git diff --numstat` over non-test paths) and asks the human
through the supervisor before going past 600.

### D2. The old launch is told by a missing address

`_request` with no `LADO_AGENT_API_ADDRESS` raises `OlderLaunch` (a `NoServer`), whose
text is the notice: `this agent was launched by an older LADO that ran it in-process; restart
its session (lado stop, then lado start)` — the developer may polish the words, the
sentence names the cause and the way out. A launch of this LADO always writes the address,
so nothing else ends there. `LADO_AGENT_API` in the agent's environment is not read at
all (an `inprocess` value and an unset one look the same: both lack the address).
Alternative: read `LADO_AGENT_API=inprocess` to tell the case — rejected, it keeps a
reader of the variable the grep forbids, and an agent of a LADO before modes has no
variable but the same missing address.

### D3. The hook's notice is one line per hook event, nothing queued

For `OlderLaunch` `_call_hook` writes exactly `<event> <session>/<agent>: <notice>` to
`hooks.log` (through `_log`, i.e. `lado_home.path()`, the `LADO_HOME` of the agent's
environment — no new path logic) and skips `_queue`; `hook_entry` prints nothing and exits
0 as for any failure. `hook_done` makes no call when there was no answer, so one hook
event gives one line. `report_error` sends nothing without an address (one attempt that
ends `NoServer`, swallowed), so no second line. `bounded_append` keeps `hooks.log` bounded
however many events come.

### D4. The front answers with the notice instead of exiting

`mcp_stdio.main`, before `mcp_refusal`, finds no address: it writes the notice once to
`hooks.log` (`mcp <session>/<agent>: <notice>`) and serves a small notice front on the
claimed stdio: `initialize` answers the client's protocol version, `{"tools": {}}`
capabilities, LADO's server name and the notice as `instructions`; `tools/list`,
`prompts/list`, `resources/list`, `resources/templates/list` answer empty lists; every
`tools/call` answers a result with `isError: true` and the notice as its text; `ping`
answers `{}`; notifications get nothing; any other request a JSON-RPC error `-32601` whose
message is the notice. It ends at the end of input, as the front does. The SDK is not
imported. This is the human's decision ("answers every tool call with a clear error");
exiting at start would show the CLI only a failed server with no reason. The notice front
is a few functions in `mcp_stdio`, not a second `Front`.

### D5. The front relays always

`Front` loses `relay`, the cache (`cache_key`, `read_cache`, `write_cache`,
`_cache_folder`, `CACHE_FILES`, `SERVER_CODE`, `PACKAGES`) and the backend
(`McpBackend`, `McpStream`, `InThreadBackend`): every request goes to the server as in
`server` mode today. An existing `LADO_HOME/mcp-cache` folder on a user's disk is left as
it is (a few small files; `lado uninstall` removes it with the home): no code is added to
clean it.

### D6. The client has no mode

`MODE_VARIABLE`, `INPROCESS`, `MODES`, `mode()` and every in-process branch go;
`agent_client` imports `agent_api`/`telemetry` nowhere. `SERVER` goes too unless a reader
is left (none expected). The module docstring and `mcp_stdio`'s say the server half is
`lado server`'s, always. `test_lazy_imports` keeps proving the client imports none of
LADO's state.

### D7. Launch, record and resume without a mode

- `agent_env.agent_api_mode` goes; `providers/base.agent_api_env` returns the address only
  (it can no longer refuse a launch, so the starters' "a refused LADO_AGENT_API first"
  calls go); `tool_timeout` returns `TOOL_TIMEOUT` always (its None branch and the
  providers' handling of None may simplify, without changing any config written today in
  `server` mode); `agent_env` writes the queue folder always; `make_queue_dir` makes it
  always; `launch_env.SERVER_SETTINGS` loses the name; `agent_env.setting`'s docstring
  loses it.
- `runtime.recorded_environment` records no mode. A record's old `LADO_AGENT_API` key is
  ignored by every reader (none left).
- `runtime.passes_in_server` goes: the server's keeper runs the passes of every running
  session; `start_session` wakes the keeper (no `loop.start`); `loop.ensure` keeps only
  its server branch; `_taken_soon`, `cli ls`'s loop-down text (the server's variant
  only), `server/run.sessions_needing` (every running session) follow. A running session
  that recorded no tmux socket (only one started before LADO recorded it, which a
  `lado update` would have restarted) runs on the server's own socket, as
  `runtime.on_its_socket` already does for it.
- `runtime.resume_command` loses `mode` and the `LADO_AGENT_API=` prefix.
- `cli attach`: `loop.ensure(name, force=True)` alone; the shell-variable branch goes.
- `doctor.check_server`: the `needed` branch is always taken (`server_run.sessions_needing`
  decides FAIL vs INFO); no line about modes.

### D8. `lado update` without modes

`_resume_mode` and `keeps_modes` go, and the resume passes no `LADO_AGENT_API`: the
installed `lado start` gets the updater's environment as it is plus the session's tmux
socket. On this LADO and on a release from `SERVER_DEFAULT_SINCE` on, sessions resume in
`server` mode by that release's default; on an older one (0.51.x) by its own rules — its
default `inprocess`, or whatever the human's shell sets. `_server_first(version)` becomes:
the UI server resumes first when `version` is None or not older than
`SERVER_DEFAULT_SINCE` (as today for server-mode sessions), after the sessions otherwise.
The plan's mode line for an older target goes (Q3a of the human: no line about modes);
`resume_command` without the prefix. The rollback to 0.52.x: the new LADO runs 0.52's
`lado start` with no variable, which defaults to `server` and records it; a session
0.52's own update later resumes reads that record.

### D9. `lado loop` goes; the passes stay

`cli`'s `loop` subcommand and `loop.run`, `loop.start` go, with what only they use
(`interval` handling only if the keeper does not use it, `REPEAT_NOTE`/`LOCK_GRACE` stay
when `_passes` uses them). `loop.passes`, `loop.wait_for_lock`, `LOCK_WAIT`, `running`,
`wait_stopped`, `forget`, `home_gone`, `log`, `lock_path` stay for the server's keeper,
`lado ls` and `lado stop`. The module docstring describes the keeper's thread only.
`lado loop` becomes argparse's "invalid choice" (exit 2), nothing more.

### D10. Tests and CI

- `.github/workflows/ci.yml`: the `agent-api` axis, its excludes and includes go;
  `shard: [1..6]`, `shards: 6`; the job's name `integration (<python>, <shard>)`; the
  junit artifact keeps its name `junit-integration-<python>-server-<shard>` so the test
  audit's series over weeks continues (docs/research/test-audit.md reads them by name).
  `tests/test_ci_workflow.py` follows.
- `Makefile`: `AGENT_API` and its comment go.
- `tests/agent_api_mode.py`, `tests/test_agent_api_mode.py`,
  `tests/integration/test_agent_api_modes.py` are removed; `tests/conftest.py` stops
  loading the plugin and its marker registration; `tests/integration/conftest.py` always
  gives each test its server (no mode check); `agent_api("server", …)` pins are removed;
  tests pinned `inprocess` are removed when they test the in-process path, or rewritten
  when they test a rule that holds in server mode too (docs/testing.md, "When to add,
  merge or remove a test"); unit tests of `mode()`, the cache, `_resume_mode`, the
  mode's record and `lado loop` are removed or turned to the new rule.
- `tests/integration/test_mcp_tool_calls.py::test_no_tmux_is_told_as_its_reason`, red in
  the in-process shard on Python 3.10 on the epic's docs pull request, goes with its
  in-process variant if it is one; its server variant stays green.

### D11. The tests of the new rules, by layer

| Rule | Layer | Test |
|---|---|---|
| Hooks of an old in-process launch: one line, exit 0, no output, nothing queued | integration | an agent of a running session, its hook run with the launch env minus `LADO_AGENT_API_ADDRESS`/`LADO_AGENT_API_QUEUE` plus `LADO_AGENT_API=inprocess`: exit 0, empty stdout, `hooks.log` gains exactly the notice line, no queue folder entry, no traceback; then `lado stop`/`lado start` and a message and a tool call reach the agent |
| A new front of that launch answers with the notice | integration | `lado mcp` under the same env: `initialize` has the notice, `tools/list` empty, a `tools/call` `isError` with the notice, the process lives to end of input, `hooks.log` has the line once |
| `OlderLaunch` and its line, `report_error` silent | unit | `tests/test_agent_client.py` |
| A session recorded `inprocess`, and one with no mode, resume through `lado update`'s path with nothing printed about modes | unit + integration | `tests/test_self_update.py` (the plan's text and the resume's env carry no mode); `tests/integration/test_update_process.py` (both records resume, the server's keeper takes their passes) |
| `LADO_AGENT_API=inprocess` in LADO's environment changes nothing, prints nothing | integration | `lado start` with it set: no warning, agents in server mode (the launch env has the address) |
| `lado loop` is unknown | unit | `tests/test_cli.py` |
| No leftover word | unit | a grep test (or the existing docs tests) over `src/`, `tests/`, `.github/`, `docs/` minus history, `openspec/specs/` for `inprocess`, `\bLADO_AGENT_API\b`, `InThreadBackend`, `--agent-api`, `lado loop`; the developer may keep it as a one-off check in the build report instead if a lasting test would only freeze a word list — the reviewer decides |

Regression: `make test`, the changed integration files, then CI's full integration run.

### D12. CI time

The developer records the longest `integration` shard of three CI runs of the pull
request and of three runs of `main` the same day (rerun `main`'s workflow by
`gh workflow run` or take the day's pushes), the medians in the pull request; past `main`
+ 5 % the cause is found before the merge and the human told.

### D13. No experiment before the build

The design rests on two facts read from 0.52.0's code (the address and the queue are
written only in `server` mode; the hook and MCP argv are the same in both modes), not on
an assumption about an OS or a CLI. The manual check on Linux and the Mac (the pull
request's checklist, below) exercises them end to end.

### D14. The manual check

The pull request carries the checklist from its first push, for two runners — a checker
agent on `lado-check` (Linux) first, then a fresh Claude Code session on the human's Mac,
the checklist fixed from the Linux run — each writing a Markdown report to a temporary
file and printing its path. It gives: the branch and the folder; `env | grep LADO_` and
`unset` of leftovers; building the wheel under a version above 0.52.0 (e.g.
`0.53.0.dev0`), writing a local release index naming it and 0.52.0
(`LADO_UPDATE_INDEX`, docs/testing.md), and `UV_FIND_LINKS`/`PIP_FIND_LINKS` to the
wheel's folder; then the steps of the brief: install 0.52.0, start a session with
`LADO_AGENT_API=inprocess`, `lado update` to the branch's build, the session resumes and
its agents answer (a message delivered, a tool call answered),
`LADO_AGENT_API=inprocess lado start` of a new session works with no warning, `lado loop`
is unknown, `lado update 0.52.0` back works and the session resumes; separately,
`uv tool install` of the branch over a running 0.52.0 session started with
`LADO_AGENT_API=inprocess`: hooks exit cleanly, a newly started `lado mcp` answers with the
notice, nothing crashes, the `hooks.log` line is there; after a restart the agents work.
No global destructive command; the human's checkout is never switched.

## Risks / Trade-offs

- A running in-process session after an outside upgrade keeps its old `lado loop` process
  (old code in memory) holding the session's lock; the server's keeper retries until the
  lock frees (as today when a probe holds it). The loop may die on a lazily imported new
  module; the keeper then takes the passes. The session must restart anyway (D3).
- An agent of 0.51.x or earlier left running by an outside upgrade: same missing address,
  same notice.
- After a rollback to 0.52.x of a session started by this LADO, 0.52's `lado ls` and
  passes read no mode in the record until the session's next 0.52 start; the rollback's
  own resume is that start (D8), so no gap remains.

## Version

Minor: a CLI command (`lado loop`) and a mode removed → 0.53.0, under
`## 0.53.0 (unreleased)`.
