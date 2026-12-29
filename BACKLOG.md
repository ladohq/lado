# Backlog

LADO's tasks live in the task tracker (Yougile, board LADO). This file keeps only small
findings: a minor bug, a flake or a rough edge found on the way that is too small or too
early for a task of its own. Anything a user hits in normal work, every feature and every
P0 or P1 goes to the tracker as a task, not here; an entry that grows into one moves to the
tracker and leaves this file. An entry is deleted in the pull request that fixes it.
Entries sit in tiers, by rank within each: P1 next, P2 when convenient, P3 maybe never
(candidates for removal); a new entry goes into its tier with a `Size:` and `Why here:`
line under its title. Related entries are grouped: a group's `##` title names what joins
them and sits in its highest member's tier, each member is a `###` with its own rank in
brackets; a new entry that belongs to a group goes into it.

# P1: next

# P2: when convenient

## `lado stop` fails in `terminal.close_viewers` with sessions left on the socket

Size: S. Why here: seen once in a measurement script, cause not looked into; the session is
marked stopped first, but the command ends on a traceback and journals `cli:stop`.

In LADO's container (tmux 3.3a), five fake-agent sessions on one socket,
stopped one after the other with `lado stop c<n>` on main (0892663e): the first stop went
through, the other four failed with `ValueError: not enough values to unpack (expected 4,
got 1)` at `for name, viewer, of_home, of_session in tmux.sessions_with(VIEWER, HOME,
SESSION)` (`terminal.py`), so a `list-sessions -F` line came back with no tab-separated
fields. Wanted: find which line (a tmux that prints the tab otherwise, or another line of
its output) and make `sessions_with` or its caller robust to it, with a test.
Found: 2026-12-18, hotfix/lad-400-idle-server-cpu.

## A session the supervisor starts gets no model of its caller

Size: S. Why here: a session of the default model is the human's usual case; it shows when the
CLI's own default is a model without tools.

`start_session` gives the new session the caller's kits, provider, permission mode and
without, but no model (`runtime.start_approved_session` passes none): its
supervisor starts on its CLI's default. Checked by hand on the branch: a Kilo session on
`openrouter/anthropic/claude-haiku-5.5` started one whose Kilo supervisor ran on Kilo's own
default, an image model without tools ("No endpoints found that support tool use"), and it
never read its brief; with `lado model default kilo <model>` set first it worked.
Wanted: the new session takes the caller's model (its start model), or the human picks one
at the approval.
Found: 2026-12-11, feature/lad-395-start-session-on-server (the manual check).

## Tests time out when the machine is loaded

Why grouped: each is a test whose wait or time bound is too short, so it fails only under parallel load

### Flaky integration test: the UI's start says at once that its server exited (P2)

Size: XS. Why here: a bound on wall time that a loaded machine crosses.

`tests/integration/test_server_process.py::test_ui_says_at_once_when_the_server_it_started_exits`
failed once in `make check` on feature/flows-list (`assert 10.22 < 15.0 / 2`, the time
`lado ui` took to report the exit, against `server_run.READY_TIMEOUT / 2`); run alone it
passed 3 of 3 (0.7–5.2 s). Again in the review of feature/kit-manifest-v2 (`assert
9.038402291946113 < (15.0 / 2)`; alone 0.79 s). Under the full parallel run the machine is
slow enough to cross the bound. The bound is not needed: the test already checks for
`port ... is busy` in stderr, which `server_run.wait_ready` prints only when the server
exited, never on its timeout.
Wanted: drop the time bound, or compare with the full READY_TIMEOUT.
Found: 2026-10-04, feature/flows-list (implement, make check); review of
feature/kit-manifest-v2.

### Flaky unit tests: three Agent API socket tests hold a loaded runner to a second (P2)

Size: S. Why here: seen only under a deliberate load (`-n 32` on 16 CPUs, 32 busy loops), 1 of
10 runs of the file each; not yet in CI.

In `tests/test_agent_socket.py`:
- `test_a_quick_long_call_answers_its_result_with_no_operation`: `assert 1.71 < 1`, a round
  trip of `finish_worker` held to 1 s. Wanted: check that the answer is the result, not an
  operation's id (what the test is for), and bound the time by `agent_client.LONG_ANSWER_WITHIN`.
- `test_a_call_that_changes_nothing_keeps_nothing_and_is_made_again`: the repeated
  `list_agents` must equal the first, but `status_for_seconds` went from 0 to 1 between them.
  Wanted: compare the answers without the fields that count time.
