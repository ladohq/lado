Task: LAD-382

## Why

Group 4 of the flake review after epic LAD-349, the most frequent smoke flake: about eight
failures in two weeks (Kilo 6, OpenCode 2) of the two `dispose` tests of
`tests/smoke/test_hook_waits.py`, each passing on a rerun of its job. The human's rule for this
task is diagnostics first: the next failure must say its cause, so that "the CLI exits slowly"
(then a deadline grounded in data) reads apart from "the plugin's `dispose` is skipped" (then a
product defect, proposed as a task of its own). No blind longer timeouts or retries.

The three failures whose logs are still kept, read for this design:

### OpenCode, `/exit`: the command never reached the CLI

Run 48037986008, job `smoke ubuntu-latest opencode` (2026-12-08),
`test_a_cli_of_lado_s_plugin_runs_its_dispose_at_its_own_exit[opencode]`: "timed out after 10s
waiting for the plugin's dispose", no `dispose` start mark. The window's capture at the timeout
shows `/exit` still in OpenCode's input with its command list open (`/exit  Exit the app`): the
text was pasted, the Enter that `tmux.send_text` sends 50 ms later did not submit it, and the CLI
never began to exit. Cause: the way the test types the command, not the CLI's exit and not the
plugin. The test cannot tell this today: it waits only for LADO's record, never for the CLI's
process.

### Kilo, killed tmux server: no `dispose` within 10 s, cause unknown

Run 48403034861, job `smoke ubuntu-latest kilo` (2026-12-09),
`test_a_cli_of_lado_s_plugin_starts_its_dispose_when_its_tmux_server_is_killed[kilo]`: no
`dispose` start mark within 10 s of `tmux kill-server`; the window is gone with the server. What
the test does not record: when Kilo's process ended, and whether the plugin's `dispose` was
called at all. The wrapped hook marks its start only once its own Python process runs; a hook the
plugin spawns as Kilo dies may be killed before it writes, so "no start mark" covers both "never
called" and "called, its hook died". The passing runs saw `dispose` start 0.0 to 0.6 s after the
kill (docs/design/agents.md, row `dispose`).

### Kilo, `/exit`: an error at teardown, the test itself passed

Run 49290111138, job `smoke ubuntu-latest kilo` (2026-12-14),
`test_a_cli_of_lado_s_plugin_runs_its_dispose_at_its_own_exit[kilo]`: `dispose` started 0.3 s
after `/exit` and LADO recorded "its CLI exited"; then the fixture `slow_hooks` called
`tmux.kill_server()` and got `TmuxError: server exited unexpectedly`. Kilo's exit closed the last
window, so the server was ending by itself (`exit-empty`), and tmux answers a command that reaches
a server in its exit so. `tmux.kill_server` treats "no server running" as done but not this
message, though `tmux._run` already reads it as "the server was ending" (`SERVER_ENDED`). Cause:
a small defect in `tmux.kill_server`, which `lado uninstall` uses too.

What a skipped `dispose` costs the product: little. LADO knows an agent's end from its window as
well (`openspec/specs/agent-api`, "The protocol leans on no fact of a CLI nobody checked",
scenario "No session end hook"), so a skipped `dispose` delays nothing a user sees by more than
one pass of the session's loop. A skip is still worth knowing, as the row `dispose` of the hook
table states what each CLI does.

### Options weighed

- A (taken): record each step of the agent's end in the test — the CLI's processes, the plugin's
  own `dispose` call (through a test-only wrapper around the real plugin), the hook's start, LADO's
  record — and keep watching past the deadline for a while so a late `dispose` is seen and
  timed; the test still fails at its deadline, and its message names the step that did not come.
  Fix only the two causes already shown: the lost Enter and `kill_server`. Long-term cost: a
  wrapper plugin and a process watcher in one smoke file; nothing in the product.
- B: a trace option in the product plugin (`opencode_plugin.js` writing marks to a file named in
  its options). It records the same, but adds a field no kit uses and a file write to every
  agent's exit. Long-term cost: a product option kept for one test.
- C: raise `DISPOSE_WAIT` or rerun the test. Hides the lost Enter (the CLI never exits, any wait
  fails) and would hide a real skip. Forbidden by the task and by `.lado/sdlc.md`.

## What Changes

- The two `dispose` tests record, from the agent's idle on: the CLI's processes (the pane's
  process and its descendants) and when each ended; when the plugin's `dispose` was called and
  when it returned (marks written by a wrapper plugin, synchronously, so they survive the CLI's
  death); the hook's start and end marks as now; LADO's `ended` record.
