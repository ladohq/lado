# Plan: Session isolation, M1 — Agent API groundwork (LAD-321)

## State
Phase: closed (2026-12-01) · Epic run: epic/epic-isolation-m1 · Branch: base (main) · Report: [report.md](report.md)
In work: none · Accepted by the human at `delivery_ok` (#713) · Open checks: `lado update` from 0.49.0 and back, and an install over a running session — in 0.50.0's release checklist (`docs/releases/0.50.0.md`, 0.50.0rc1); the human releases 0.50.0 as an RC first, tries it on their own LADO, merges other work only after the final (#9765)
OpenRouter budget: $10 for the epic, spent ≈ $0.65 by S5 ($0.349 by S2, S4's live run $0.122, S4's Linux check $0.043 with a first attempt on a key without credits, S5's live run $0.118, S5's Linux check ≈ $0.017); a full run of the three OpenRouter CLIs ≈ $0.11–0.12 (S2: $0.115, $0.107; S4: $0.122), 6–7 min; a Linux manual check with Kilo ≈ $0.02–0.05; S6a spent nothing; S6b ≈ $0.22 (two live runs $0.077 and $0.114, the Linux check ≈ $0.03), so ≈ $0.87 by S6b; S7 ≈ $0.14 (the live run ≈ $0.106, the Linux check ≈ $0.03), so ≈ $1.01 by S7; S8 spent nothing (smoke only); S8b and S9 spent nothing (S9's prototype ran on the fake agent); S10 and S11 spent nothing; S11b ≈ $0.042 (the developer's live run with Kilo; the Linux check on Kilo's free gateway), so ≈ $1.05 by S11b; S12 spent nothing (documents); the runs left: none; every live run and Linux check adds its cost here
Standing rules of the human:
- One step at a time: the next starts only after the previous one merged and passed its manual check (#8915 q1).
- Merge into main only by a pull request with a green `ci-ok` and the human's explicit "merge" (statement).
- Every step leaves LADO working and releasable; no release plan up front; the CHANGELOG line in the step that changes what users see (statement).
- A step that changes how LADO talks to an agent CLI (hooks, `lado mcp`, MCP tools, the agent's environment) gets a live run before its merge: Claude Code on the human's subscription, once per step; the other CLIs on a cheap OpenRouter model; $10 on OpenRouter for the whole epic for now (#8901 q4, #8915 q3, q4).
- A step that changes product code carries a detailed manual checklist, written for an agent on the human's other machine, run on a build of the pull request's branch before the merge, native and Docker installs where the step touches them (#8901, #8915 q5).
- A manual checklist installs the pull request's build from a wheel with the web UI (`make dist`, then `uv tool install --force dist/lado-*.whl`; an install from the git branch has no UI), tells the branch's build from the release by `direct_url.json` or by the step's own behaviour (`lado --version` is the same), and names the version to start from and how to install it (S3's manual check, #9040), and says whether the UI server (`lado ui`) must be restarted after the install (S4's manual check, #9084). Its cleanup leaves the machine as it found it: when LADO_HOME (`~/.lado`) or the `lado` tool did not exist before the check, the checklist removes them too (`lado uninstall`, or `uv tool uninstall lado` and the folder), and the logins LADO took over with them (S6b: the human's macOS kept `~/.lado` with a GitHub login and lado 0.49.0). A session that needs a read-only role uses a one-role local kit with `read_only: true` together with the default kit (`--kit default --kit <it>`), never a kit that needs a tracker (S6b: a lone kit had no `worker` role). The check runs in a trial `LADO_HOME` with its own tmux socket (`LADO_TMUX_SOCKET`) and UI port (`lado ui --port`), so the machine's `~/.lado` is never touched (S7). The trial repository gets its own commit author (`git config user.name` and `user.email` inside it, never `--global`): a new session and a resumed one are refused where nobody signs the agents' commits (LAD-319, LAD-333). An agent the previous release launched writes one `no agent token` line at its first hook event under the new build and one at `lado stop` (S7's checks on both machines).
- A step with a manual check is checked on two machines: the human's macOS with an agent of their choice, and the supervisor's own run of the same checklist on the human's Linux host (user `lado-check`, Kilo or OpenCode on OpenRouter, no Claude or Codex there), written as the run's artifact `linux-check`; everything installed for it is removed after each check, the access kept (#9076, S4). When both checks pass, the supervisor tells the integrator their results with the merge, so the change's manual-check task is ticked (S5: the integrator stopped on it, #9163).
- Review findings go into the next steps; a wrong plan is fixed by a separate docs pull request (statement).
- Every code step (S3–S7) has a negative test seen red first: the call that must be refused is made against the code without the change and seen to pass wrongly, then refused with it (statement, dev plan 1.7).
Last review: 2026-12-01 (S12), base at 56641ed2 (no release since 0.49.0; main's next version 0.50.0)

## Steps

The source of each M1 task's scope is `docs/research/session-isolation-dev-plan.md`, section
3.1 (its line numbers checked against main on 2026-11-27: each step checks them again).
Steps are numbered in the order they run; the M1 task each implements is in its title.

### S1 — The smoke tests reviewed and made to catch breakage
Status: done (LAD-322, PR https://github.com/ladohq/lado/pull/370)
Check: a review document (what each smoke test proves, where it can pass while the path it
names is broken, what M1's hook and MCP changes need from it) attached to the task; every
fix it lists for this step merged with the smoke green in CI on Linux and macOS for all four
CLIs; each fixed gap shown able to fail (the test seen red against a deliberately broken
path, e.g. a hook that does nothing, a tool that is not called); a new or changed smoke
test's own duration (`--durations` in the cell's log, Linux and macOS) at most 60 s.
Result: every CLI's smoke turn now calls `list_agents` and `send_message` through
`lado mcp` and checks the answer and the stored message (a new `ChatCompletions` fake for
Kilo and OpenCode); each check seen red on four deliberate breakages; CI 27/27, slowest
test 50.0 s on macOS (Kilo, OpenCode), 10 s under the threshold.
No manual check by the human and no live run: the step changes tests only (open question 4).
Touches: tests/smoke/, tests/fake_endpoint.py, tests/real_clis.py, scripts/smoke_ci.py, the smoke part of .github/workflows/ci.yml, tests/test_ci_workflow.py, docs/testing.md
Notes: `tests/fake_endpoint.py` already has scripted turns for the Anthropic API (Claude
Code) and the Responses API (Codex) that call LADO's `mcp__lado__list_agents`
(test_smoke.py: the auto-mode test for Claude Code, the server test for Codex); the chat
completions API (Kilo, OpenCode) has none, so no smoke proves a tool call for them. Two
questions of the step: (a) a scripted turn for chat completions; (b) whether a read-only
`list_agents` is enough for M1, or a call that writes (`send_message`) and changes state the
test can see is needed, since S5 checks the token in `lado mcp` and S7 moves its reads and
writes behind a seam. Fixes past the step's threshold become S1b.

### S2 — Live runs before a merge, cheap and on demand
Status: done (LAD-323, PR https://github.com/ladohq/lado/pull/371)
Check: one command runs the live tests locally (LADO's container) for one CLI or all:
Claude Code on the human's subscription, Codex, Kilo and OpenCode on OpenRouter; its report
names each CLI's result and the OpenRouter cost of the run; a run of all four on main
passes, its cost recorded in the task and in the State's budget line; when the cost of a
run of the three OpenRouter CLIs times the live runs left in the plan (S4, S5, S6b, S7,
plus one repeat each) exceeds what is left of the budget, the step asks the human: raise the
ceiling, a smaller live set per step, or another model (open question 3); docs/testing.md says when a step runs it and how;
no key or subscription token in any log, config or evidence (a test checks it).
Result: `make test-live-local` (`scripts/live_run.py`) runs one CLI or all four in LADO's
container, Claude Code on the subscription token read from
`~/.config/lado-live/claude-oauth-token` (mode 600), the others on OpenRouter with
`anthropic/claude-haiku-5.5` (the cheapest that held tool calls), and reports each CLI's
result and the key's spend; full runs 4/4 green: 6:23 ≈ $0.115 and, after the review's fix,
6:55 ≈ $0.107. A real CLI's test clears credentials by a name rule (keeping LADO's
variables) and gets a home and XDG folders of its own (`real_clis.own_home`);
`no_secret_left` checks the test's whole folder, seen red on a deliberate leak. The docs
follow the code on `RUN_MCP` (Codex has no such turn). docs/testing.md says when a step runs
it. Figures corrected: S1's "slowest 50 s" was of the tests S1 changed; two older Claude
Code smoke tests take 155 s and 79 s (BACKLOG, P2).
Touches: tests/live/, tests/real_clis.py, scripts/smoke_ci.py, Makefile, docs/testing.md
Leftovers carried in (S1): the smoke's and live tests' fixtures leave
`OPENROUTER_API_KEY` in the CLIs' environment (`tests/real_clis.LOGIN_VARIABLES` names a
fixed list), so locally in LADO's container Kilo's and OpenCode's login tests fail and a CLI
could reach a paid model on the human's key (S1 build report); `docs/testing.md` and the
docstring of `tests/fake_endpoint.py` promise `RUN_MCP` for Codex, which `Responses` lacks
(S1 ledger F1); keep the smoke's macOS times in view (S1 ledger F2: 50 s of 60 s).
Notes: CI's `live.yml` gets its key only on main and tags, so a pull request's live run is
local. Today "no live test uses a Claude subscription" (docs/testing.md): how the
subscription reaches the test without touching the human's config is the step's design
(open question 1).

### S3 — LADO's folder closed to other users of the machine (M1-10)
Status: done (LAD-324, PR https://github.com/ladohq/lado/pull/372)
Result: a new `LADO_HOME` is 700; `lado start` and `lado server` close the user's open one
silently (even a start that ends with "already running"); `lado.db`, `server.json` and
every lock file (`state.open_lock`) are made 600, files already there keep their mode; no
umask changed (an integration test guards the agents' 644); `lado doctor` has a `LADO's
folder` line; the image closes `$HOME` at every start; CHANGELOG 0.50.0 Improved. The
human's manual check passed on native macOS (update under a live session, restart, doctor
on an open folder, rollback to 0.49.0) and Docker (the branch's image on an old volume, and
back) (#9040). No live run: the agents' environment is unchanged.
Check: unit tests (a new home is 700, a wide one tightened silently, a home of another
owner left alone and reported by `lado doctor` with the command that fixes it; a file the
server creates under `LADO_HOME` is 600 by its umask), each negative case seen red first; container test (`stat` of `/home/lado` and
`~/.lado/lado.db` in the image); CHANGELOG line under Improved; docs/cli.md (`lado doctor`);
the human's manual check on native macOS and Docker: an existing `~/.lado` at 755 becomes
700 after `lado start`, LADO works as before, `lado doctor` is quiet, a second account
cannot list it; the PR's build installed in place (`uv tool install`), `lado stop`/`lado start`
closes the folder with the sessions alive, `uv tool install lado==<previous>` works with the
closed folder. The server's umask 077 stays LADO's own: agents, tmux, worktrees and the
human's repository keep the user's umask (a test); if the design changes the agent's
environment after all, a live run of all four CLIs before the merge (added at S2's review).
Touches: state.py, server/run.py, cli.py, docker/entrypoint.sh, doctor.py

### S4 — Artifacts only from the agent's own folders (M1-4)
Status: done (LAD-325, PR https://github.com/ladohq/lado/pull/373)
Result: `write_artifact(file=)` takes a file only from the folder LADO started the agent in
(a worker's worktree, a run's shared worktree, the supervisor's repository) or its recorded
temporary folder; the path is resolved (links, `..`) before the check and read as resolved;
`LADO_HOME` is refused even inside them; one refusal names the folders and says to copy a
file from elsewhere into the temporary folder first; the rule reaches a running session at
its restart. New spec `artifact-files`, docs/kits.md (the rule for kit authors),
docs/design/artifacts.md; CHANGELOG 0.50.0 Fixed. Code ≈ 50 lines (threshold 150), tests
≈ +170. Live run 4/4 green ($0.122). Manual check passed on the human's macOS with Codex
(#9084) and on Linux with Kilo by the supervisor (task/lad-325/linux-check), a link out
refused there too; design-studio not checked (not installed / no browser).
Notes for the brief (S3's review): `LADO_HOME` is now 700, but the agent runs as LADO's
user, so it still reads `lado.db` and the agents' config folders under `LADO_HOME/agents/`;
those stay outside the allowed folders. Every built-in kit's skill that tells an agent to
attach a file must still work (the files it attaches are in the worktree or the temp
folder); a flow run's workers share the run's worktree. The manual checklist follows the
State's checklist rule.
Check: unit tests in test_artifacts.py (inside, outside, `..`, a symlink out, an absolute
path inside), the outside cases seen red first; integration: the fake agent's `write_artifact` with a path in `LADO_HOME` is
refused with a message that says where files may come from; the spec where
`write_artifact` is specified and docs/design/artifacts.md updated; CHANGELOG under Fixed;
live run (an agent attaches a file of its worktree); the human's manual check: an artifact
from the worktree works, one from `~/.lado/lado.db` is refused with a clear message.
Touches: artifacts.py, mcp_server.py, openspec/specs/, docs/design/artifacts.md

### S5 — A token per agent (M1-1)
Status: done (LAD-327, PR https://github.com/ladohq/lado/pull/374)
Result: every launch carries `LADO_AGENT_TOKEN` (`v1.<key id>.<payload>.<mac>`, HMAC-SHA256
under a key in `LADO_HOME/agent-api/keys/`, 600, folders 700, made by the first launch),
only through `env.json`, never in a CLI config, argv or tmux's environment; `lado hook`,
`lado mcp` and the login wait check it: a wrong token does nothing and is logged
(`hooks.log`, `errors.jsonl`) without its text; no token (an agent of the previous version)
works, logged once per launch; a key gone or unreadable (removed, a folder, mode 000, not
UTF-8, empty) refuses with the way out "restart the session: lado stop, then lado start",
and the restart makes a new key (#658, #659, #9124). No rotation, no schema change (#9106):
a patch, no CHANGELOG line. New spec `agent-token`. Code ≈ 229 lines (threshold ≈ 200,
docstrings included), tests ≈ +680. Live run 4/4 green ($0.118), its new end check (no
`no agent token` / `agent token refused` line) held, its failure not shown live. Manual
check passed on the human's macOS with Claude Code (#9159) and on Linux with Kilo by the
supervisor (task/lad-327/linux-check). Two observations: `lado stop` of an old session
writes one more `no agent token` line per agent (the marker's folder is gone first; D4
allows it, the checklist's wording was wrong); a refused token makes the queue type a
message again up to 4 times (15/30/60 s) while the agent answers each, and the human sees
the cause only in `hooks.log` (to S11 and "Later").
Check: unit (mint/verify, tampered token, another instance's token, a retired key, key file
mode 600; the token in the agent's env, never in argv nor tmux's environment), the refusals
seen red first; integration: a fake agent's hook and its `lado mcp` with a wrong token
change no state and the refusal is written to `hooks.log` and the error journal, with the
right one they work, with none (an agent launched by the previous version) they work and
it is logged once per agent; docs/design/agents.md and modules.md; no CHANGELOG; live run
of all four CLIs; the human's manual check in two parts: (1) an in-place update (the PR's
build's wheel installed as the State's checklist rule says, no `lado update`) under a running
session — its agents, launched without a token, keep working and are logged once; (2) then
`lado stop` and `lado start` — the agents restart and carry tokens; the way back:
`uv tool install lado==<previous>` and the sessions restarted — the agents run without tokens
and work. `lado update` itself (PyPI only) is an open check until the release candidate (whether a schema
change is needed is the step's design; if one is, the rollback by
`LADO_HOME/backups/lado.db.schema-<N>` is part of the check).
Notes for the brief (S4's review): the token lies on disk only inside `LADO_HOME` (closed
since S3; `write_artifact` refuses it since S4, a test of the step shows the agent's own
token file refused); an agent runs as LADO's user and can read another agent's token
there: named as the same-user boundary, closed by a separate user in later stages; the
supervisor's Linux check runs Kilo and OpenCode, so the token's path through the
OpenCode-family plugin is checked by hand there, Claude Code and Codex by the live run and
the human's macOS check.
Touches: agent_token.py (new), providers/base.py, runtime.py, hooks.py, mcp_stdio.py, login_wait.py

### S6a — The two event classes as data (M1-2, first half)
Status: done (LAD-330, PR https://github.com/ladohq/lado/pull/376)
Result: `providers/base.py` has `NEEDS_ANSWER`/`NOTIFICATION`, each neutral event's class
(`EVENT_CLASSES`), `Provider.events`, a provider's refinements (`Provider.event_classes`)
and `event_class(provider, native)` (ValueError for an event the provider does not have).
Needs an answer: session and conversation start, the turn's start (the CLI waits while a
read-only agent's git snapshot is taken: the review's F1, #9222) and the turn's end; the
rest are notifications; refined to notifications: Claude Code `StopFailure`, Codex
`Interrupt`, Kilo/OpenCode `tui.ready` and `tui.silent`. Nothing reads the class yet. New
spec `hook-event-classes`. Code ≈ 50 lines (threshold ≈ 60), tests 24 unit cases, each red
first. No manual check, no live run, no CHANGELOG line (the human asked at merge_ok
whether a manual check is needed: no, nothing calls the new code). Declined minor findings
E1–E3 go to S8.
Check: each neutral event of each provider tagged "needs an answer" or "notification" in
`providers/` (`event_class(provider, native)`); a unit test that every neutral event of every
provider has a class, seen red with one event untagged; no change of the hook's argv nor of
its behaviour (the whole suite unchanged); docs/design/agents.md (the classes). No manual
check and no live run: nothing an agent does changes.
Touches: providers/base.py, providers/ (each provider's events), docs/design/agents.md

### S6b — The hook split in two halves (M1-2, second half)
Status: done (LAD-331, PR https://github.com/ladohq/lado/pull/379)
Result: `lado hook` is a client half (`hooks.main` with the new `agent_client.py`, which
loads no LADO state: it reads the event, takes a read-only agent's git snapshot before it
returns, prints the answer) and a server half (the new `agent_api.py`: `lado.db` there, the
token before any state, the launch, the event's parse, `handle`, the printed mark), in one
process. New hook arguments `--read-only <cwd> <repo>` and, on Claude Code and Codex,
`--limit <s>`, written only for a read-only agent and only on its turn's start and end
(#9260); every other argv byte for byte as before; the old argv is taken, the server then
snapshots itself. Any snapshot error is a failed check (`repo_check_failed`), not a lost
turn (review F3). The baseline file stays with the server (#9260, a deviation from the dev
plan); `_wait_for_mcp` stays in `hooks.py`. The way back stops the session first: the
previous LADO refuses the new arguments (D10). `busy` comes after the snapshot (< 0.2 s).
Code +294/−94 (threshold ≈ 200, stop at 350), tests +338. Live run 4/4 twice ($0.077, then
$0.114 after F3). Manual check passed: the human's macOS with Claude Code on the head
(a read-only agent's change seen on both argv shapes), Linux with Kilo by the supervisor
(task/lad-331/linux-check). No CHANGELOG line, no schema change. New spec
`agent-hook-halves`.
Check: the whole suite unchanged and green (the dev plan lists the protecting files); new
unit test: the client module imports none of `lado.state`, `lado.runtime`, `lado.tmux`,
seen red first; `make test-js`; compatibility (integration): a hook with the old argv (an
agent launched by the previous version) still works, the server half taking the
fingerprint itself; the smoke of S1 green; live run of all four CLIs; the human's manual
check: a real session per CLI reaches idle, takes a message, a worker reports; an in-place
update (the PR's build as a wheel, as the State's checklist rule says) under a running session keeps
its agents working on the old argv; `lado stop`/`lado start` rewrites the hook configs to the
new argv; the way back: `uv tool install lado==<previous>` and the sessions restarted —
the configs are rewritten to the old argv and the agents work. `lado update` itself is an
open check until the release candidate.
Notes for the brief (S5's review): the server half takes the token check of S5
(`agent_token.refusal`, before any state is read); the checklist expects one more
`no agent token` line per old agent at `lado stop` (S5's observation), and a wheel install
as the State says, not `uv tool install` from the branch; the manual check's results go to
the integrator with the merge (State).
Notes for the brief (S6a's review): S6b is the first reader of `event_class`; the turn's
start needs an answer because the CLI waits for a read-only agent's snapshot, which moves
to the client half, so the client takes it before it returns; the client half knows only
the native event's name, so the class stays by event, not by role (E3).
Touches: hooks.py, agent_api.py (new), agent_client.py (new), providers/ (base hook_argv, claude, codex, opencode_family), docs/design/agents.md

### S7 — The `lado mcp` front as a proxy (M1-3)
Status: done (LAD-332, PR https://github.com/ladohq/lado/pull/381)
Result: the `lado mcp` front loads no `lado.state`, `lado.runtime` or `lado.tmux` (lazy-import
test seen red first); its token check, tool set and `mcp_ready` go through
`agent_client` → `agent_api` (`mcp_refusal`, `mcp_tool_set`, `mcp_ready`), the token checked
before any state is read; the MCP SDK sits behind `McpBackend.open(token)` with one
implementation, the in-thread SDK; new leaf module `lado_home.py` (the `LADO_HOME` path and
its 700 rule). The argv and environment of every provider's config are unchanged, so an
old `lado mcp` keeps serving after an update in place and the way back needs no stop. New
spec `mcp-front-halves`. First `tools/list` +3 ms (38 → 41 ms, median of 20; threshold
30 ms); code +250/−83 (estimate 160, stop 300), tests +451; review converged in one round,
F1–F3 minor declined. Live run 4/4 (≈ $0.106); manual check passed on the human's macOS
(Claude Code) and on Linux (Kilo), the same old PIDs serving after the install. Patch, no
CHANGELOG line, in 0.50.0.
Check: test_mcp_stdio.py, test_mcp_server.py, integration test_mcp_start.py and
test_mid_turn_messages.py green; new lazy-import test (the front imports no `lado.state`
after start); the first `tools/list` measured before and after, no slower beyond the
threshold of the step's brief; compatibility (integration): a `lado mcp` started by the
previous version under a running session keeps serving its agent; the new lazy-import test
seen red first; the smoke's probe_mcp and S1's tool-call smoke green in CI; live run of all
four CLIs; the human's manual check as in S6b, with a tool call per CLI and an in-place update
under a running session.
Notes for the brief (S6b's review): the hook's client module `agent_client.py` and server
module `agent_api.py` exist: the MCP front's calls go into the same two modules (one client,
one server), the token checked on the server side before any state; the front's own entry
must load no state, unlike the hook's, whose `main` still lives in `hooks.py` (a leftover of
S6b); if `lado mcp`'s argv changes, the way back stops the session first, as for the hook;
the checklist follows the State's cleanup and read-only kit rules.
Touches: mcp_stdio.py, mcp_server.py, agent_api.py, docs/design/agents.md

### S8 — The event-class table per CLI (M1-5)
Status: done (LAD-334, PR https://github.com/ladohq/lado/pull/383)
Result: docs/design/agents.md's section "Hook events by CLI": a table each for Claude Code
and Codex CLI and one shared by Kilo CLI and OpenCode (one plugin, one `EVENTS`), a row per
native hook event (neutral event, class, the hook's limit, LADO's output, what is checked,
what the CLI does, the source); every row cites code, a fact with its version, or "not
checked" with the reason (behaviour past a limit other than `Stop`, Kilo's and OpenCode's
awaiting of plugin handlers, `dispose` at exit: LADO's hooks end far within each limit, no
live run by the human's decision #9426). A unit test parses the tables and checks events,
neutral events and classes against `provider.events` and `event_class` (24 cases). E1:
Codex `SessionStart` is a notification (test red first); E2: `CONVERSATION_START`/`_END`
stay, the fake agent reports them, explained in a comment; E3: a note that the class is by
event, not role. Code 7 lines, docs and tests +123. Review converged in one round, F1–F2
minor declined (F1: the async rows' limit reads "none: async" where `hook_limit` gives
600). No manual check, no live run, no CHANGELOG line (the human asked at #683: none
needed, nothing reads the class). In 0.50.0.
Check: for each of the four CLIs a table (native event → neutral event → class → what the
CLI does with the hook's output and at its deadline → what an empty exit does), every row
from code or a fact checked by hand (a short smoke or live run where docs/design/agents.md
has no fact), agreeing with S6a's "every event has a class" test; written as a section for
the spec of S11.
Leftovers of S6a's review (declined minor, ledger of LAD-330): Codex `SessionStart` is
"needs an answer" though Codex holds nothing at start (only Claude Code waits for LADO's
MCP tools) — refine it in `codex.py` if the table confirms (E1); `CONVERSATION_START`'s
default is never returned, no native event maps to it (E2); the turn's start waits only for
a read-only agent (E3).
Touches: docs only

### S8b — A held test thread outlives its test
Status: done (LAD-335, PR https://github.com/ladohq/lado/pull/385)
Result: `_Loader` (`test_mcp_stdio.py`, since LAD-294, older than the epic) and `_Backend`
(`test_mcp_halves.py`, S7) are let go by an autouse fixture at their test's end and then end
their wait with `_Released` instead of going on; the bare-thread test checks its thread
ended so, so a thread's failure fails its own test. The leak was shown red on main (a held
test, then one outliving 10 s on the same worker: `never let go`) and green on the branch;
a mutation of the release fails the test. Tests +63/−2, no product code; review converged
with no findings; `make test` green three runs by the developer, one by the reviewer. No
manual check, no CHANGELOG line.
Why: `make test` failed once on `test_server.py::test_serve_closes_lados_folder_and_makes_its_files_600`
with `AssertionError: never let go` raised in a thread of the MCP front's tests (S8's review
run, 2026-11-30; passed on a rerun). `test_mcp_stdio.py`'s `_Loader` and S7's
`test_mcp_halves.py`'s `_Backend` hold a thread up to 10 s until the test lets it go; a test
that ends first leaves the thread to fail inside whichever test runs next on that worker.
S7 added a second such helper, so the flake is the epic's debt, and S9 builds on the MCP
front's tests.
Check: the leak reproduced first (a held helper whose test ends, then a test on the same
worker that outlives 10 s, red with the thread's error); each held helper is let go when its
test ends (a fixture or a `finally`), and a thread's failure fails its own test; the two
files and `make test` green three runs in a row; no product code changed.
Thresholds: tests only, ≈ 40 lines; product code or more than 80 lines is a stop and a
question.
Touches: tests/test_mcp_stdio.py, tests/test_mcp_halves.py (maybe tests/conftest.py)

### S9 — The throwaway end-to-end prototype (M1-6)
Status: done (LAD-339), draft PR #388 (never merged, closed in S11)
Check: a draft pull request on ladohq/lado labelled "prototype, do not merge" with a script
that runs end to end: the Agent API over a Unix socket in `lado server`, an agent in a plain
container, the fake agent, a supervisor and a worker exchanging a message, the worker's
commit merged; the human runs the script on their separate Mac; the findings list (hook
latency over the socket, what broke without `LADO_HOME`, how the MCP front maps onto the
server, long operations) as an artifact and attached to the task. Its closing (the PR closed,
its branch deleted) is checked in S11, once the findings are in the spec.
How it runs (#691, option A): not a run of `task`; a developer worker outside any flow
builds the draft pull request from the brief, the supervisor reviews it and leads the
human's runs on the Mac; the tracker task closes with the findings; the epic run's step
`run` ends when the findings are written.
Notes for the brief: timeboxed to three days; what needs no Docker (the socket, the server's
routes, the fake agent on the host) is built and run in LADO's container first; at most
three rounds "the human runs it on the Mac → a fix"; past the timebox or the rounds the
findings are written as they are, the prototype is called partial, and the human decides at
the M1 gate.
Touches: a separate branch, never merged
Result: the whole path ran on the human's Mac (macOS 27, Docker Desktop 29.9.3) at 3e96830e:
three runs exit 0 (over the Unix socket, a server outage over the socket and over TCP); the
findings `lad-339-findings`, attached to LAD-339. Rounds: 1 (TCP passed, the socket refused
the agent's uid), 2 (failed on `docker commit -q` before any check; not counted, the
human), 2 repeated (passed); round 3 unused. Figures: a call over the socket < 1 ms; a whole
`lado hook` process ≈ 96 ms, nearly all imports, a lean client 27 ms; `lado mcp` first
answers in a container 45 ms against 430–505 ms in process; spawn → the worker's report
≈ 1.5 s. Found: the agent loses LADO's tools for good when the server restarts (its MCP
stream dies, the CLI never restarts `lado mcp`); a message typed during an outage is typed
again after 15 s with no hook (x2); Docker Desktop shows a mounted socket as root:root 0660,
so the container's entry must chown it as root; the socket path hits the 104-byte limit; the
container's clock differs from the host's (the hook sends its age); tools run with the
server's environment; no version handshake; any temporary `LADO_HOME` silently takes the
human's GitHub CLI login (a product finding).

### S10 — The decision record on the process model (M1-8)
Status: done (LAD-341), PR #389 merged (0470eb52), in 0.50.0
Check: `docs/design/agent-api.md` with a Decisions table: `lado server` mandatory and how it
is kept up, where the Agent API socket lives (macOS's 104-byte limit), the fate of
`lado loop`; for what `lado server stop` does while sessions run (Q-2) the options and the
dev plan's recommendation recorded with the status open, decided in M2a; linked from docs/design/agents.md
and modules.md; S9's findings folded in, each as a decision or an open item (S9's review):
the socket's path apart from `LADO_HOME` (the unit test hit the limit); a `lado server`
restart cuts every running agent off LADO's tools (the MCP stream dies with it), so the
record says how agents survive a restart (the front reconnects, or a request per call) —
an input of Q-2; tools run in the server's process with its environment and tmux socket,
so the agents' environment is bound to the session, not to the server's process; the
client half's own light entry (≈ 70 ms of imports per hook); a socket in a container needs
root at the entry to chown it on Docker Desktop, against rootless, `--user` and
`no-new-privileges` — who sets the socket's owner, or TCP with the token; a hook or a tool
holds a server thread (`session_start` up to 20 s waiting for MCP ready).
Touches: docs/design/agent-api.md (new), docs/design/agents.md, docs/design/modules.md
Result: `docs/design/agent-api.md` with eleven Decisions rows (status and source each), linked
from agents.md and modules.md; the human's answers (#9558): agents keep LADO's tools across a
server restart (row 6, the mechanism to the protocol spec), `lado loop` goes with the old
path (row 5); open: Q-2 (row 7, M2a), the socket in a container (row 10, M2b), the socket's
parent folder (row 3, M2a: written at the first start into `LADO_HOME`, or always `/tmp` —
found in review F2: a server a hook starts would inherit the agent's `TMPDIR`), the
deadlines (row 11, the protocol spec); a client without `LADO_HOME` starts no server (row 2,
review F1). Review: 2 local rounds and 1 external, F1–F4 fixed, E1/E3/E4/E5/E8 declined
(minor), E2/E6/E7 disproved; no manual check (documents only).

### S11 — The Agent API protocol spec (M1-7)
Status: done (LAD-342), PR #390 merged (3ef0399a), in 0.50.0
Result: `openspec/specs/agent-api/spec.md`, 24 requirements (HTTP/1.1 and JSON on the
socket, a standard-library client; the version an integer header, the server serves N and
N-1; every request carries the launch's token, refused before any read; event ids of 128
bits kept 24 h, "at least once, processed exactly once"; the hook sends `Lado-Age`; retry
budgets per class; the on-disk queue in `api-queue/<instance>/` with its limits; receipt
apart from the hook's answer; no retyping after a server start until the agent is back, at
most 60 s; a refused agent gets no message typed again, one feed note per launch; one feed
note per agent after an outage; a tool call is one request, retried up to 10 s, a call cut
by a restart is not run twice; the server owns the tool set; long operations 200 within 2 s
else 202 and a poll, 120 s, the result kept 10 min). `docs/design/agent-api.md` rows 6 and 11
decided, linked to the spec. The human: #9581 all as recommended, #698, #701. Review: 3 local
rounds and 2 external, F1, F2, E1, E8, E10 (important) fixed; G1, G4 declined as wording (to
M2a). The numbers are first estimates, measured by M2a's build. S9's draft PR #388 closed and
its branch deleted. No manual check (documents only).
Check: an openspec change archived into `openspec/specs/agent-api/spec.md`:
version and handshake, the token and what it permits, event ids and "processed exactly
once", retries against each CLI's deadline, the two event classes with S8's table, the
on-disk queue, long operations, the socket entry, errors (among them a refused token: what
the agent and the human see, and that a message refused so is not typed again; S5's
observation), the rotation of keys as an item for M2a (#9106, S5); versions across a downgrade: the
previous LADO refuses unknown hook arguments, so the way back stops the session (S6b, D10) —
the protocol says how a client and a server of different versions meet; the hook's entry
`hooks.main` leaves `hooks.py`, which loads state, when the server leaves the process (S6b's
leftover, for M2a); what a client may write to LADO's error journal across the seam (the MCP
front journals locally on an error today, S7's D9); a remote backend checks the token it is
opened with (S7's D3); `mcp_stdio` is loaded a second time by `agent_api` for `tool_set`
until the tool set moves to the server (S7's review F1); S8's table is the input of the two
classes, and its "not checked" rows (behaviour past a limit other than `Stop`, Kilo's and
OpenCode's awaiting of plugin handlers, `dispose` at exit) stay marked so: the protocol must
not rest on them, or names them as checks of M2a; the async rows' limit wording (S8's F1); `openspec validate --specs
--strict` and a trial archive green; S9's draft pull request closed and its branch deleted;
the human approves the protocol (M1 gate item); S9's findings for the protocol (its
`lad-339-findings`, section 7): the delivery receipt apart from the hook's answer, kept
while the server is down and replayed on reconnect; delivery idempotent by message id; a
server after its start types nothing again to agents not yet reconnected (S9's x2); the
MCP connection survives a server restart; the hook sends its age, not timestamps; where the
queue lives without `LADO_HOME`; deadlines on both sides and the rule when a client gave up;
S10's record as its input (S10's review): the mechanism of row 6 (recommended: a request per
tool call, no long-lived stream), the deadlines of row 11 (`session_start` holds up to 20 s
for MCP ready), the socket entry as row 3 has it with its parent's source left open to M2a,
a client without `LADO_HOME` starts no server (row 2): its calls fail as row 6 says; the
record names the spec in the present tense (review E1), which the spec makes true.
Touches: openspec/changes/, openspec/specs/agent-api/

### S11b — A `lado mcp` left after Kilo's exit: S7's or Kilo's? (LAD-338)
Status: done (LAD-338), PR #393 merged (69cfe725), in 0.50.0 (added at S11's review on the human's yes of 2026-12-01; #702)
Result: the cause in LADO's code: after its input ended the front still waited for the SDK's
load, `lado.db` in its reader thread (up to 10 s each) and a call in progress (unbounded).
On Linux SIGHUP ends it 0.3 s after Kilo closes its input (Kilo 7.8.8); on macOS no signal
follows the input's end (the human's probe: macOS 27.0, Kilo 7.8.3, 3 of 3). Fix (option A,
#9660): a thread only reads the input and calls `die(0)` at its end in any state, a line to
the client and a cache file finished first; a call in progress is cut. Spec
`mcp-front-halves` gained the rule; agents.md records Kilo's exit on both systems.
Checks: unit tests per state, an integration test on the real process; live run Claude
Code 6 passed, Kilo 5 passed (≈ $0.042); manual checks 3 of 3 on macOS (the human) and Linux
(the supervisor). Review: F1–F4 fixed, F7 (a client alive that never reads holds `die`)
and F8 declined.
Check: the cause of the leftover `lado mcp` (`lado.mcp_stdio`) in the smoke test
`test_a_kits_mcp_server_sees_the_project_s_variable[kilo]` on macOS (CI run 46505238396,
once, the rerun green; a build with S7) is named with evidence: the front not ending within
the leftovers' 10 s after its stdin closes (S7's rewrite: the SDK loading in a thread,
`_die`), or the CLI not closing its MCP servers at exit (the "not checked" `dispose` row of
the hook table). If the front: fixed with a test at the lowest layer that catches it, a
live run (it changes `lado mcp`), manual checks on two machines. If the CLI: the fact
recorded in docs/design/agents.md's table with its evidence, the spec's "not checked" item
kept, the test's handling named. Before 0.50.0 is released (S7 is in it).
Touches: src/lado/mcp_stdio.py or docs/design/agents.md, tests/

### S12 — The threat model approved (M1-9)
Status: done (LAD-345), PR #394 merged (56641ed2), in 0.50.0 (documents only)
Result: section 4 of `docs/research/session-isolation-plan.md`: T1–T17 over nine columns
(Today = 0.50.0, M2b, the new M3, M4, M4b, M5a, M5b, never closed), five notes, T18 (`lado.db`
read by another uid, closed by `LADO_HOME` 700) and T19 (the GitHub login taken into a trial
home, closed by #391) as closed on the way, what M0 (E3, E9, E10, E14, E15) changed, and the
open items each cell refers to; new threats T12 (the setuid helper), T13 (the TCP port), T14
(root at a container's entry), T15 (the on-disk queue), T16 (the refused mark), T17 (`ps`),
each with its closing column or "never" with a reason; T2/T16 within a session "closed if
M3-5 gives each agent its own uid, else never" (#9731). Approved by the human at merge_ok
(#712) after one rejection for three cells (#711). Left: one uid or one per agent and the
queue's folder under `LADO_HOME` 700, for M3-5 ("Later"); the dev plan's stale quote (L2,
"Later").
Check: `docs/research/session-isolation-plan.md`, section 4 and the M1 row, updated with
E9, E14, E15, E10, the narrow setuid "become the agent" helper of M3-5b, and an M3 column in
the threat table; S9's findings (S9's review): a temporary `LADO_HOME` took the human's
GitHub login without asking — closed by LAD-340 (PR #391, LADO no longer takes the login
over): recorded as a threat closed, with its fix; the Agent API's TCP port is open to any local process, guarded
by the token alone; root at a container's entry to hand the socket to the agent; the human
approves it (M1 gate item); S11's spec for the model (S11's review): a forged token of a
current launch must not fail its message delivery (the spec's D9, closed by the review's F1
and E1: say what is left), the on-disk queue's records carry no token and a container
mounts the queue folder (review E4), the versions are answered without a token over TCP
(review E5).
Touches: docs/research/session-isolation-plan.md

### M1 exit gate
After S12: the readiness check (`delivery`) confirms the four gate items (protocol spec,
decision record, prototype reviewed, threat model approved) and every step's check; the
human closes the epic.

## Open questions

1. **How Claude Code's live run uses the subscription (S2).** Decided at `plan_ok` #642,
   as recommended: a long-lived token the human makes once (`claude setup-token`) is kept in
   a file of mode 600 under LADO's user's home, outside every repository and `LADO_HOME`
   (for example `~/.config/lado-live/claude-oauth-token`; S2's design fixes the path), and
   the live-run command alone reads it and gives it to the test's Claude Code as
   `CLAUDE_CODE_OAUTH_TOKEN`, never into the container's environment nor any config of the
   human. In LADO's container every agent runs as one user, so an agent could still read
   that file (as it can today's `OPENROUTER_API_KEY` in the container's environment);
   closing that is what the isolation epics are for.
2. **A schema change in S5.** Whether the token needs a column (the agent's instance is
   already in the state): S5's design decides; if yes, its way back is in its check.
3. **When $10 is not enough (S2).** Recommendation: S2 asks the human with the measured
   numbers; the default proposal is a smaller live set per step (the tests that cross the
   path the step changes) on the cheapest model that held tool calls in the trial; the
   human confirms at `plan_ok`.
4. **No manual check for S1, S2 and S6a.** S1 and S2 change test code only; S6a changes
   product code (`providers/`) but only adds data that nothing acts on yet, so neither an
   agent nor a user can notice it, and the whole suite guards it. Recommendation: the
   human's rule "a checklist for every step that changes code" means a change an agent or
   a user can notice; the human confirms at `plan_ok`.
5. **Q-2 (`lado server stop` while sessions run)** belongs to M2a; S10 records options and
   the dev plan's recommendation, the human decides when M2a needs it.

## Later

- Kilo and OpenCode ask the human before an agent writes into its own temporary folder
  (`opencode_family.permission` allows `LADO_HOME` and the read folders as external
  directories, not the agent's `$TMPDIR`); since S4 the refusal's hint sends agents there,
  so in the CLIs' default mode an agent waits for the human at each such copy (S4's Linux
  check) — LAD-328, outside the epic (#657): merged in PR #375 (4681e452) on 2026-11-30, in 0.50.0.
- Flaky tests in CI: `test_github_login_takeover` (LAD-326, from S4) — fixed outside the
  epic, PR #377 (a1b3dd4c); the first-run guide's phone test (LAD-329, created at S5's
  review) — fixed outside the epic, PR #378 (0ef27aa4); both 2026-11-30, in 0.50.0.
- A read-only agent's repository check fails on a file name that is not UTF-8
  (`fingerprint.take` reads git's output as text): since S6b the turn goes on with
  `repo_check_failed`; the error reaches `hooks.log` and the lead, not the error journal
  (review F6) — BACKLOG.md P2 (from S6b), no tracker task yet.
- A refused agent token is shown only in `hooks.log`: the human sees an agent that stopped
  changing status, and the queue types the message again up to 4 times, each a model turn
  (S5's manual check, #9159) — rare (the key removed or broken from outside), the way out
  named; S11's spec answers it (a refused agent gets no message typed again, one feed note
  per launch), built in M2a; a product fix before M2a is a task on the human's word — no
  task yet.

- A scripted model endpoint beyond the smoke (for the integration tests with a real CLI) —
  only if S1 shows the smoke version pays off — no task yet.
- The live run in CI on pull requests (`live.yml`'s key is open only to main and tags) —
  a change of the repository's secrets policy, the human's call — no task yet; local runs
  of S2 cover the epic.
- Two Claude Code smoke tests past 60 s (`test_a_provider_s_refusal_ends_a_claude_agent_s_turn_within_its_repeats`, 155 s and 79 s) — older than the epic, BACKLOG P2 (found in LAD-323); slows every Claude smoke cell, catches nothing less.
- The live run's cost read from the key's spend may come short when OpenRouter updates it late (LAD-323 ledger F2); the live-run command reads after a 10 s settle — watch the figures of the next runs.
- The MCP front's answer cache (`LADO_HOME/mcp-cache/`) stays in `LADO_HOME`; it moves with the agent's files out of `LADO_HOME` (S7's Out of scope) — M2a.
- Unhandled exceptions of a test's threads as errors of the whole suite (pytest's
  `PytestUnhandledThreadExceptionWarning` as an error), so a leak like S8b's fails where it
  starts in every file — S8b's Out of scope (option C), no task yet; a task on the human's word.
- Any `LADO_HOME` other than the human's own (a trial run, a script, CI on a developer's
  machine) takes the human's GitHub CLI login into its Git servers at `lado server`'s start
  (`github_takeover`), silently and with no switch; only tests patch it off (S9's Mac
  round 1). By design (the login agents already get through their environment, taken over
  once per `lado.db`), yet each trial home keeps a copy of the token on disk — LAD-340,
  outside the epic (#694): merged in PR #391 (89f43339) on 2026-12-01, in 0.50.0, LADO no
  longer takes the login over; S12 records the threat as closed.
- Who brings the host's `lado server` back when every agent runs in a container: a client
  without `LADO_HOME` starts nothing (the record's row 2), so a crashed server stays down
  until a human or a host-side command starts it — S10's review E5, for M2b (the second
  backend), an open item there.
- A flaky integration test: `test_a_home_deleted_under_a_running_loop_is_not_made_again`
  fails on `lado.db-shm` vanishing under `shutil.rmtree` (seen in S11b's CI) — LAD-344,
  outside the epic (#9717, derived from LAD-338), Backlog.
- `lado mcp` after S11b: a client alive that never reads its output holds the front's exit
  on the write in progress (review F7, declined: a timeout would be a wait; the spec's
  server mode answers it) — for M2a. The trial `LADO_HOME` of the human's macOS check on
  `main` (before S11b) got an `errors.jsonl`, the branch's none: not read (the folder was
  removed); likely the old front's error at a stop during its start — not checked, no task.
- For M2a's build of the Agent API (S11's review): the spec's numbers (10 s, 2 s, 60 s, 24 h,
  the queue's limits) are first estimates to measure; the hook table's "not checked" rows
  are checked before the server mode becomes the default (the spec says so); review G1 (a
  notification on a 5xx other than 503: neither queued nor refused) and G4 (a hook event's
  effects and its id committed together) declined as wording, to make exact in the build;
  where `hooks.log` lives for a client without `LADO_HOME` (S11's build report) — no task
  yet, the next epic.
- A stale comment in `src/lado/providers/codex.py:88-89` (600 s against 60 s), seen in
  S11's build — no task yet, to fix with the next change of that file.
- For M3 (S12's design, question #9731): with `LADO_HOME` 700, an agent run under its own
  uid cannot reach its own on-disk queue (`api-queue/<instance>/` under `LADO_HOME`); one uid
  for all agents or different ones, and where the queue lives, stay open to M3-5.
- `docs/research/session-isolation-dev-plan.md` lines 865–866 quote T3's old M4 cell,
  whose meaning S12 moved to the M3 column (S12's review L2) — fix with M3's design, no task.
- M2a and later stages — the next epics, after M1's gate — docs/research/session-isolation-dev-plan.md 3.2…