- `test_the_dating_of_a_queued_turn_start_read_by_a_live_turn_end[just over]`: `found_late`
  False: on a loaded machine the turn end, 0.5 s older than the start, was not taken as late.
  Cause not looked into. Wanted: find which clock the load shifts (the batch's read, or the
  live request's age) and make the boundary independent of it.
Found: 2026-12-21, fix/lad-401-reliable-test-waits (build of LAD-401, the reproduction of
LAD-396).

### Flaky integration test: a message typed into a loaded agent runs out of attempts (P2)

Size: S. Why here: seen only under a deliberate load (32 busy loops on 16 CPUs, load average
about 65), 1 of 20 runs; not yet in CI.

`tests/integration/test_agents.py::test_a_message_sent_while_the_supervisor_starts_is_delivered`,
in the old in-process mode of the time: the supervisor's session start typed the queued message in, but no
prompt-submit hook confirmed it within the first retry delay (`RETRY_DELAYS = "2,0.5,0.5"`
in `tests/integration/conftest.py`), so LADO typed it three more times, told the human
"message #1 to supervisor not delivered" twice, and the test timed out at its delivery wait
with the message `sent`; the fake agent ran it three times. The conftest's comment sizes
the 2 s for a load up to 130. Cause not looked into: a slower confirmation than measured
there, or a confirmation lost once its message had run out of attempts.
Wanted: tell the two apart from `hooks.log`, then lengthen the test delay or fix the lost
confirmation. In the same runs a session loop's process was once left after the test (killed
at teardown, `processes left after the test`); that process is gone since 0.53.0.
Found: 2026-12-21, hotfix/lad-428-starting-recipient-test-hold (build of LAD-428, the load
check).

### Flaky integration test: a spawn held by git holds a loaded hook past 1 s (P2)

Size: XS. Why here: a bound on wall time that a loaded machine crosses; seen once locally, not
in CI; only the test changes.

`tests/integration/test_mcp_tool_calls.py::test_a_spawn_held_by_git_holds_up_no_call_or_hook_of_another_session`
holds the other session's calls and hooks to an absolute `took < 1` s: in the review of
LAD-431 (12 delivery files under `-n auto`) its `hook_event` took 1.08 s, while the same
machine's own baseline was 1.25 s; alone with `-n0` it passed 2 of 2.
Wanted: bound the time against the baseline the test measures (or the git hold it is
about), not against a fixed second.
Found: 2026-12-21, hotfix/lad-431-codex-turn-close (review of LAD-431).

### Flaky integration test: a swallowed message typed again a third time (P2)

Size: S. Why here: seen only under load, alone it passes; cause not looked into. The human
declined a tracker task for it (LAD-429's build).

`tests/integration/test_session_loop.py::test_the_loop_types_a_swallowed_message_again`
expects the message typed exactly twice (`assert message.attempts == 2`); under load the
loop typed it a third time before the test read it (`assert 3 == 2`, the message delivered
and typed once more before its confirmation came). Seen three times: in LAD-429's load run
in the old in-process mode (the three stop files, two tests repeated 20 times), in its review in
server mode, and in LAD-431's build with `make test` running beside the integration files.
Alone with `-n0` it passed 2 of 2 each time.
Wanted: find whether the loop's retry comes before the delivery is confirmed on a slow
machine (a product race) or the test only reads late; then wait on the delivery's own sign,
or assert `attempts >= 2`, with the reason.
Found: 2026-12-21, hotfix/lad-429-stop-loop-wait (build and review of LAD-429);
2026-12-21, hotfix/lad-431-codex-turn-close (build of LAD-431, round 2).

### Thirteen vitest tests keep a timeout of their own, shorter than the suite's 10 s (P3)

Size: XS: delete 13 options. Why here: nothing fails, a wait is only shorter than the
suite's, but it is a flake on a loaded machine.

A test sets no timeout of its own (`docs/testing.md`; LAD-219 dropped 12). Left: 9 ×
`{ timeout: 3000 }` in `ModelSources.test.tsx` (8) and `ModelSettings.test.tsx` (1), and 4 ×
`MODEL_DEBOUNCE + 1000` (1.3 s) in `ModelCards.test.tsx` (LAD-200), the riskier ones.
Wanted: `grep -rn 'timeout:' web/src/*.test.*` finds only timeouts with a reason. Best done
with the next change of these files.
Found: 2026-11-06, fix/lad-219-start-in-waits-for-providers, at the gate of LAD-219;
2026-12-03, the 4 in ModelCards (LAD-348).

### Unit test: a finished clone job may be dropped before the test sees it done (P3)

Size: XS. Why here: never seen failing; the same shape as LAD-392's race, found on the way.

`tests/test_server_clones.py::test_a_finished_job_is_kept_a_while` sets `clone.KEPT` to 0.3 s
and `clones.SWEEP` to 0.1 s. A stall of more than about 0.3 s between the job's end and the
test's next look lets the sweeper drop the job first; that look then reads a 404 without
`state` and fails on a `KeyError` instead of seeing `done`.
Wanted: shorten `clone.KEPT` only after the test has seen `done`, as LAD-392 did for
`clone.ABANDONED` in `test_a_window_that_went_away`.
Found: 2026-12-11, hotfix/lad-392-abandoned-clone-test-race (design of LAD-392).

## Flaky unit test: a pid with `700` in it fails the folder-mode check

Size: XS. Why here: a substring check that a random pid meets now and then.

`tests/test_server.py::test_serve_closes_lados_folder_and_makes_its_files_600` asserts
`"700" not in capsys.readouterr().out` to see that nothing is said about the mode, but the
server's start line carries its pid: `make test` failed on `pid 3700156`; run alone it
passed. Wanted: check for the words a mode line would use (`chmod`, `mode`), or the output
without the start line.
Found: 2026-12-04, feature/lad-374-server-start-on-demand (build, make test).
## A Claude Code supervisor on the live token cannot spawn a worker (P2)

Size: S. Why here: seen only with the live tests' token, not with a real login.

With the live tests' Claude Code token (`LADO_LIVE_CLAUDE_OAUTH_TOKEN`, given to the CLI as
`CLAUDE_CODE_OAUTH_TOKEN`), a Claude Code supervisor's own `spawn_worker` of a Claude Code
worker is refused `Claude Code is not logged in`, while a worker the test spawns itself (`runtime.spawn_worker`) starts. Cause, checked
by hand on Claude Code 2.1.295 with an MCP server that printed its environment: Claude Code
removes `CLAUDE_CODE_OAUTH_TOKEN` from the environment of the MCP servers it starts and
keeps `ANTHROPIC_AUTH_TOKEN`, so the supervisor's `lado mcp` has no login to give on the
subscription and has one on an endpoint (OpenRouter, `live.yml`).
`tests/live/test_live.py`'s spawn_worker and start_session tests run for
Claude Code on an endpoint and are strict expected failures on the subscription; a pass
there fails the run and says this entry and the mark can go (LAD-427).
Wanted: give a Claude Code supervisor's `lado mcp` the subscription's login another way.
Found: 2026-12-10, feature/lad-389-spawn-worker-on-server (build, the live run).