- At the deadline (`DISPOSE_WAIT`, 10 s, unchanged) a test that has not seen what it waits for
  keeps observing up to 20 s more, then fails with one verdict naming the first missing step:
  the CLI still runs (and, at `/exit`, whether its input still holds the unsent command); the CLI
  ended at X s and `dispose` was never called; `dispose` was called at X s and its hook never
  started; the hook ran and LADO was not told; or everything came, late, at X s ("slow exit").
  The timings print with it.
- Every run, green or red, records the same timings as a property of the test in a JUnit report
  that `scripts/smoke_ci.py run` writes into the cell's uploaded folder, so passing runs give the
  data a deadline needs.
- At `/exit`: when the CLI still runs 3 s after the Enter and its window still shows the unsent
  `/exit` in the input, the test presses Enter once more and says so in its output and in the
  recorded timings (the human's choice over diagnostics only).
- `tmux.kill_server` treats tmux's "server exited unexpectedly" as a server already gone, like
  "no server running". This ends the teardown error and the same rare error of `lado uninstall`.
- docs/design/agents.md (row `dispose`) and docs/testing.md (the hook waits' paragraph) say what
  the tests now record and what the three failures showed.
- CHANGELOG.md, under 0.52.0 (unreleased), Fixed: `lado uninstall` no longer fails when LADO's
  tmux server is ending by itself at that moment. Patch-level: no feature, MCP tool, CLI or
  schema change.

## Scope

- `tests/smoke/test_hook_waits.py` (the two `dispose` tests, their helper `ended_by`, the
  fixture `slow_hooks`), a wrapper plugin for the smoke written by the test, `scripts/smoke_ci.py`
  (the JUnit report of `run`), `tests/test_smoke_ci.py`, `src/lado/tmux.py` (`kill_server`),
  `tests/test_tmux.py`, docs/design/agents.md, docs/testing.md, CHANGELOG.md, and BACKLOG.md for
  findings on the way.

## Out of scope

- Any change to `src/lado/providers/opencode_plugin.js`: the plugin's `dispose` is not shown
  faulty; the marks come from a wrapper in the test (Option B rejected above).
- A fix for a skipped `dispose`, if the new verdicts show one: it becomes a task of its own,
  proposed to the human with the evidence, since LADO already learns the end from the window.
- Changing `DISPOSE_WAIT` without data: only when the timings of this pull request's smoke runs
  show `dispose` starting past 10 s in a passing pattern (the CLI ends late, `dispose` follows),
  and then to the largest seen plus a stated margin; otherwise it stays 10 s.
- `tmux.send_text`'s 50 ms before Enter for the product's own typing: LADO's delivery confirms a
  message by the CLI's `chat.message` and types again when unconfirmed, so a lost Enter there is
  already handled; changing the pause touches every provider.
- The other flake groups of the review (LAD-416, LAD-413, LAD-384, LAD-391, the reliable waits of
  LAD-401): own tasks, other causes.

## Acceptance criteria

- AC-1: each of the two `dispose` tests records the CLI's processes and when they ended, the
  plugin's `dispose` call and return, the hook's marks and LADO's record, and prints them on
  failure.
- AC-2: a failure names exactly one verdict of: the CLI still runs (with the unsent command at
  `/exit` said); the CLI ended, `dispose` never called; `dispose` called, hook never started; hook
  ran, LADO not told (`/exit` test only); everything came late at X s. Each verdict is seen once
  with a probe (a temporary edit: no `/exit` sent; a wrapper whose `dispose` does nothing; one that
  skips the hook; a hook that sleeps past the deadline) and quoted in the build report.
- AC-3: the test still fails at `DISPOSE_WAIT` when its awaited step has not come; the extra
  observation only times what comes after, and the whole test stays within its current bound plus
  20 s.
- AC-4: a passing run records the timings in the JUnit report of `scripts/smoke_ci.py run`, in the
  cell's uploaded folder; `tests/test_smoke_ci.py` covers the new argument.
- AC-5: at `/exit`, a second Enter goes only when the CLI still runs and its window shows the
  unsent `/exit` 3 s after the first, at most once, and is named in the output and the timings.
- AC-6: `tmux.kill_server` returns quietly on "server exited unexpectedly" and still raises any
  other error; unit tests in `tests/test_tmux.py` for both.
- AC-7: the kilo and opencode smoke cells on ubuntu run green at least five times on the pull
  request (reruns of the jobs), and the build report gives the spread of the recorded timings per
  CLI and per test, and what it says for `DISPOSE_WAIT`.
- AC-8: `make lint`, `make test` and CI (`ci-ok`, the smoke included) are green; docs and
  CHANGELOG.md as in What Changes.

## Impact

- One smoke test file and its CI script, `tmux.kill_server`, docs, CHANGELOG.md. No delta
  (`skip_specs` in `.openspec.yaml`): no rule of a living spec changes; archived with
  `--skip-specs`.
- Tracker: LAD-382 is this change's task; its pull request moves it to review.
