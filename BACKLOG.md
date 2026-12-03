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

## Agents may be asked to read kit files outside their allowed folders

Size: S/M (S to check, M to fix). Why here: a permission dialog stops the agent in mode
default, the UI's default mode.

Two ways a Claude agent may meet a permission dialog in the modes default and acceptEdits
when it only reads a kit's files: `${KIT_DIR}` in an agent's prompt (a role, a kit's leading
supervisor, a lead skill's text) becomes the kit's absolute folder; and the skills LADO
links into `.claude/skills` (`base.link_skills`) point to their folders in the kit or the
git cache, so reading a skill's other files (not loading it) goes to a path outside
`--add-dir`. For Claude that is any kit: installed kits sit in `~/.lado/kits`, the cache in
`~/.lado/cache`, and its `--add-dir` holds only the skills' link folder and `AgentSpec.read`
(the lead's lead-files). Kilo and OpenCode allow reads under LADO_HOME, so for them only a
linked local kit is outside; after M2b, which takes LADO_HOME away from agents, any kit is.
Confirmed live at the manual check of 0.43.0rc2 (2026-10-26): a developer of kit sdlc 0.7.0
on Claude Code in mode default stopped on a permission dialog for
`review-loop/references/lenses.md`, reached through the skill's link into `~/.lado/cache`.
Wanted: give the agent its kits' folders to read (`AgentSpec.read`) or copy what it reads,
as the lead's lead-files are, checked live on Claude and Kilo.
Found: 2026-10-04, design and architect's review of feature/lead-skills.
Fix it before or with M2b: M2b's plan (docs/research/isolation-plan.md) does not cover it.
Next: a tracker task when the human asks.

## `lado kits check` calls `${KIT_DIR}` in an MCP server's command a hardcoded path

Size: XS/S. Why here: users hit it with the documented example: the MCP server of docs/kits.md's
role (`command: ["${KIT_DIR}/bin/db-mcp", ...]`) fails `lado kits check` with exit 1, so a
kit that follows the Kits guide fails its own CI.

`kits.lint` checks each MCP server's `command` and `env` as `_load_mcp` stored them, with
`${KIT_DIR}` already replaced by the kit's absolute folder, so `HARDCODED_PATH` matches it:
`command: ["${KIT_DIR}/bin/db-mcp"]` gives `hardcoded path "/.../my-team/bin/db-mcp"` and
exit 1 (reproduced 2026-12-03). The role's prompt is checked from the raw file and does not
have the problem.
Wanted: lint the MCP servers from the raw frontmatter, as the prompt, so only a path
written into the kit is reported, with a unit test on docs/kits.md's example.
Found: 2026-10-12, build of fix/lad-16-kits-guide (checking the guide's examples).

## CHANGELOG.md conflicts when parallel branches add a line

Size: XS/S (XS the attribute, S the duplicate check). Why here: the most common merge
conflict of the repository; a flow run's merge goes back to implement for a one-line fix.

Branches append lines under the same `## X.Y.Z (unreleased)` heading, so merging main into a
branch conflicts there. `.gitattributes` has `merge=union` for BACKLOG.md only. Of 700
merges into main since 2026-09-01, replayed with `git merge-tree --write-tree`, 96 had
conflicts, 74 of them on CHANGELOG.md, and in 56 CHANGELOG.md was the only file.
Risk: replayed with `git merge-file --union`, 12 of the 74 would differ from what was
committed: both branches edited the same item (e.g. 460ab7f1, "Agent CLI logins in
Settings"), and union keeps both versions silently.
Wanted: `CHANGELOG.md merge=union` in `.gitattributes`, plus a check (in `scripts/` or the
release checks) that fails on an item twice in one section; a release's dated heading
still merges right.
Found: 2026-10-08, merge of main into feature/argv-prompt; counted 2026-12-03 (LAD-348).

# P2: when convenient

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

## Kilo and OpenCode agents are not resumed after a transient API error, and an error with no idle is taken for the next turn's

Size: S/M. Why here: a Kilo or OpenCode worker whose turn ends on an overloaded API stays
idle until the supervisor acts, where a Claude or Codex agent is resumed by LADO, and the
live tests flake on it; once errors resume a turn, a stale error becomes a false resume, so
both are one pass over the plugin.
The plugin passes the error's class name, message and, since LAD-220, its HTTP status
(`errorOf`), which the provider already uses for refusals; but the opencode_family provider
never sets `Event.transient`. Whether an `UnknownError ... [503]` from an upstream carries a
status is not checked; which errors reach `session.error` at all is not checked either:
OpenCode may retry retryable requests itself.
The plugin keeps a `session.error` until the session's next `session.idle` (or
`session.compacted`) and does not look at `busy`. Kilo 7.8.3 and OpenCode 1.18.34 also
publish `session.error` without an idle after it, e.g. when a `promptAsync` fails (the
plugin's own hand-over of the queue) or a subagent tool's agent is not found; the next
normal turn end then carries that error.
Wanted: check by hand which errors of Kilo and OpenCode end a turn, and mark the ones that
pass by themselves `Event.transient` in the provider (5xx and 429 by the status).
Wanted: an error only goes with the idle that ends the turn it happened in (e.g. dropped at
the session's next `busy` status), checked on both CLIs, with a test in `make test-js`.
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

Size: S (the chat's hash XS). Why here: one failing component (e.g. a field the server
answers otherwise) leaves an empty page; a hand-made or damaged chat link does the same.

The web UI has no error boundary but the first-run guide's (`web/src/guide/mount.tsx`,
`Contained`, LAD-311): React unmounts the whole tree on an error in any render. The app
uses `<BrowserRouter>`/`<Routes>`, not a data router, so there is no `errorElement` to set.
The web UI does not send browser errors to the server either, so nothing reaches LADO's
error journal.
`web/src/Chat.tsx` reads its anchor with `decodeURIComponent(hash.slice(1))` unguarded:
`/sessions/<name>/activity#%E0%A4%A` throws `URIError` in an effect, and with no error
boundary the app goes blank. Agent CLIs' `#<cli>` met the same (LAD-238, review F2) and
now treats such a hash as an unknown anchor (`Providers.tsx`, `cliOf`).
Wanted: an error boundary around each page (the Shell's `Outlet`) and the frame's own parts
that shows a line with Reload and keeps the rail, with a vitest of a page that throws.
Wanted: the chat treats a broken hash as an unknown anchor too, with a vitest case.
Found: 2026-11-25, branch lado/lad-311/task-lad-311 (LAD-311, review round 1).
Found: 2026-11-08, branch lado/lad-238/task-lad-238 (LAD-238 review, round 1).

## Codex gives its agents screens and tools LADO does not set

Why grouped: Codex's own defaults (a model-upgrade screen, worktree tools) reach LADO's agents

### A Codex agent on gpt-5.6-sol stops at "Meet GPT-6 Sol" (P2)

Size: S. Why here: every Codex agent of a user whose model has an upgrade in Codex's
catalog needs a hand in its terminal before its first turn.

Codex 0.162.0 with `model = "gpt-5.6-sol"` opens its TUI on a model-upgrade screen ("Meet
GPT-6 Sol", 1. Try new model, 2. Use existing model) before any input, in each new agent's
home; the same comes for any OpenAI model whose catalog entry has `upgrade`. LADO sets
`"upgrade": None` only in the catalog of models on the human's own servers
(`codex.PLAIN_MODEL`) and carries only the model settings (`codex.CARRIED`) into an agent's
config. Codex keeps the answer in config.toml's `[notice]` (its binary has
`model_migrations` and `notice.hide_*_migration_prompt`), which LADO neither carries nor
sets; which key hides this screen is not checked by hand. LADO shows the agent as waiting
for an answer in its terminal 30 s after the start. The smoke tests avoid gpt-5.6-sol
instead of testing it.
Wanted: the agent starts with no such screen (Codex's `[notice]` carried or set), with a
smoke test on a model with `upgrade` in the catalog (the fake endpoint can serve one).
Found: 2026-11-01, branch lado/lad-167/task-lad-167 (LAD-167).

### Codex agents have Codex's own worktree tools (P3)

Size: XS: one line in the shared `features` and the config's unit test. Why here: a worker
can make a git worktree LADO does not know of; no case seen. Best done with the next change
of codex.py.
Codex 0.162's `worktrees` feature (on by default) gives the TUI an MCP namespace
`codex_worktrees` with `create_worktree`, which makes a managed git worktree of the repository
(seen in the request's tools, feature/stable-local-live). LADO switches it off only for a
read-only agent; a worker may still make one besides its LADO worktree.
Wanted: `features.worktrees = false` for every Codex agent, as `multi_agent`, if no agent needs it.
Found: 2026-10-11, implement of feature/stable-local-live (hand check of Codex's tools).

## On a phone the expanded terminal and the menu's drawer ignore the visible part of the window

Size: S. Why here: LAD-109 sized the app by `window.visualViewport`, but the overlays
fixed to the layout viewport still reach under Safari's bottom bar or the keyboard; not a
regression, they did so before.
The expanded terminal (`.terminals.expanded`) and the drawer (`.rail[data-open]`) are
`position: fixed` against the layout viewport, so with the on-screen keyboard open or
under Safari's bottom bar their bottom can be hidden: typing into a terminal on a phone
(e.g. to answer a CLI's dialog) hides the cursor's line. Wanted: they take their height and
top from `--phone-height`/`--phone-top` as the app does, with a UI test on a fake
`visualViewport` (`tests/ui/test_phone.py`'s `FAKE_VIEWPORT`).
Also check: with the keyboard opened from the composer and a card waiting, the composer
may lie over the card's tabs (2026-10-22, hotfix/lad-126-phone-card-keyboard); the waiting
card's phone layout was rewritten in LAD-266, so check it on today's layout first.
Found: 2026-10-19, review of hotfix/lad-109-phone-bottom-cut.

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

Size: XS/S. Why here: more agents end up `stopped` now (feature/agent-liveness), and both
actions fail for them. Best done with the entry above.

On the Agents tab, an agent in `stopped` (its process ended by itself) still has "Write to
<agent>" with its composer and "Open terminal", though a message to it is refused ("no
running agent") and it has no window.
Wanted: for a stopped agent the composer and Open terminal are off or hidden, with a hint
that Finish… comes next.
Found: 2026-10-06, review of feature/agent-liveness.

## The human cannot start a worker or cancel a run

Size: M. Why here: a run led by a read-only lead, or whose lead is gone, moves only by
`lado flow-set` or waits; the UI has no Cancel run.

`spawn_worker` and `flow_cancel` are only the supervisor's MCP tools: no `lado` command and no
UI endpoint (cli.py, app.py). A read-only lead has neither (`mcp_server.COMMAND_TOOLS`), so
LADO's messages to it can name only `lado flow-set` and `lado stop` for a step that needs a
worker (runs.py, `_waits_for_human`). A run whose flow snapshot cannot be read
(`runs.SnapshotError`) moves only by the supervisor's `flow_cancel`: `lado flow-set` and
`lado answer` refuse. The human has to ask the supervisor, which may itself be down. No
built-in kit has a read-only lead; other kits can.
Wanted: the human starts a run's worker and cancels a run from the CLI (e.g. `lado cancel
<session> <run>`) and the run's page in the UI, through the same core as the tools; the
cancel works on a run whose flow cannot be read too. The read-only lead's texts then name
them, in one place. Cheaper after M2a-10 of LAD-349, which moves `spawn_worker` and the flow
tools into the server.
Found: 2026-10-08, feature/flow-inputs (design, Q8); 2026-10-11, architecture review of
feature/stable-local-live.
Next: a tracker task when the human asks.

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
`IMAGE_MAX_SIDE` (8000 px); a larger one gives its facts and "not shown". Neither the
browser nor the server scales an image down. Claude's API also
refuses any image over 2000 px a side once a request holds more than 20 images, and an
agent's whole conversation is sent with each request: after about 20 large screenshots
read, every later turn of that agent may fail. Claude Code 2.1.295 then says `An image in
the conversation exceeds the dimension limit for many-image requests (2000px). Run /compact
...`; an agent does not run `/compact` by itself. Whether Claude Code scales an MCP tool's
image down itself is not checked by hand; if it does, Kilo and OpenCode on Anthropic's
models still have the problem.
Wanted: LADO scales an image down (before the upload in the browser, or in
`read_artifact`) to fit the limits, and past 20 images in an agent's conversation to
2000 px a side; or it says so before the agent reads one more.
Found: 2026-10-08, design and architecture review of feature/chat-attachments.
Next: a tracker task when the human asks.

## A background subagent's hooks are taken for the main agent's: a dialog's wait cleared, `seen_at` kept fresh

Size: M (S once `agent_id` is confirmed). Why here: pre-existing, but background subagents
make it common; both symptoms need the same first step.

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
Claude Code 2.1.295's hook input (the schema in its binary) has `agent_id` and `agent_type`
only when the hook fires from a subagent, none for the main thread.
Wanted: confirm `agent_id` by hand (`PermissionRequest` and `PostToolUse` from a background
subagent); then keep a subagent's dialog wait across the turn's end, and count only the
main agent's hooks as a sign that it took input.
Found: 2026-10-09, architecture review of feature/background-status.
Next: a tracker task when the human asks.

## The API's `core` helper and the session endpoints let tmux and other core errors through as a 500

Size: S. Why here: the UI hides the real cause (a missing tmux, a gone window) the CLI now
names, and logs it as LADO's own bug; one fix for all.

`server/app.py` `core()` catches only `LadoError` and `ArtifactError`, and the session
endpoints only `LadoError`, `KitError` and `ModelRefused` (the `KitError` was fixed for
`POST /api/sessions` and resume in feature/kit-manifest-v2). A `tmux.TmuxError` is a
`RuntimeError`, not a `LadoError`, so it is a 500 "Internal Server Error" without its
reason, and the server's catch-all writes it to LADO's error journal (`telemetry.record`)
as a bug of LADO:
- `POST /api/sessions` and `POST /api/sessions/{name}/resume`: a `TmuxMissing` (tmux not
  on the server's PATH) from `start_session`; the notes of a failed undo (`runtime._undo`,
  also on a `LadoError`) are not in the 400 either: the server passes no `__notes__`.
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
Belongs with: M2a of LAD-349, which sends more of the core through the server: best done
before or in it.

# P3: maybe never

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