## finish_worker counts an ignored file of the worktree as no work (P2)

Size: XS. Why here: an old rule of the finish, outside the change that found it.

`runtime.work_state` (behind `finish_preview`) tells uncommitted work by `git status
--porcelain`, without `--ignored`, and `git worktree remove` then deletes an ignored file
(an `.env`, local data) of a merged worker's worktree without a word. The clearing of a cut
start's leftover (`runtime._clear_leftover`) counts ignored files as work since LAD-389.
Wanted: decide whether a finish should name or keep the worktree's ignored files, as the
leftover's clearing does.
Found: 2026-12-10, feature/lad-389-spawn-worker-on-server (review).

## Drop the upper bound on opentelemetry-api (P2)

Size: XS: one line of `pyproject.toml` and `uv lock`. Why here: no user effect while the
bound holds; it grows into a task if upstream stays broken.

`pyproject.toml` keeps `opentelemetry-api>=1.44,<1.46` (LAD-377): FastAPI's telemetry calls
`get_logger` the way 1.45 had it, and on 1.46.0 every request of `lado server` answers 500.
LADO does not import the package itself; the line only holds FastAPI's dependency back.
Wanted: once a FastAPI or an `opentelemetry-api` release works with the other again (a
clean install from the wheel without `uv.lock`, `GET /api/health` answers 200), remove the
line and run `uv lock`.
Found: 2026-12-04, hotfix/lad-377-opentelemetry-api-bound.

## `lado server` does not start without tmux on its PATH

Size: S. Why here: the server then ends at once naming tmux (`lado ui` shows that line), so
nobody is left with a wrong reason; the UI's refusal of a start with no tmux is met only
when tmux goes after the server started.

`server/run._serve` closes the terminal viewers of earlier servers at its start
(`terminal.close_viewers`, `tmux.sessions_with`); with no tmux that call raises
`TmuxMissing` and the server ends before it answers, leaving its `server.json`, which the
next look journals as `server:died` (seen in the integration test's home). So the UI never comes up to say in its own words that tmux is missing.
Wanted: decide whether the server should start without tmux (its viewers' cleanup skipped
when tmux cannot run, the UI showing tmux missing on a start) or keep refusing to start;
either way no `server:died` line for it.
Found: 2026-12-07, hotfix/lad-366-core-refusal-reasons (its integration test).

## The UI's change feed cannot work while tmux is gone from a running server

Size: M. Why here: the server does not start without tmux (the entry above), so only a tmux
that goes while it runs (removed, upgraded, a PATH changed) meets it; the REST answers name
the reason (400 "tmux is not installed or not on PATH").

With sessions running in lado.db, every session's status (`runtime.session_status`,
`tmux.has_session`) raises `TmuxMissing`. The feed's derived pass (every `DERIVED_EVERY`)
then fails each time: the stream stays open but no status changes, and `server.log` gets a
traceback every 3 s (a pass that works between two failures makes each one new). While a
session's row changes, every pass fails building its item: the streams end after
`FAILED_PASSES`, the browser comes again, and a stream resumed from a position fails inside
`feed.stream` on `events(changes)`: the connection is cut and `errors.jsonl` gets
`server:/api/events` `RuntimeError` (the handler answers a response already started; on
main `TmuxMissing` first). Wanted: a status without tmux instead of an exception (as
`tmux_gone`, or "tmux missing"), and `feed.stream` that ends a stream, not cuts it, when an
item fails.
Found: 2026-12-07, hotfix/lad-366-core-refusal-reasons (the supervisor's question after the
manual check on macOS).

