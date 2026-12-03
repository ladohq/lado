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

## Agents' permissions and sandboxes

Why grouped: each is about what an agent's permission mode or sandbox lets it read or write, per provider

### Agents may be asked to read kit files outside their allowed folders (P1)

Size: S/M (S to check, M to fix). Why here: a permission dialog stops the agent in mode default.

Two ways a Claude agent may meet a permission dialog in the modes default and acceptEdits
when it only reads a kit's files: `${KIT_DIR}` in an agent's prompt (a role, a kit's leading
supervisor, a lead skill's text) becomes the kit's absolute folder, which for a linked local
kit is outside LADO_HOME and outside every `--add-dir`; and the skills LADO links into
`.claude/skills` (`base.link_skills`) point to their folders in the kit or the git cache, so
reading a skill's other files (not loading it) goes to a path outside `--add-dir`. Kilo
allows reads under LADO_HOME only, so a linked local kit is outside there too.
Confirmed live at the manual check of 0.43.0rc2 (2026-10-26): a developer of kit sdlc 0.7.0
on Claude Code in mode default stopped on a permission dialog for
`review-loop/references/lenses.md`, reached through the skill's link into `~/.lado/cache`.
Wanted: give the agent its kits' folders to read (`AgentSpec.read`) or copy what it reads,
as the lead's lead-files are.
Found: 2026-10-04, design and architect's review of feature/lead-skills.
Fix it before or with M2b: M2b takes LADO_HOME, and so the git cache, away from agents.
Next: a tracker task when the human asks.

### The live tests run every provider only under bypassPermissions (P2)

Size: S/M. Why here: a provider's default sandbox or permission mode can keep a worker from
committing (Codex's sandbox does, LADO's permission profile lifts it), and no live scenario
would see it.
Wanted: one live check per provider that a worker commits on its branch under the
provider's `default` mode (Kilo and OpenCode are untested there too).
Found: 2026-10-09, architecture review of run feature/codex-provider.

# P2: when convenient

## Tests time out or race when the machine is loaded

Why grouped: each is a test that waits too short or acts before an agent's turn, start or status has settled, so it fails only under parallel load

### `make check` fails on timeouts when the machine is under heavy load (P2)

Size: M. Why here: a red `make check` with no real error hits every flow run; this entry holds the timeout flakes below as sub-items.

With a load average of 150-420 (other agents of the session running), three full
`make check` runs failed on different timeouts each time, and every failed test passed on
its own: test_event_stream::test_the_server_stops_with_a_stream_open (STOP_TIMEOUT/2),
test_fake_agent::test_the_agent_ends_its_process_on_exit, test_agent_terminal's
test_the_humans_tmux_session_is_left_as_it_was (and a history test removed since),
test_flow_runs::test_a_worker_gets_a_step_far_longer_than_a_tmux_command, the UI tests
test_chat::test_a_long_chat_opens_with_its_latest_page… and
test_layout::test_a_chip_opens_its_agents_terminal…, and vitest `findBy…` waits.
Wanted: `make check` gives the same verdict under load (time bounds that hold under
parallel load, or `-n` chosen by the machine's load), so a red run means a real failure.
Found: 2026-10-06, review of fix/deliver-on-idle.
Partly fixed: concurrent runs no longer add up: `make check`, `make test`, `make test-integration` and `make test-ui` take one lock per machine (fix/check-lock, `scripts/check_lock.py`).
Also (2026-10-06, fix/conversation-resume-roadmap, load average ~180):
test_session_loop::test_the_loop_types_in_a_message_every_hook_missed and the UI test
test_terminal_panel::test_dont_ask_again_takes_control_at_once_after_a_reload failed and
passed on their own.
Also (2026-10-06, merge of fix/trailing-backslash, load average ~200): the UI tests
test_agents_tab::test_a_workers_page_shows_its_work_and_finish_discards_it,
test_flows_tab::test_in_a_narrow_column_the_runs_take_it_and_a_run_has_the_way_back,
test_kits_page::test_the_update_window_keeps_its_buttons_on_a_short_screen and
test_agent_terminal::test_a_viewer_has_only_the_agents_window_and_no_tmux_keys failed in
`make check` and passed together on a serial rerun.
Also (2026-10-07, merge of feature/turn-resume, load average rising to 60-70 during the run
itself, nothing else running): two of four `make check` runs on one commit failed, each on
other timeouts: vitest Launch "the folder is checked by the server and its reason shown…";
then the UI tests test_layout::test_a_chip_opens_its_agents_terminal… and
test_main_screen::test_a_page_loads_without_a_console_error… (the server did not come up
in 15 s; the fake provider's `server --port 0` timed out after 10 s) and
test_agent_liveness::test_the_human_writes_to_a_worker_while_the_supervisor_is_stopped
(w1 busy after 30 s; 3 of 3 green alone). So `-n auto` alone loads the machine enough.
Also (2026-10-07, fix/test-timers, the integration tests now with `LADO_LOOP_INTERVAL=0.25`
and `LADO_RETRY_DELAYS=0.5,0.5,0.5`, load average 54 from other sessions): one parallel
`make test-integration` run (164 s instead of about 80) failed
test_session_loop::test_the_loop_types_a_swallowed_message_again and
test_flow_runs::test_runs_and_gates_survive_stop_and_start; their lines were not kept, and
both passed 5 of 5 alone and in the six parallel runs after it (five `make
test-integration`, one `make check`). A short retry delay is
exceeded by a hook that takes over 0.5 s to start under such load (the message is then
typed once more), so these may be timing-sensitive under load.
Also (2026-10-07, fix/integration-fix1, load average 90-160 from other processes): `make
check` failed in vitest on Launch.test.tsx:197 "the folder is checked by the server…":
`expect(startButton().disabled).toBe(false)` right after `await ready("/src/lado")` got
true (a synchronous check of what a later render sets); `make web` and `make check` passed
right after.
Also (2026-11-03, lado/lad-154-epic/task-lad-187, LAD-187): the UI test
test_providers_section::test_the_section_shows_the_last_rows_at_once failed 1 of 5
parallel runs of three UI files, waiting 5 s for the end of the CLIs' check; 5 of 5 green
alone and in CI. That change did not touch the check.
Also (2026-10-05 and 2026-10-06, waits for a worker's start or idle; each passed alone or on
a rerun): test_agents::test_spawned_worker_reports_back_to_supervisor (at load average ~200:
"timed out after 30s waiting for the report; agents: supervisor idle, worker starting"),
test_agent_kits::test_a_worker_gets_its_role_from_an_installed_kit (now a unit test) and
::test_two_kits_get_two_versions_of_one_skill_pack (removed since; the machine may have
slept), test_agent_terminal::test_stop_ends_open_terminals_and_leaves_no_window_viewer_or_agent
and test_flow_runs::test_the_humans_answer_moves_the_run_on_to_the_next_agent (one `make
check` of 11.5 min).
Partly fixed: the integration tests share one wait helper, `agent_helpers.wait_for` with
`TIMEOUT = 30`; what is left is its margin under load.

### Flaky: integration test of a queue that waits for a late session start (P2)

Size: S. Why here: under `-n auto` it failed locally; it has not failed in CI since (2026-11-19 to 2026-12-03).

`tests/integration/test_session_loop.py::test_a_queue_waits_for_a_late_session_start_and_goes_in_once`
failed 3 of 6 parallel runs of its file (`-n auto`): `attempts == 2`, expected 1
(`assert state.get_message(session, task.id).attempts == 1`), so the task was typed in
twice; 3 of 3 green alone (`-n0`). Not checked whether it fails on main too. Likely a retry
of the sweep whose delay (`LADO_RETRY_DELAYS`, 2 s first) a slow hook under load outlasts.
Wanted: the test (or the retry) holds under load; the cause found before it is changed.
Found: 2026-11-11, review of hotfix/lad-153-stop-waits-for-loop (LAD-153), which did not
touch the test; 8 parallel runs of the file afterwards on the fixed branch were green.
Likely a test artefact: the tests' first retry delay is 2 s, the product's 15 s. M2a-3c
rewrites this retry, so check the test there.

### Flaky integration test: the UI's start says at once that its server exited (P2)

Size: S. Why here: a bound on wall time that a loaded machine crosses; it can be fixed on its
own, apart from the entry above.

`tests/integration/test_server_process.py::test_ui_says_at_once_when_the_server_it_started_exits`
failed once in `make check` on feature/flows-list (`assert 10.22 < 15.0 / 2`, the time
`lado ui` took to report the exit, against `server_run.READY_TIMEOUT / 2`); run alone it
passed 3 of 3 (0.7–5.2 s). Again in the review of feature/kit-manifest-v2 (`assert
9.038402291946113 < (15.0 / 2)`; alone 0.79 s). Under the full parallel run the machine is
slow enough to cross the bound.
Wanted: a bound that tells "at once" from "waited for the timeout" under load too (e.g.
compare with the full READY_TIMEOUT, or measure the wait the code does, not wall time).
Found: 2026-10-04, feature/flows-list (implement, make check); review of
feature/kit-manifest-v2.

### Tests act on an agent's idle before its turn has settled (P2)

Size: M. Why here: each such test is a flake that looks like a timeout under load, and a
rerun hides it; one of them failed 2 of 3 Windows probe runs.

A test that sends the fake agent a human command while it is still in a turn, or while its
turn-end reminder of a human message answered in no chat (LAD-274) is still to come, races:
a command that reaches it mid-turn, in a LADO tool's result, is text to the fake agent and
never runs, and "the last message to the agent" can be the reminder. About 64 human
commands in 20 files of `tests/integration/` were not checked; most wait for idle or for
the agent's tool call.
A new worker's first idle is not its task done either: a spawned agent's session-start hook
sets it idle and then hands over its queue (its task), so `wait_status("w1", state.IDLE)`
right after `spawn_worker` can return before w1 has its task.
`test_supervisor_finishes_a_merged_worker` failed on it (it dropped the task at the finish)
and now waits with `agent_helpers.unreceived` (`worker_commits`). The same wait stays in
test_agents.py (the artifact test, `test_stop_kills_agents_and_keeps_worktrees`),
test_agent_liveness.py (the human writes to a worker, finishing tells no one) and
test_flow_runs.py (`test_the_supervisor_hears_when_a_worker_ends_the_run`); none asserts on
a drop today, so they pass, but each acts on a worker that may still be about to start.
The UI test `tests/ui/test_needs_you.py::test_a_gate_answered_with_lado_answer_goes_without_a_reload`
failed once in `make check` (review of feature/flows-list, commit d80765d): after the gate's
answer the rail's Needs you link had no count, so the supervisor the test set `waiting`
with `state.set_status` was no longer waiting; run alone it passed 3 of 3. It waits for
idle and no pending or sent messages, then sets the status; a later hook of the fake agent
(e.g. the LAD-274 turn-end reminder) can still overwrite it.
Wanted: each command that follows another turn, each read of the last message, each act on
a new worker and each status a test sets waits for `agent_helpers.settled`
(docs/testing.md), not for idle.
Found: 2026-10-04, feature/flows-list (review); 2026-10-10, fix/flaky-finish-merged-worker;
2026-11-14, branch hotfix/lad-284-tests-wait-for-turn-end (LAD-284).
Partly fixed: the helper exists (`agent_helpers.settled`: idle and nothing pending or sent);
the three that failed wait for it: `test_session_start.py`'s approved-proposal test and
`test_flow_runs.py`'s `to_the_gate` (LAD-284), `test_github_login_takeover.py`'s
`run_in_agent` (LAD-326).

### Nine vitest tests keep `{ timeout: 3000 }` after the suite's wait became 10 s (P3)

Size: XS: delete nine options. Why here: nothing fails, a wait is only shorter than the
suite's, but it is a flake on a loaded machine.

Main dropped the 12 of `Launch.test.tsx` and `ProjectRepos.test.tsx` (LAD-219), so a test
sets no timeout of its own (`docs/testing.md`). The epic `epic/lad-154-models` has merged
and brought 9 more: `ModelSources.test.tsx` (8) and `ModelSettings.test.tsx` (1).
Wanted: `grep -rn 'timeout: 3000' web/src` finds nothing.
Found: 2026-11-06, fix/lad-219-start-in-waits-for-providers, at the gate of LAD-219.

## Live tests: flakes and the evidence they keep

Why grouped: the live suite fails on what a model or a screen does, and its evidence and release step are incomplete

### Live evidence may keep the gateway key when its copy fails half way (P3)

Size: XS. Why here: the design asks that evidence never hold the key, but only the
developer's local copy stays unredacted: since LAD-231 `scripts/smoke_ci.py` redacts the
whole folder again before `live.yml` uploads it (and so does `make test-live-local`).
`tests/agent_helpers.keep_evidence` redacts only after `_copy_evidence` returns; if the copy
raises part way (e.g. after `agents/` with an unread `env.json` was copied), the files
already copied keep the key and `real_clis.keep_evidence` leaves the folder as it is.
Wanted: redact in a `finally` around `_copy_evidence`.
Found: 2026-10-11, review of feature/stable-local-live (Minor, left open).

### Flaky: Kilo live test does not see the resume line on the supervisor's screen (P2)

Size: S. Why here: a live-test flake, not in CI.

`make test-live PROVIDER=kilo`, `test_worker_does_a_task_reports_and_gets_a_message[kilo]`
timed out after 120 s "waiting for the supervisor to take the resume message": the
supervisor got `session resumed: 0 open runs`, answered the human and was idle, but the
line `[from lado] session resumed: 0 open runs` was not on its captured screen (Kilo's TUI
had scrolled it away). Passed on the rerun with no change. Again on 2026-10-07 (live tests
of run feature/turn-resume): the message was delivered, the rerun passed. Again on
2026-10-07 (run fix/integration-fix2): delivered, supervisor busy; the next run passed.
Wanted: the test checks that the supervisor took the message by its delivery (state), not
by the screen.
Found: 2026-10-06, `make test-live` on main before the 0.22.0 release.

### The Codex login's live test has no step in a release (P3)

Size: XS. Why here: a docstring that promises a run nobody makes; the login is still checked by daily use.

`tests/live/test_codex_login.py` says "Only at a release, with the human", but docs/release.md
has no step for it, and with LAD-231 the local `make test-live` left the release altogether.
Wanted: the docstring says it runs only when someone asks, as docs/testing.md already does;
no release step.
Found: 2026-11-07, review of branch feature/lad-231-cloud-live-tests (LAD-231).

## Kilo and OpenCode agents are not resumed after a transient API error, and an error with no idle is taken for the next turn's

Size: S/M. Why here: a Kilo or OpenCode worker whose turn ends on an overloaded API stays
idle until the supervisor acts, where a Claude agent is resumed by LADO, and the live tests
flake on it; once errors resume a turn, a stale error becomes a false resume, so both are
one pass over the plugin.
The plugin passes only the error's class name and message (`APIError`, `UnknownError`), so
an overloaded server and a refused key look alike, and the opencode_family provider never
sets `Event.transient`. Which errors reach `session.error` at all is not checked: OpenCode
may retry retryable requests itself.
The plugin keeps a `session.error` until the session's next `session.idle` (or
`session.compacted`). Kilo 7.8.3 and OpenCode 1.18.34 also publish `session.error` without
an idle after it, e.g. when a `promptAsync` fails (the plugin's own hand-over of the queue)
or a subagent tool's agent is not found; the next normal turn end then carries that error.
Wanted: check by hand which errors of Kilo and OpenCode end a turn, and mark the ones that
pass by themselves `Event.transient` in the provider (e.g. by the APIError's status code).
Wanted: an error only goes with the idle that ends the turn it happened in (e.g. dropped at
the session's next `busy` status), checked on both CLIs.
Found: 2026-10-07, design of run feature/turn-resume.
Found: 2026-10-06, feature/agent-liveness (read in their bundles).
Seen again 2026-10-07 in the OpenCode live test (verify of fix/integration-fix2): w1's turn
ended twice on `UnknownError: ... [503] Upstream error from Nvidia: Service temporarily
overloaded`, not resumed; passed the third time. The live test cannot tell a model outage
from a LADO failure.
Again at the release of 0.29.0 (2026-10-08): `test_an_agent_sees_the_image_the_human_attaches[opencode]`
failed twice in a row on `[503] Upstream error from Nvidia: Service temporarily overloaded`
after colour.png; released on the human's decision (no provider change in 0.29.0).
Next: a tracker task when the human asks.

## A render error anywhere in the web UI, or a chat address with a broken %-code, blanks the whole page

Size: S. Why here: one failing component (a field the server answers otherwise, a chunk gone
after an update) leaves an empty page and nothing in LADO's error journal; a hand-made or
damaged chat link does the same.

The web UI has no error boundary but the first-run guide's (`web/src/guide/mount.tsx`,
`Contained`, LAD-311), and the router no `errorElement`: React unmounts the whole tree on an
error in any render.
`web/src/Chat.tsx` reads its anchor with `decodeURIComponent(hash.slice(1))` unguarded:
`/sessions/<name>/activity#%E0%A4%A` throws `URIError` during render's effect, and with no
error boundary the app goes blank. Agent CLIs' `#<cli>` met the same (LAD-238, review F2) and
now treats such a hash as an unknown anchor.
Wanted: a boundary around each page (the Shell's `Outlet`) and the frame's own parts that
shows a line with Reload and keeps the rail, with a vitest of a page that throws.
Wanted: the chat treats a broken hash as an unknown anchor too, with a vitest case.
Found: 2026-11-25, branch lado/lad-311/task-lad-311 (LAD-311, review round 1).
Found: 2026-11-08, branch lado/lad-238/task-lad-238 (LAD-238 review, round 1).

## Kit checks: what `lado kits check` reports and where

Why grouped: each is about the kit checks: false or missing findings, findings shown only in one command, commands not checked before a start

### `lado kits check` calls `${KIT_DIR}` in an MCP server's command a hardcoded path (P2)

Size: S. Why here: a kit that follows the documented form (README before 0.36, the Kits
guide) fails its own CI.
`kits.lint` checks each MCP server's `command` and `env` as `_load_mcp` stored them, with
`${KIT_DIR}` already replaced by the kit's absolute folder, so `HARDCODED_PATH` matches it:
`command: ["${KIT_DIR}/bin/db-mcp"]` gives `hardcoded path "/.../my-team/bin/db-mcp"` and
exit 1. The role's prompt is checked from the raw file and does not have the problem.
Wanted: lint the MCP servers from the raw frontmatter, as the prompt, so only a path
written into the kit is reported.
Found: 2026-10-12, build of fix/lad-16-kits-guide (checking the guide's examples).

### A kit's lint problems are seen only by `lado kits check` (P2)

Size: S. Why here: the user never learns of an endless loop in a flow.

`kits.lint` (hardcoded paths, and now the flow graph rules: traps, unbounded cycles, needs
that never come before) runs only in `lado kits check`. `lado kits add` / `update` (whose
`Install` already carries `warnings`), `lado start` and the UI's Kits page do not show them,
so the user of an installed kit never learns that one of its flows can loop forever.
Wanted: show `kits.lint` and `kits.warnings` lines at add/update, at start (stderr) and on
the Kits page, from the same two calls.
Found: 2026-10-06, design of the flow graph checks.

### The commands of a kit's MCP servers are not checked before a start (P2)

Size: S. Why here: a kit whose MCP server runs through `uvx` or `npx` gets an agent without
that server when the command is missing, and nobody hears of it until a tool call.

`expects.commands` (0.30) is checked on the agents' PATH at start, resume and spawn
(`runtime._check_commands`), but an agent's MCP server command (`mcp.command[0]` in its
frontmatter) is not: the agent's CLI only fails to connect it. The command is in the kit
already, so the kit's author should not have to list it again in `expects.commands` (the
Kits guide, docs/kits.md, says to, for now).
Wanted: the same check (`kits.missing_commands`, the same error) also takes the first word
of each MCP server's command of the agents a launch starts, not only `expects.commands`.
Found: 2026-10-08, run feature/expects-commands (architect's review).

## Codex gives its agents screens and tools LADO does not set

Why grouped: Codex's own defaults (an upgrade screen, worktree tools, MCP resources) reach LADO's agents

### A Codex agent on gpt-5.6-sol stops at "Meet GPT-6 Sol" (P2)

Size: S. Why here: every Codex agent of a user whose model is gpt-5.6-sol needs a hand in
its terminal before its first turn.

Codex 0.162.0 with `model = "gpt-5.6-sol"` opens its TUI on a model-upgrade screen ("Meet
GPT-6 Sol", 1. Try new model, 2. Use existing model) before any input, in each new agent's
home: where Codex keeps the answer is not checked, and LADO carries only the model settings
(`codex.CARRIED`) into an agent's config. LADO shows the agent as waiting for an answer in
its terminal 30 s after the start. Seen in a smoke run of a LADO Codex session with that
model (the smoke of LAD-167 uses gpt-6-sol for it). Wanted: the agent starts with no such
screen (Codex's own way to mark the notice seen, carried or set), with a smoke test on
gpt-5.6-sol.
Found: 2026-11-01, branch lado/lad-167/task-lad-167 (LAD-167).

### Codex agents have Codex's own worktree tools (P2)

Size: S. Why here: a worker can make a git worktree LADO does not know of.
Codex 0.162's `worktrees` feature (on by default) gives the TUI an MCP namespace
`codex_worktrees` with `create_worktree`, which makes a managed git worktree of the repository
(seen in the request's tools, feature/stable-local-live). LADO switches it off only for a
read-only agent; a worker may still make one besides its LADO worktree.
Wanted: `features.worktrees = false` for every Codex agent, as `multi_agent`, if no agent needs it.
Found: 2026-10-11, implement of feature/stable-local-live (hand check of Codex's tools).

## One failing step of the session loop's sweep stops the whole session's pass

Size: S. Why here: one agent's error leaves every agent of the session without the loop's
retries and hand-overs, silently, until its cause goes.

An exception in `runtime.sweep` for one agent ends the session loop's whole pass, as
`state.take_resume` raised on every pass for a database from before 0.7.0 (LAD-156): no
agent of the session gets its unconfirmed messages retried or its queue handed over while
the cause stays. The traceback goes to `~/.lado/loop.log` and the error to LADO's error
journal (once while it repeats), but the pass still stops.
Wanted: each agent's steps of the pass guarded and the pass going on to the other agents,
with an integration test.
Found: 2026-10-26, manual check of 0.43.0rc2, LAD-156.
Belongs with: M2a-6 of LAD-349 (the session passes in the server, a thread per session).

## The agents' environment: what leaks in and which PATH counts

Why grouped: each is about the environment an agent or LADO's own process gets from the user's shell, home or a parent agent

### A parent OpenCode or Kilo agent's variables reach the agents started from its shell (P2)

Size: S. Why here: a nested CLI's hooks report as the outer agent; parity with Claude (tmux.py:27-34 knows only Claude's variables).

`tmux._INHERITED_AGENT_VARS` and `_INHERITED_AGENT_PREFIXES` drop only Claude Code's
variables. An OpenCode or Kilo agent's `OPENCODE_CONFIG_CONTENT` / `KILO_CONFIG_CONTENT`
(the whole config, with hooks `--session … --agent …`) and `*_DISABLE_AUTOUPDATE` go on to
an agent started from its shell with `LADO_AGENT_ENV=inherit` (the tests), and to an
`opencode` or `kilo` the agent runs itself: that nested CLI's plugin would report hooks as
the outer agent. Under `LADO_AGENT_ENV=inherit` they also reach the agents of a session an
OpenCode or Kilo supervisor starts with `start_session` (its `lado mcp` has them; LADO's
own identity variables are dropped since feature/session-start-tool).
Wanted: drop the OpenCode family's agent variables as Claude Code's are, with a unit test in
test_tmux / agent_env.
Found: 2026-10-05, review of feature/opencode-provider (Found on the way).

### `lado doctor` looks for the agent CLIs on its own PATH, not the agents' (P2)

Size: M. Why here: onboarding: the UI suggests a provider whose start then fails.

`lado doctor` checks `claude`, `kilo` and `tmux` with `shutil.which` in its caller's
environment, while agents now run with their login shell's PATH (`agent_env.resolve`); a
CLI found by one may be missing for the other. The UI's New session window shows the same
check (`GET /api/providers`, `doctor.provider_status` with the server's PATH), so it can
offer a provider whose start then fails with "not on the agents' PATH", or the other way.
Since there is no default provider, the window's suggestion (`FolderInfo.provider`,
`runtime.suggested_provider` with the server's `shutil.which`) has the same gap: it may
suggest "the only one installed" that the agents' PATH lacks, or none where `lado start`
(which looks on the agents' PATH) would choose one; the start then refuses loudly.
Wanted: doctor looks the agent CLIs up on the resolved environment's PATH too and says
where they differ.
Found: 2026-10-04, fix/agent-env; the UI's case in feature/launch; the suggestion's in
feature/no-default-provider.
Belongs with: M2a-12 of LAD-349 (the server as a background service with a short PATH): due before it or in it.

### A login shell that starts tmux from its startup files breaks the agents' environment (P3)

Size: XS. Why here: only a paragraph of docs; the error is already loud.

Startup files that start or attach tmux when `$TMUX` is unset (`[ -z "$TMUX" ] && exec tmux`,
oh-my-zsh's tmux plugin with autostart) make `$SHELL -ilc` fail without a terminal, so every
`lado start` and spawn stops with the shell's error. The error is loud and names
`LADO_AGENT_ENV=inherit`, but does not say why.
Wanted: a paragraph in docs/design/agents.md (or the FAQ) names this case and how to guard
it in the rc file (for example, skip the autostart when the shell is not interactive on a
terminal); no `lado doctor` hint.
Found: 2026-10-04, review of fix/agent-env.

## The Flows tab and Activity load every note and run event of the session

Size: M. Why here: 1.7 MB and growing; one fix (cursor paging) for two lists of the same store.

`GET /api/sessions/{name}/notes` returns all notes of all runs of the session with their
bodies: 1.7 MB for session `lado` on 0.18.0, and it only grows, as messages did before
feature/chat-paging. The Activity feed (Layout task) loads `GET …/events` whole on each
reset the same way, and the store keeps them all. A long session (dozens of runs) makes
every reconnect load and re-render all of it, while the human looks at the last screen.
Messages are paged since feature/chat-paging (86ae3cc: `MessagePage`, `watchMessages` in
`web/src/live.ts`); notes and run events are not (`live.ts` loads both whole).
Wanted: notes and run events in windows with a cursor, as the chat's messages
(`watchMessages`): the latest N with "load earlier" (`?before=<id>&limit=`), or a window
the feed asks for as it scrolls, notes per run or by pages; the store's lists keep only
what was loaded.
Found: 2026-10-03, implement of feature/ui-layout; 2026-10-05, feature/chat-paging (design).

## Two Claude Code smoke tests run past the 60 s a smoke test may take

Size: S. Why here: each smoke test should stay under 60 s by `--durations` on Linux and
macOS, and these two make every smoke cell of Claude Code slow.

`tests/smoke/test_smoke.py::test_a_provider_s_refusal_ends_a_claude_agent_s_turn_within_its_repeats`
takes about 155 s as `[401-claude]` and about 79 s as `[429-claude]`, in LADO's container
and in main's CI alike (Linux 155.30 s and 78.97 s, macOS 158.6 s and 91.7 s), unchanged by
the task that found it. Wanted: where the time goes (Claude Code's own repeats with backoff,
a wait of the test), then each under 60 s, with the durations shown.
Found: 2026-11-29, branch lado/lad-321/task-lad-323 (LAD-323, review round 1).

## Phone, tablet and narrow-window layout

Why grouped: each is a layout gap when the window is small or the on-screen keyboard is open

### On a phone the expanded terminal and the menu's drawer ignore the visible part of the window (P2)

Size: S. Why here: LAD-109 sized the app by `window.visualViewport`, but the overlays
fixed to the layout viewport still reach under Safari's bottom bar or the keyboard; not a
regression, they did so before.
The expanded terminal (`.terminals.expanded`) and the drawer (`.rail[data-open]`) are
`position: fixed` against the layout viewport, so with the on-screen keyboard open or
under Safari's bottom bar their bottom can be hidden. Wanted: they take their height and
top from `--phone-height`/`--phone-top` as the app does, with a UI test on a fake
`visualViewport` (`tests/ui/test_phone.py`'s `FAKE_VIEWPORT`).
Found: 2026-10-19, review of hotfix/lad-109-phone-bottom-cut.

### On a phone the composer lies over the waiting card's tabs when its keyboard opens (P2)

Size: S. Why here: the human writes to the supervisor with a card waiting and sees the
card's tabs covered; the card's own fields were fixed by LAD-126, the composer's were not.

With the keyboard opened from the composer, the session's chat keeps about 250 px (402×874
with 400 px visible): the feed keeps its least 160 px, so the card, at most half the
chat, is squeezed and the composer is drawn over its tabs. LAD-126 left this case out of
its scope (proposal, Out of scope).
Wanted: with the composer focused on a phone the card yields cleanly, e.g. minimized to
its tabs, or the feed's least height lowered, so nothing overlaps.
Found: 2026-10-22, hotfix/lad-126-phone-card-keyboard.
Belongs with: the expanded terminal's entry above: the same screen, the same `visualViewport`
mechanics and the same UI test on a fake viewport, so both are best fixed together.

## An agent that ends by itself: lost output, dead controls

Why grouped: both follow an agent's CLI exiting on its own: its last screen is lost, the UI still offers actions

### Keep a crashed agent's last output (P2)

Size: M. Why here: decided with the human (feature/agent-liveness, 2026-10-06): the window
of an agent that ended by itself closes as before; a live-test flake waits for it too.

When an agent's CLI crashes, its window closes with it, so what it printed last (the
error, a stack trace) is lost; `lado ls` only says "its window closed without a
session-end hook". The live tests meet the same: in `make test-live PROVIDER=claude`,
`test_worker_does_a_task_reports_and_gets_a_message`, w1 (haiku, bypassPermissions, in a
worktree of the trusted live repo) was spawned at 19:51:47 and its window closed by
19:51:51 with no hook at all (`ended: its window closed without a session-end hook`). The
same launch by hand ran, and the rerun passed. The evidence keeps no screen of a window
that is gone, so why the CLI exited is not known.
Wanted: keep the last screen of a window whose process ended by itself (e.g. tmux
`remain-on-exit` with a `pane-died` hook that saves it to the agent's config folder, then
closes the window; `logins.py` already uses `remain-on-exit` for login windows), on top of
the session loop's window check, and show it with the reason. The live tests' evidence
keeps it too, and the cause of that flake is then found.
Found: 2026-10-06, design of feature/agent-liveness; 2026-10-06, live tests of run
feature/trust-dialog.
Next: a tracker task when the human asks.

### A stopped agent's page offers Write and Open terminal (P2)

Size: S. Why here: more agents end up `stopped` now (feature/agent-liveness), and both actions fail for them.

On the Agents tab, an agent in `stopped` (its process ended by itself) still has "Write to
<agent>" with its composer and "Open terminal", though a message to it is refused ("no
running agent") and it has no window.
Wanted: for a stopped agent the composer and Open terminal are off or hidden, with a hint
that Finish… comes next.
Found: 2026-10-06, review of feature/agent-liveness.

## The human cannot start a worker or cancel a run

Size: M. Why here: a run led by a read-only lead, or whose lead is gone, moves only by
`lado flow-set` or waits; after the upgrade to 0.27 an open run of a flow with `needs`
cannot be read and moves only by the supervisor.

`spawn_worker` and `flow_cancel` are only the supervisor's MCP tools: no `lado` command and no
UI endpoint (cli.py, app.py). A read-only lead has neither (`mcp_server.COMMAND_TOOLS`), so
LADO's messages to it can name only `lado flow-set` and `lado stop` for a step that needs a
worker (runs.py, `_waits_for_human`). A run whose flow snapshot cannot be read
(`runs.SnapshotError`; also an open run of LADO 0.26's `needs` after schema 23) moves only
by the supervisor's `flow_cancel`: `lado flow-set` and `lado answer` refuse, and the UI has
no cancel. The human has to ask the supervisor, which may itself be down.
Wanted: the human starts a run's worker and cancels a run from the CLI (e.g. `lado cancel
<session> <run>`) and the run's page in the UI, through the same core as the tools; the
cancel works on a run whose flow cannot be read too. The read-only lead's texts then name
them, in one place.
Found: 2026-10-08, feature/flow-inputs (design, Q8); 2026-10-11, architecture review of
feature/stable-local-live.
Next: a tracker task when the human asks.

## The OpenCode-family plugin swallows the failures of its own hook commands

Size: S. Why here: a hook command that cannot start or fails leaves no trace; the agent's status or queue then waits for the sweep or the human.

`opencode_plugin.js` runs `lado hook <event>` through `run`, which resolves "" on a spawn
error or a failing process: a `session.idle` hook that cannot run hands over nothing, a
`chat.message` one confirms nothing, and nothing says why. Since feature/delivery a failed
`promptAsync` is reported with `plugin.error` (hooks.log). Wanted: `run`'s failures go
through `plugin.error` too (a spawn error, a non-zero exit with the end of its stderr),
without a loop when `plugin.error` itself cannot run.
Found: 2026-10-06, architect's review of feature/delivery.
Belongs with: M2a of LAD-349 (`lado hook` goes through `lado server`, a new way to fail).

## Agents' questions to the human (ask_human)

Why grouped: both about ask_human: one question per card and its doc's wording

### `ask_human` asks one question, so a round of several comes to the human as plain text (P2)

Size: M. Why here: friction for the human at every design round; nothing is lost.

A design round of six questions (feature/turn-resume) went to the human as one text message,
since `ask_human` holds one question with its choices: six questions would be six cards in
a row, each answered on its own. The human asked why there were no buttons.
Wanted: one question card in the UI's chat with several questions, each with its own choices
and free answer, answered at once (an extension of `ask_human`, one message back to the agent).
Found: 2026-10-06, design of run feature/turn-resume, by the human.
Next: a tracker task when the human asks.

### ask_human's doc calls a multi-line answer's body a comment (P2)

Size: XS. Why here: agents read the tool's doc as the contract; a one-line fix.
`src/lado/mcp_server.py` (`ask_human`) says `"Answer to #<id>: ..." or "Dismissed #<id>",
either with the human's comment as its body when they wrote one`; for an own answer of
several lines the body is the whole answer (`runtime._human_text`), not a comment.
Wanted: e.g. `"Answer to #<id>: ..." (a long answer whole, or the comment on a choice, in
the body) or "Dismissed #<id>" (the human's comment, if any, in the body)`.
Found: 2026-10-10, review of feature/question-answer (Minor 1).

## Images over the limits are named, not resized; more than 20 large images can break an agent

Size: M. Why here: a retina screenshot is often over 2000 px a side, and the API's tighter rule turns a working agent into one whose every turn fails (architecture review of feature/chat-attachments, Minor 6).
`read_artifact` shows an image only up to `artifacts.IMAGE_LIMIT` (3.75 MB) and
`IMAGE_MAX_SIDE` (8000 px); a larger one gives its facts and "not shown". Claude's API also
refuses any image over 2000 px a side once a request holds more than 20 images, and an
agent's whole conversation is sent with each request: after about 20 large screenshots
read, every later turn of that agent may fail.
Wanted: LADO scales an image down (before the upload in the browser, or in
`read_artifact`) to fit the limits, and past 20 images in an agent's conversation to
2000 px a side; or it says so before the agent reads one more.
Found: 2026-10-08, design and architecture review of feature/chat-attachments.
Next: a tracker task when the human asks.

## CHANGELOG.md conflicts when parallel branches add a line

Size: S. Why here: each such merge goes back to implement for a one-line fix.
Branches append lines under the same `## X.Y.Z (unreleased)` heading, so merging main into a
run's branch conflicts there (feature/argv-prompt and main both added one to 0.30.1).
`.gitattributes` has `merge=union` for BACKLOG.md only.
Wanted: CHANGELOG.md merges such additions without a conflict (e.g. `merge=union` too,
checking that a release's dated heading still merges right).
Found: 2026-10-08, merge of main into feature/argv-prompt.

## A background subagent's hooks are taken for the main agent's: a dialog's wait cleared, `seen_at` kept fresh

Size: M. Why here: pre-existing, but background subagents make it common; both symptoms
need the same first step.

LADO does not tell a Claude subagent's hooks from the main agent's (no `agent_id` handling
in hooks.py, agent_api.py or providers/claude.py). Two symptoms:
- A background subagent can open a permission dialog (`PermissionRequest`, the agent
  `waiting`) while the main turn still runs. That turn's `Stop` then sets the agent idle (now
  `background`) and drops `waiting_for`, though the dialog is still on screen, and
  `hand_over` types the queue into it: the dialog takes the text, and the retries follow.
- Every hook calls `state.seen`, a background subagent's async `PostToolUse` too, so
  `runtime._plan`'s "no hook since the paste: type it again" rarely holds for an agent whose
  subagents work. A typed message a dialog swallowed then goes to `failed` after its delays
  instead of being typed again (it still fails loudly).
Wanted: tell a subagent's hooks from the main agent's (does the payload carry `agent_id`?
check by hand); then keep a subagent's dialog wait across the turn's end, and count only
the main agent's hooks as a sign that it took input (or find another sign of a swallowed
paste).
Found: 2026-10-09, architecture review of feature/background-status.
Next: a tracker task when the human asks.

## Agents' instructions and LADO's messages contradict their role

Why grouped: the texts LADO gives a lead or worker name tools, duties or a "you" that do not fit its role, and models follow them

### LADO's messages and instructions to a lead or worker read as orders its role does not have (P2)

Size: M. Why here: weak models follow them against their role; the root of the passive live
supervisor's breakage. The parts are small, so they are better done together.
LADO's lines to a lead that is not read-only say "Start one with spawn_worker", "Merge the
branch". SUPERVISOR_INSTRUCTIONS and FLOW_INSTRUCTIONS (runtime.py) list spawn_worker,
finish_worker and the flow tools also to a read-only supervisor, which has none of them:
READ_ONLY_INSTRUCTIONS switches them off only after. A passive supervisor on qwen3-coder
followed such orders in 6 of 10 runs. In the same way a read-only role's worker (a run's
reviewer) gets `runtime.WORKER_INSTRUCTIONS` or `RUN_WORKER_INSTRUCTIONS` with `COMMIT_RULE`
("Commit your work on that branch, unless your task says otherwise …"), then
`READ_ONLY_INSTRUCTIONS` ("no commits"); no harm is known, as the read-only paragraph wins,
but the model gets two rules that contradict each other in a row.
When the human writes to an agent, the lead gets the one-line copy `human wrote to <agent>:
...` "for your information". The live tests' read-only passive supervisor on
qwen3.5-35b-a3b takes it as its own task: it reads the attached image with read_artifact and
sends `red` to the human itself (OpenCode, 6 of 6 recorded image runs in implement, once in
verify), while w1 answers too, so the human is answered twice and the model loaded twice.
SUPERVISOR_INSTRUCTIONS already says plainly not to pass it on and not to answer it.
Wanted: LADO's messages to the lead state facts ("step x needs a developer"); a read-only
agent's prompt is built without the parts it cannot use (the lead's tools, `COMMIT_RULE`),
with a unit test of its prompt; the copy of the human's message says plainly that the
agent answers, or the live test fails on a lead's message to the human that answers the
human's message to w1.
The live flow test shows the same: at `runs.start` the read-only lead gets "step step needs
a worker. Your role is read-only: you cannot start a worker. The run waits at step until the
human moves it on with `lado flow-set ...`", and in the same second the test starts w1
itself with `runs.spawn_worker`, a path no human has ("The human cannot start a worker or
cancel a run"). The message is dropped only if still pending; once handed over, the lead
told the human `Flow requires human action - cannot spawn workers in read-only mode`
(Codex, verify run 3).
Wanted: once the human can start a worker, the text names that way and the live test uses it;
until then the test could start the run's worker before the lead's turn, or tolerate it.
Found: 2026-10-11, design of feature/read-only-roles; 2026-10-11, implement and verify of
feature/stable-local-live; 2026-11-14, branch lado/lado/task-lad-173 (LAD-173 review,
round 1).
Partly fixed: LADO's run messages to a read-only lead (a step that needs a worker, a run's end that kept its branch, a resume, a worker that stopped) name what waits and the human's ways only (feature/stable-local-live).

### Two misleading texts: a resume problem's "you" and `deny_edit_tools` (P3)

Size: XS. Why here: wording only, left open by the review of feature/stable-local-live.
`runs.py:464` says "neither you (read-only) nor lado flow-set can move it", which reaches
the human's stderr through `cli.py:57`, where "you" reads as the human. The comment on
`Capabilities.deny_edit_tools` (`providers/base.py:92`) reads as unconditional, though for
Codex the claim depends on the model.
Wanted: the resume text names who it means; the comment says where the claim depends on the model.
Found: 2026-10-11, review of feature/stable-local-live (Minor, left open).

## The chat does not stay at the bottom when its last entry grows in place

Size: S. Why here: no CI failure shows it, but a reader at the bottom loses the end of a
growing entry.
The chat's scroll rule (`web/src/Chat.tsx`) follows the feed to its end only when a new last
entry comes (a new key). When the last entry grows where it is (a run group that gets its
next move, a gate's line that gets its answer and comment), the feed does not scroll, and
the new lines sit below the fold.
Wanted: a reader at the bottom stays at the bottom when the last entry grows too.
Found: 2026-10-14, feature/lad-44-flake-races (design).

## tmux edge cases: window and session names

Why grouped: both are about how LADO names or finds tmux windows and sessions

### The hints to kill a window or a session by hand match by prefix (P2)

Size: S. Why here: only a failed kill prints them, and only a session already gone is at risk.

`runtime.finish_worker`'s hint (`kill-window -t <session>:<worker>`) and `runtime._mark_stopped`'s
(`kill-session -t <session>`) name their targets without `=`. tmux then matches by prefix: with
`lad` gone, a human who pastes the hint kills a window or the whole of a running `lad-1`. Wanted:
both hints print `=<session>:=<worker>` and `=<session>`, as `tmux.py`'s own calls do.
Found: 2026-11-07, review of branch hotfix/lad-227-stopped-session-delivery (LAD-227).

### `tmux.window_names` splits window names at spaces (P3)

Size: XS. Why here: the same split `list_windows` had, fixed there in feature/agent-liveness.

`tmux.window_names` (used by `kill_window` and the UI terminal's check) splits tmux's list
on any whitespace, so a window the human named `w1 notes` on LADO's server reads as a window
`w1`: `kill_window` then tries a window that is not there, and the terminal check takes a
gone agent's window for present.
Wanted: split by lines, as `list_windows` does.
Found: 2026-10-06, review fix of feature/agent-liveness.

## A worktree git no longer knows is taken as present

Size: S. Why here: only a `git worktree prune` or a `git gc` that prunes, or a hand
removal of `.git/worktrees/<name>`, makes it. A container whose paths the host does not
have makes it ordinary: the host's git sees such a worktree as `prunable`
(docs/research/docker-install.md, H6).

`runtime.gone` judges a worktree by its folder only. A folder git no longer knows (`git
worktree prune` with the folder unreadable, its `.git` file deleted) is not gone to it, so
`remove_work` calls `git worktree remove`, and git refuses: `fatal: '<path>' is not a
working tree`. `lado finish`, `finish_worker` and a run's end fail on it. The folder sits
inside the session repo (`.lado/worktrees/...`), so `git -C <folder> status` also reads the
session repo's own changes as the worker's.
Wanted: a worktree counts as there only when `git worktree list --porcelain` names it (or
its `rev-parse --show-toplevel` is the folder itself), else as gone. Its folder is left for
the human, or removed after LADO's usual check for uncommitted work.
Found: 2026-10-11, implement of fix/run-end-pushed-branch; 2026-10-14, review of
lado/lad-52/task-lad-52.

## The API's `core` helper and the session endpoints let tmux and other core errors through as a 500

Size: S. Why here: the UI hides the real cause (a missing tmux, a gone window) the CLI now
names; one fix for all.

`server/app.py` `core()` catches only `LadoError` and `ArtifactError`, and the session
endpoints only `LadoError`, `KitError` and `ModelRefused` (the `KitError` was fixed for
`POST /api/sessions` and resume in feature/kit-manifest-v2). A `tmux.TmuxError` is a
`RuntimeError`, not a `LadoError`, so it is a 500 "Internal Server Error" without its
reason:
- `POST /api/sessions` and `POST /api/sessions/{name}/resume`: a `TmuxMissing` (tmux not
  on the server's PATH) from `start_session`; the notes of a failed undo (`runtime._undo`,
  also on a `LadoError`) are not in the 400 either.
- `POST /api/sessions/{name}/messages`: `runtime._deliver` refuses a `TmuxError` only when
  the session ended (LAD-227). With the session running and the agent's window gone,
  `tmux.send_text` fails with `can't find window` and the error goes on. Rare: it needs an
  agent's window closed in a session that runs, and lasts only until the loop's window
  check drops the message and tells.
Wanted: one error type for what the core refuses, or `core()` and the endpoints map each
known one (`TmuxError` too) to a 400 with the error and its notes, as `cli.py` prints them;
a gone window's refusal in plain words names the agent, with the message's fate left to
the loop's check.
Found: 2026-10-04, feature/kit-manifest-v2 (implement); 2026-10-06, fix/tmux-missing-rollback;
2026-11-07, design of branch lado/lad-224/task-lad-227 (LAD-227).

## One search for every tab of a session

Size: M. Why here: the human's wish (2026-10-07); today only the Flows overview has a search
in the tab bar, and Agents keeps its own search above its list.

The session's tab bar has a magnifier at its right end (`Find` in Sessions.tsx), shown for
the tabs in `FINDS`, now only the Flows overview, writing the address's `?find=`.
Wanted: one search for Flows, Agents, Activity and Artifacts in that same place and
parameter: each tab gets an entry in `FINDS` and reads `?find=`, and Agents' ListPage drops
its own search field.
Found: 2026-10-07, feature/flows-list-states (design).
Next: a tracker task when the human asks.

# P3: maybe never

## A swallowed message's retry is pasted into a line the human has started typing

Size: M. Why here: a product problem the integration test showed.

The sweep types a swallowed message again without regard to the agent's input line: in
`test_a_swallowed_message_is_typed_again_after_a_hook_of_its_agent` the screen showed the
human's `sleep 0` and the re-pasted `[from w1] report` in one input line, so the agent saw
only `sleep 0` and the message was lost. A human who types into an agent's terminal can meet
the same (how often is not known).
Wanted: the retry never types into an input the human has just typed into.
Found: 2026-10-02, `make check` in fix/live-loop-reason; again 2026-10-07 (feature/turn-resume).
Partly fixed: the test waits for the human's line to be submitted and its hooks before the retry, so it no longer flakes (fix/test-timers).

## Local test runs differ from CI and from each other

Why grouped: each makes a test's result depend on the machine, its HOME or another run instead of the code

### UI e2e screenshots of parallel runs overwrite each other (P3)

Size: XS. Why here: the reviewer sees another build's screenshots, which hurts the review.

Every `make test-ui` / `make check` writes to the same `<temp dir>/lado-ui-shots/<test>.png`,
whatever worktree it runs in. When a developer and a reviewer (or two runs) test at once,
the folder holds a mix: a screenshot of the old rail showed up after the new code had passed
the same test. The reviewer can look at the wrong build's screens.
The same on 2026-10-05: a run of feature/flows-tab-redesign showed the old Flows page from
another worktree. The `shot` fixture (`tests/ui/conftest.py`, `SHOTS`) writes there.
Wanted: a folder per worktree or per run (e.g. named after the branch or a hash of the
repo path), printed by the tests, so each report names its own screenshots.
Found: 2026-10-03, implement of feature/ui-layout (the rail change); 2026-10-05,
feature/flows-tab-redesign (developer).

### `make browser` installs Chromium without its system libraries (P3)

Size: XS. Why here: a fresh Ubuntu (or WSL) cannot run `make test-ui`/`make check`.
`make browser` runs `playwright install chromium` without `--with-deps`, which CI adds; on a
fresh machine Chromium does not launch (libnss3 and others missing).
Wanted: a sentence in docs/testing.md: on a fresh Linux run
`uv run playwright install --with-deps chromium` (today it names `--with-deps` only for CI);
no new Makefile target.
Found: 2026-10-10, read-only Windows/WSL audit (session lado-windows).

## A failed `_add_agent` in spawn_worker leaves the worktree and branch

Size: S. Why here: a spawn that fails after `git worktree add` leaves a worktree, a branch or a `starting` row behind; the rollback added in fix/tmux-missing-rollback does not cover these steps yet.

In `runtime.spawn_worker` the `git worktree add` and `_add_agent` calls stand before the
`try` whose `_undo` rolls back. If `state.add_agent` fails (two spawns of one name racing past
the `taken` check, a locked database), the worktree `lado/<s>/<name>` and its branch stay, and
the next unnamed spawn picks `-2`; if `add_event` fails after `add_agent`, an agent row stays
`starting`.
Wanted: these steps run under the same `_undo`, so the rollback covers everything the spawn did.
Found: 2026-10-06, review of fix/tmux-missing-rollback.
Belongs with: M2a-10 of LAD-349 (`spawn_worker` moves into the server and its start is rewritten).

## A content address's error responses lack the sandbox header

Size: XS. Why here: a Minor finding of the review of feature/artifacts-ui; a hardening point.

The content address's errors (500 for missing content, 404 from `known_record`,
src/lado/server/app.py) carry `nosniff` but not `Content-Security-Policy: sandbox`.
Wanted: every response of a content address carries the sandbox header, errors too.
Found: 2026-10-07, review of feature/artifacts-ui.

## An empty LADO_RETRY_DELAYS silently means the production delays

Size: XS. Why here: a review's Minor finding; a silent fallback, nothing wrong in production.

`runtime.retry_delays_from` takes `value or "15,30,60"`, so `LADO_RETRY_DELAYS=""` silently
means the production delays (before, it failed at import), while `LADO_LOOP_INTERVAL=""` is
refused.
Wanted: `"15,30,60" if value is None else value`, and "" refused, with a test.
Found: 2026-10-07, review of fix/test-timers.

## The web UI's main bundle is over Vite's 800 kB warning

Size: XS. Why here: every `make web` warns, so the warning no longer tells anything.
`make web` prints `(!) Some chunks are larger than 800 kB after minification`: `index-*.js`
is 886.64 kB on main (gzip 251.83 kB) and 924.84 kB with remark-gfm (gzip 262.94 kB).
Wanted: raise `build.chunkSizeWarningLimit` in `web/vite.config.ts` on purpose, with a
comment on the bundle's size then; split it with dynamic `import()` (e.g. the Markdown
renderer and the terminal) only if opening the UI on a phone becomes slow.
Found: 2026-10-08, verify of feature/markdown-render.
