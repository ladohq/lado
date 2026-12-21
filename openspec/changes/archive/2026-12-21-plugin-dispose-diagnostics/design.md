## Context

The two `dispose` tests of `tests/smoke/test_hook_waits.py` (`ended_by` and its two callers) wait
10 s (`DISPOSE_WAIT`) for LADO's `ended` record or the `dispose` hook's start mark, and print the
start marks and LADO's events. They do not watch the CLI's process, cannot see the plugin's own
`dispose` call, and stop looking at the deadline. The proposal gives the three failures read.

## Decisions

### D1. The plugin's marks come from a wrapper written by the test

The test writes a small ES module into its `tmp_path` that imports `LadoPlugin` from the real
`opencode_plugin.js` (by its file URL), calls it with the same arguments, and returns its handlers
with `dispose` wrapped: `appendFileSync(<marks file>, "dispose-called <time>\n")` before awaiting
the real one, `dispose-returned <time>` after; and `plugin-init <time>` when the wrapper's factory
runs. The marks file and the real plugin's URL are written into the module's text, so the agent's
environment and the plugin's options stay as the product makes them. The test points
`OpenCodeFamily.plugin` at the wrapper with `monkeypatch` (the config entry is
`self.plugin.as_uri()`, `opencode_family.py:381`), as `slow_hooks` already patches
`base.hook_argv`. `appendFileSync` is synchronous: a mark written before the CLI dies is on disk.
Why not a trace option in the product plugin: a field no kit uses (AGENTS.md, Only what is used).
Times are `Date.now() / 1000`, the same clock as `slow_hook.py`'s `time.time()` marks.

### D2. The CLI's processes are watched from the agent's idle on

Once `family_session` returns (the agent idle), the test takes the pane's pid
(`#{pane_pid}`, as the Claude Code SessionEnd test does) and its descendants (`ps -o pid=,ppid=`
of the user, walked from the pane's pid), and a thread polls them every 50 ms (`real_clis.alive`)
for at most the whole observation (D3), recording when the pane's process ended and when the last
of them did. Descendants include the CLI's own workers and the MCP server; hooks spawned later are
not in the set (they are the hook marks' business).

### D3. The deadline stays; observation goes on after it

`DISPOSE_WAIT` stays 10 s and stays the test's verdict: when the awaited step has not come by
then, the test fails. Before failing it keeps observing up to `LATE_WAIT` = 20 s more, until
LADO's record (the `/exit` test) or the hook's start (the kill test) comes or the time is up, so
the message can say "came late, at X s" instead of only "not within 10 s". 20 s: twice the
deadline, and still far below the CLI's own patience for an exit, and well within the smoke
cell's time. A test that passes waits nothing extra.

### D4. One verdict per failure, the first missing step

The steps, in order: the CLI's pane process ended; the plugin's `dispose` was called; the hook
started (its start mark); the hook ended (its end mark); LADO's `ended` record (the `/exit` test
only, as the kill test does not ask for it: its docstring says why). The failure message names the
first step that never came within deadline plus `LATE_WAIT`, or, when all came but late, "slow:
<step> at X s". At `/exit`, "the CLI still runs" adds whether the window's capture still shows
`/exit` in the input. The full timings (each step's seconds after the end, or "never") follow on
the next lines, with the hook marks and LADO's events as now.

### D5. Timings of every run go to a JUnit report

Each `dispose` test calls `record_property("dispose_timings", <one JSON object>)` whether it
passes or fails (in `finally`). `scripts/smoke_ci.py run` adds `--junitxml <out>/smoke-<provider>.xml`
to its pytest command; the cell's folder is uploaded already (`ci.yml`, `smoke-<os>-<provider>`,
kept 5 days). So passing runs give the spread a deadline must be grounded in. `live` and
`container` cells are unchanged.

### D6. A second Enter only on the seen cause (the human's choice)

At `/exit`, 3 s after the Enter, if the pane's process still runs and the window's capture still
shows `/exit` on the input line, the test sends Enter once more (`tmux send-keys ... Enter`), at
most once, prints "second Enter: /exit was still unsent after 3 s" and records it in the timings
(`second_enter: true`). The verdict's clock still counts from the first Enter. The human chose this
over diagnostics only: a repeat on a cause seen in the window, counted in the logs, is not a blind
retry. D4's verdict "the CLI still runs, `/exit` unsent" stays for a CLI that ignores both.

### D7. `tmux.kill_server` reads "server exited unexpectedly" as gone

`kill_server`'s promise is "one that ended already is fine"; a server in its exit is the same
case, and `tmux._run` already reads `SERVER_ENDED` as "the server was ending". `kill_server` adds
`str(error) == SERVER_ENDED` to the messages it lets pass. No retry: the server is going. Unit
tests: that message returns quietly, another `TmuxError` still raises.

### D8. What decides `DISPOSE_WAIT` afterwards

The build reruns the kilo and opencode cells on ubuntu at least five times on the pull request and
reports, per CLI and test, the spread of the pane process's end, the `dispose` call and the hook's
start. `DISPOSE_WAIT` changes in this pull request only when a run shows the "slow" verdict, and
then to the largest seen plus 50 %; any other verdict changes nothing here. A "never called"
verdict becomes a proposed task (LAD-57's way: `ask_human`, created only on "yes, create").

## Risks

- The wrapper's `import` of the real plugin by file URL must work in both CLIs' plugin loaders
  (Bun in Kilo and OpenCode). The smoke shows it at once: the plugin's hooks would not run and
  every family test would fail; then the fallback is the wrapper importing by a path relative to
  itself, copied next to a copy of the plugin in `tmp_path`.
- The process tree under Kilo may be re-parented on exit (a worker reparented to init): the
  thread watches the pids it took at the start, so a reparented pid is still watched.

## Version

Patch (fixes and tests; no feature, MCP tool, CLI change or schema migration).