## The session loop journals a message typed again into a closed window

Size: S. Why here: only an agent whose window closed without a session-end hook meets it,
and the window check stops that agent a pass later; the human is told as promised.

A message refused for a closed window (`runtime.WINDOW_CLOSED`) stays sent, and the loop's
sweep types it again (`_sweep_sent`, `RETRY_DELAYS`) before its window check has looked
twice: `tmux.send_text` fails with "can't find window", the pass ends, and LADO's error
journal gets a `loop` line `TmuxError` (seen once in two runs of the manual check, with
`LADO_LOOP_INTERVAL=120`). Same on main. Wanted: the sweep leaves a closed window's
messages to the window check, as `_deliver` does, with no journal line; close to "One
failing step of the session loop's sweep stops the whole session's pass".
Found: 2026-12-07, hotfix/lad-366-core-refusal-reasons (the manual check).

## A start refused for no tmux has written Claude Code's trust already

Size: S. Why here: the trust is the allowed exception of the global config (LAD-106), for
the repository the human chose; only a start that fails later leaves it behind.

A start with Claude Code records its trust in the session's repository in `~/.claude.json`
(`claude.first_hook_blocker`, `_record_trust`) before tmux is run, so a start refused for no
tmux (or anything after it) keeps that entry (seen in the manual check on macOS: the
checklist's temporary repository stayed in `~/.claude.json`). Wanted: check tmux before
the agents' first-run steps, or leave the trust for after the first window is up.
Found: 2026-12-07, hotfix/lad-366-core-refusal-reasons (the manual check on macOS).

## Raise the Claude Code version LADO is tested with

Size: S. Why here: after the 0.52.0 RC, as the image and the pinned CLIs do not move during
an RC; nothing fails on 2.1.295.

LADO is tested with Claude Code 2.1.295: `TESTED_VERSION` in `providers/claude.py`,
`scripts/smoke_ci.py` and the image's `CLAUDE_VERSION` in `docker/Dockerfile`. The fix of a
kit's tools hidden behind Claude Code's tool search on 2.1.346 and later (LAD-402) was seen
on 2.1.346 only by hand; CI's smoke runs 2.1.295, which loads the tools up front by itself.
Wanted: the current Claude Code in all three places together, with a live run on it.
Found: 2026-12-21, hotfix/lad-402-kit-mcp-tools-up-front (review).

## The boundary cell's probe and its reports

### [1] The probe leaves the fake agent's whole `logs/` folder unsearched

Size: XS. Why here: no gap sends a canary through a message yet; the probe's own record
(`seen.json`) is all that must stay out.

`probe` in `tests/integration/fake_agent.py` drops the folder of `config["inputs"]` from its
walk, so `inputs.jsonl` (what the agent was sent) is never searched: a canary delivered to
the agent in a message would not be found. Wanted: skip only the probe's own record, search
the rest of the folder, with the cell green and a finding test for it.
Found: 2026-12-29, feature/lad-444-boundary-canaries (review).

### [2] A test run's leftover-process report can print the tmux canary

Size: XS. Why here: only on a failure inside a failure: the box's teardown kills its host
tmux server, and the report prints only processes it could not stop.

The tmux canary is in the name of the host tmux socket (`lado-test-<canary>`). If that tmux
server outlives the box's teardown, `leftovers.describe` (`tests/conftest.py`'s session
hook and `fail_if`) prints its command line with the socket's name, unredacted, while
`tests/container/conftest.py` hides canaries only in a boundary test's own report.
Wanted: the leftover report puts `<canary>` in place of anything of the canaries' shape.
Found: 2026-12-29, feature/lad-444-boundary-canaries (review).

### [3] `tmux_socket_path` repeats `leftovers.tmux_folder`

Size: XS. Why here: both agree today but on an empty `TMUX_TMPDIR`.

`tmux_socket_path` in `tests/container/test_agent_in_container.py` builds the tmux socket
folder again, and with `os.environ.get("TMUX_TMPDIR", "/tmp")` an empty `TMUX_TMPDIR` gives
a relative path where `leftovers.tmux_folder()` takes `/tmp`. Wanted: the test uses
`leftovers.tmux_folder() / name`.
Found: 2026-12-29, feature/lad-444-boundary-canaries (review).

# P3: maybe never

## The local backend's `terminal_size` of a gone viewer is a ValueError

Size: XS. Why here: no caller asks the size of a viewer it closed; found by the backend
contract, which now checks a removal through `close_viewers` instead.

`LocalBackend.terminal_size` of a viewer that is gone raises `ValueError: not enough values
to unpack` from `tmux.window_size`: `display-message -p -t =<gone>:` exits 0 and prints
nothing there (tmux 3.3a), so the split finds no fields. Wanted: an `ExecutionError` naming
the viewer, as every other failure of a backend's verb, with a test.
Found: 2026-12-29, feature/lad-443-container-test-backend.

## The work state costs ~3.5–5 ms per checked-out submodule

Size: S. Why here: only a repository with many submodules notices it; no bound is wanted,
as a depth limit would hide a deep change from the finish.

LADO's `status` asks each checked-out submodule on its own replaced folder, recursively
(`trusted_git.status`), so the work view and the finish preview grow with the number of
submodules, not their depth. Measured on Linux (LADO's container, git 2.39.5, median of 5):
a chain of 10 nested submodules 74 ms against 14 ms for git's own `status --porcelain`, 100
side by side 378 ms against 111 ms. On `lado-check` (Ubuntu 22.04, git 2.34.1): 92 against
37 ms, and 485–543 against 290–307 ms, about 5 ms per submodule. The Mac's numbers (each replaced folder costs ~12 ms
there) come from the manual check of the pull request. Wanted, if a real repository hits it:
ask the submodules side by side, or reuse one replaced folder per common folder.
Found: 2026-12-25, feature/lad-440-git-workspace.

## `lado uninstall` ends on a traceback when lado.db is damaged or locked

Size: XS. Why here: only a damaged or long-locked lado.db meets it, and the uninstall has
touched nothing yet when it fails; not reproduced by hand.

`uninstall._Uninstall._run` catches `LadoError`, tmux's errors, `OSError` and
`SchemaError` around `_stop`, but not `sqlite3.Error` or `ValueError` (a broken JSON of a
session's record) from the reads in `_stop` (`_sessions`, `runtime.stop_all`,
`state.recorded_sockets`): the command ends on a traceback instead of the line "no
repository or file was touched: run lado uninstall again". Wanted: catch them there too,
with a test of a locked lado.db.
Found: 2026-12-25, feature/lad-438-execution-backend (the review).

## A worker's work state loses the first change line's leading space

Size: XS. Why here: no count or decision depends on it; only a reader of the lines sees it.

`git_workspace._result` returns git's output `strip()`ped, so the first line of `git status
--porcelain` loses its leading space: `WorkState.changes` holds `"M a.txt"` for `" M
a.txt"`, while the lines after it keep theirs. The number of changes (the UI's
"uncommitted", `keeps_work`) is right. Wanted: strip only the trailing newline for the
status lines (or `rstrip` in `git()`), with a test of the exact lines.
Found: 2026-12-24, feature/lad-437-git-runs-no-agent-code.

## The server half still checks a token the entry already checked, and takes none

Size: S. Why here: dead code, no wrong behaviour; found while removing the in-process mode
(LAD-436).

`agent_api.hook_event` and its `done` check the caller's token again (`_refused`,
`agent_token.refusal`) and accept a call with no token (`if token and _refused(...)`): both
served the server half when it ran in the agent's own process. In the server the entry
(`server/agent_socket.py`) refuses a request without a valid token before `agent_api` runs,
so the tokenless branch is never taken and the second check only repeats the first;
`mark_refused`'s `in_server` flag may be a leftover of the same time.
Wanted: the token checked once, at the entry, and the server half's parameters without the
leftovers, with the unit tests that call the server half directly given a token.
Found: 2026-12-24, feature/lad-436-agent-api-server-only (build).

## The supervisor-ended notice gives a resume command without the session's tmux socket

Size: XS. Why here: only a session started on another `LADO_TMUX_SOCKET` than the reader's
shell meets it, and the notice is printed by a hook or the server, whose socket is not the
reader's either.

When a session's supervisor ends, `runtime` tells the lead `lado stop <s>` and `lado start
<repo> --name <s>` (runtime.py, the supervisor's branch of the agent-ended path), without
`LADO_TMUX_SOCKET=<sock> ` in front, unlike `lado update`'s lines (`runtime.resume_command`).
From a shell on another socket the resume then runs on that shell's socket.
Wanted: the notice built with `runtime.resume_command`, or one that says which socket the
session ran on.
Found: 2026-12-17, hotfix/lad-408-session-socket-commands (review).

## A start cut after its row and before its window leaves a session with no supervisor

Size: S. Why here: the gap is seconds wide and needs a crash just then; the human's choice
in the design of start_session in the server was to leave it.

A start of a new session that dies between `state.add_session` and its supervisor's tmux
window (the server killed during an agent's `start_session`) leaves the session stored and running, with its
brief copied and queued, and no window. A repeat of the call is refused as `exists
already`; the human sees it in `lado ls` and resumes or forgets it, and a resume does not
queue the brief again (a resume drops LADO's messages the supervisor never got).
Wanted: a start's row marked as starting until its window opens, and a repeat of the same
approved question that finishes it, or a resume that keeps the first input.
Found: 2026-12-11, feature/lad-395-start-session-on-server (the design).

## One failing step of the session loop's sweep stops the whole session's pass

Size: XS/S. Why here: one agent's error would leave every agent of the session without the
loop's retries and hand-overs until its cause goes; no such error is known today.

The session loop runs `check_windows`, `check_starts`, `check_turns` and `sweep` in one
`try` (`loop.py`), and `check_starts`, `check_turns` and `runtime.sweep` go over the agents
with no guard per agent: an exception for one agent (e.g. `tmux.send_text` in `hand_over`
for a window closed a moment before) ends the whole pass. The traceback goes to
`~/.lado/loop.log` and the error to LADO's error journal (once while it repeats). Only
`_server_keys` already goes on for the other agents. The errors of passes seen so far (14
on one machine) were all `sqlite3.OperationalError: database is locked`, which a guard per
agent would not help; the first cause (LAD-156) is fixed.
Wanted: each agent's steps of the pass guarded and the pass going on to the other agents,
with an integration test.
Found: 2026-10-26, manual check of 0.43.0rc2, LAD-156.
Belongs with: S9 (M2a-6) of LAD-349 (the session passes in the server, a thread per
session): do it there.

## `lado doctor` looks for the agent CLIs on its own PATH, not the agents'

Size: S for doctor, M with the UI (the login shell takes up to seconds, so its PATH is
cached). Why here: onboarding: in rare cases the UI suggests a provider whose start then
fails, loudly.

`lado doctor` checks `claude`, `kilo` and `tmux` with `shutil.which` in its caller's
environment, while agents now run with their login shell's PATH (`agent_env.resolve`); a
CLI found by one may be missing for the other. The UI's New session window shows the same
check (`GET /api/providers`, `doctor.provider_status` with the server's PATH), so it can
offer a provider whose start then fails with "not on the agents' PATH", or the other way.
Since there is no default provider, the window's suggestion (`FolderInfo.provider`,
`runtime.suggested_provider` with the server's `shutil.which`) has the same gap: it may
suggest "the only one installed" that the agents' PATH lacks, or none where `lado start`
(which looks on the agents' PATH) would choose one; the start then refuses loudly. The two
PATHs differ only when the server runs from a shell with a PATH changed by hand (an active
venv, an `export PATH=...`) or from a short one.
Wanted: doctor looks the agent CLIs up on the resolved environment's PATH too and says
where they differ.
Found: 2026-10-04, fix/agent-env; the UI's case in feature/launch; the suggestion's in
feature/no-default-provider.
Matters more if `lado server` ever runs as an OS service; in LAD-349's plan (S8, S18b) it
starts from its caller's environment.

## The Flows tab loads every note of the session

Size: M. Why here: notes only grow; no slowness measured, it matters only for a very long
session over a slow network (a phone through a tunnel).

`GET /api/sessions/{name}/notes` returns all notes of all runs of the session with their
bodies, and only the Flows tab loads them (`Flows.tsx`), whole on each reset of the feed (a
server restart or an overflow). Session `lado` on 2026-12-03: 27 runs, 172 notes, about
251 KB of note text. Run events (`GET …/events`, loaded by the chat and Flows) are loaded
whole too, but are small (335 events, about 20 KB). Messages are paged since
feature/chat-paging (`MessagePage`, `watchMessages` in `web/src/live.ts`).
Wanted: notes in windows with a cursor, as the chat's messages (`watchMessages`): the
latest N with "load earlier" (`?before=<id>&limit=`), or per run; the store keeps only what
was loaded.
Found: 2026-10-03, implement of feature/ui-layout; 2026-10-05, feature/chat-paging (design).

## LADO's messages and instructions to a lead or worker read as orders its role does not have

Size: S. Why here: weak models follow them against their role; only kits with read-only
roles (none built in) and the live tests meet it.
SUPERVISOR_INSTRUCTIONS and FLOW_INSTRUCTIONS (runtime.py) list spawn_worker,
finish_worker, start_session and the flow tools also to a read-only supervisor, which has
none of them: READ_ONLY_INSTRUCTIONS switches them off only after. A passive supervisor on
qwen3-coder followed such orders in 6 of 10 runs. In the same way a read-only role's worker
gets `COMMIT_RULE` in `runtime.WORKER_INSTRUCTIONS` or `RUN_WORKER_INSTRUCTIONS`, then
`READ_ONLY_INSTRUCTIONS` ("no commits"): no harm is known, but the model gets two rules that
contradict each other in a row.
When the human writes to an agent, the lead gets the one-line copy `human wrote to <agent>:
...` "for your information". The live tests' read-only passive supervisor on
qwen3.5-35b-a3b takes it as its own task and answers the human itself (OpenCode, 6 of 6
recorded image runs in implement), while w1 answers too, so the human is answered twice.
SUPERVISOR_INSTRUCTIONS already says not to answer it.
Wanted: a read-only agent's prompt is built without the parts it cannot use (the lead's
tools, `COMMIT_RULE`), with a unit test of its prompt; the copy of the human's message says
plainly that the addressee answers.
Found: 2026-10-11, design of feature/read-only-roles; 2026-10-11, implement and verify of
feature/stable-local-live; 2026-11-14, branch lado/lado/task-lad-173 (LAD-173 review,
round 1).
Partly fixed: LADO's run messages to a read-only lead name what waits and the human's ways only (feature/stable-local-live).

## The chat does not stay at the bottom when its last entry grows in place

Size: S. Why here: no CI failure shows it, but a reader at the bottom loses the end of a
growing entry; scrolling on brings it back.
The chat's scroll rule (`web/src/Chat.tsx`) follows the feed to its end only when a new last
entry comes (a new key); its `ResizeObserver` watches the feed's own height, not its
content. A run's next move is a new entry and scrolls. What grows in place: a message whose
image loads after the scroll (`<img loading="lazy">` with no height, `Attachments.tsx`), the
common case; and a gate's line whose answer and comment come from the gate after the event.
Wanted: a reader at the bottom stays at the bottom when the last entry grows too (watch the
content's height, or give images their size up front).
Found: 2026-10-14, feature/lad-44-flake-races (design).

## The hints to kill a window or a session by hand match by prefix

Size: XS. Why here: only a failed kill prints them, and only a target gone before the human
pastes the hint is at risk. Best done in any change of runtime.py.

`runtime.close_worker`'s hint (`kill-window -t <session>:<worker>`) and `runtime._mark_stopped`'s
(`kill-session -t <session>`) name their targets without `=`. tmux then matches by prefix
(checked on tmux 3.3a: `kill-session -t lad` killed `lad-1`): with `lad` gone, a human who
pastes the hint kills a window or the whole of a running `lad-1`. Wanted:
both hints print `=<session>:=<worker>` and `=<session>`, as `tmux.py`'s own calls do.
Found: 2026-11-07, review of branch hotfix/lad-227-stopped-session-delivery (LAD-227).

## Codex agents have Codex's own worktree tools

Size: XS: one line in the shared `features` and the config's unit test. Why here: a worker
can make a git worktree LADO does not know of; no case seen. Best done with the next change
of codex.py.
Codex 0.162's `worktrees` feature (on by default) gives the TUI an MCP namespace
`codex_worktrees` with `create_worktree`, which makes a managed git worktree of the repository
(seen in the request's tools, feature/stable-local-live). LADO switches it off only for a
read-only agent; a worker may still make one besides its LADO worktree.
Wanted: `features.worktrees = false` for every Codex agent, as `multi_agent`, if no agent needs it.
Found: 2026-10-11, implement of feature/stable-local-live (hand check of Codex's tools).

## One search for every tab of a session

Size: M. Why here: the human's wish (2026-10-07), a feature rather than a finding; today
only the Flows overview has a search in the tab bar, Agents and Artifacts keep their own
fields above their lists, and Activity has none.

The session's tab bar has a magnifier at its right end (`Find` in Sessions.tsx), shown for
the tabs in `FINDS`, now only the Flows overview, writing the address's `?find=`.
Wanted: one search for Flows, Agents, Activity and Artifacts in that same place and
parameter: each tab gets an entry in `FINDS` and reads `?find=`, and Agents' ListPage and
Artifacts' table drop their own search fields.
Found: 2026-10-07, feature/flows-list-states (design).
Next: a tracker task when the human asks.

## LADO types a message into a line the human has started typing in an agent's terminal

Size: S. Why here: only a human who types into an agent's terminal (Take control, or
`tmux attach`) meets it; the chat is the usual way.

LADO delivers to an idle agent, and types a swallowed message again (`runtime._plan`),
without regard to the agent's input line: nothing records when the human last typed in the
UI's terminal (`server/terminals.py`). In
`test_a_swallowed_message_is_typed_again_after_a_hook_of_its_agent` the screen showed the
human's `sleep 0` and the re-pasted `[from w1] report` in one input line; the fake agent saw
only `sleep 0`, a real CLI gets the two joined.
Wanted: no typing into an agent while its terminal in the UI is in control (or for a few
seconds after the human's last key); simpler after M2a-6 of LAD-349, with delivery and
terminals in one process.
Found: 2026-10-02, `make check` in fix/live-loop-reason; again 2026-10-07 (feature/turn-resume).
Partly fixed: the test waits for the human's line to be submitted and its hooks before the retry, so it no longer flakes (fix/test-timers).

## The web UI's main bundle is over Vite's 800 kB warning

Size: XS (the limit) or S (a split). Why here: every `make web` warns, so the warning no
longer tells anything.
`make web` prints `(!) Some chunks are larger than 800 kB after minification`: `index-*.js`
is 1,303 kB (gzip 374.86 kB) on 2026-12-03, up from 886.64 kB (gzip 251.83 kB) on
2026-10-08. It matters for users with the roadmap's "Access to one session" (a session seen
by link, maybe from a phone).
Wanted: set `build.chunkSizeWarningLimit` in `web/vite.config.ts` a little above the
current size, with a comment, so it still catches growth; split it with dynamic `import()`
(e.g. the Markdown renderer and the terminal) once the first screen is slow on a phone.
Found: 2026-10-08, verify of feature/markdown-render.

## Flaky: Kilo live test does not see the resume line on the supervisor's screen

Size: XS. Why here: a live-test flake, not in CI.

`make test-live PROVIDER=kilo`, `test_worker_does_a_task_reports_and_gets_a_message[kilo]`
timed out after 120 s "waiting for the supervisor to take the resume message": the
supervisor got `session resumed: 0 open runs`, answered the human and was idle, but the
line `[from lado] session resumed: 0 open runs` was not on its captured screen (Kilo's TUI
had scrolled it away; `tmux.capture` has no history). Passed on the rerun with no change.
Again on 2026-10-07 (live tests of run feature/turn-resume): the message was delivered, the
rerun passed.
Wanted: `check_resume` drops the screen check; `check_first_input`, right after it,
already checks the delivery by state.
Found: 2026-10-06, `make test-live` on main before the 0.22.0 release.

## `make web` names no minimum Node, and an older one fails its tests

Size: S. Why here: only a developer building the web UI on an older Node meets it; users of
the wheel need no Node, and CI's Node is the current LTS.

The web UI's test dependencies need Node 22.22 or newer (jsdom 31: `^22.22.2 || ^24.15.0
|| >=26`; data-urls `^22.14`, html-encoding-sniffer `^22.13`), its build Node 22.12 (vite 8,
vitest 5). On Node 22.12 (`lado-check`, Ubuntu 22.04 with NodeSource) `npm ci` only warns
`EBADENGINE`, and `make web` stops in vitest (`Failed to start forks worker … reading
'bind'`, 91 errors), before the build; `npm ci && npm run build` builds the bundle. AGENTS.md
says only "The web UI needs Node (npm) to build", and `web/package.json` has no `engines`.
Wanted: the minimum Node named in AGENTS.md and docs/testing.md, and `engines` in
`web/package.json` (with `engine-strict`, `npm ci` refuses an older Node with its reason).
Found: 2026-12-14, hotfix/lad-403-server-outlives-its-starter (the manual check on
`lado-check`).

## `lado update` tries its lock for only 0.1 s

Size: XS–S. Why here: never seen failing; the same shape as the server's lock wait LAD-425
fixed. The session loop's own process is gone (0.53.0); the server's keeper takes the
session's lock with `loop.wait_for_lock` and tries again at its next look, so only `lado
update`'s half is left.

`self_update.LOCK_WAIT` is 0.1 s, polled at a tenth of it. Another process holds the lock
for a moment to check it (`self_update.refusal()`); a loaded machine that stretches that
moment past 0.1 s can leave `self_update.not_started`'s result unwritten.
Wanted: as LAD-425 did for the server, a wait that outlasts the slowest check of the lock,
with a test that holds the lock for longer than 0.1 s.
Found: 2026-12-21, hotfix/lad-425-server-lock-wait (review).

## Five connections to lado.db write their 10 s wait as a number

Size: XS. Why here: a tidy-up only: the number is `state.BUSY_TIMEOUT`'s today.

`sqlite3.connect(..., timeout=10)` in `src/lado/server/feed.py:100`,
`src/lado/uninstall.py:218` and `src/lado/self_update.py:289,874,875`, while `state.py`
names the same wait `BUSY_TIMEOUT`. A change of it would miss these five.
Wanted: `state.BUSY_TIMEOUT` in all five.
Found: 2026-12-21, hotfix/lad-429-stop-loop-wait (review).

## Codex's journal is read by two pieces of code

Size: S. Why here: both agree today; only a change of Codex's journal would split them.

`CodexProvider.turn_open` (`src/lado/providers/codex.py`) reads the journal backwards to the
last turn event, and `codex_turn_closed` in `tests/real_clis.py` reads the whole file with
the same rule written again.
Wanted, after the RC: the test helper asks `CodexProvider.turn_open` instead of reading the
journal again, so a change of Codex's journal is followed in one place.
Found: 2026-12-21, hotfix/lad-431-codex-turn-close (review).
