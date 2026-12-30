# Plan: Session isolation, M2b — seams and hygiene (LAD-435)

## State
Phase: steps · Epic run: epic/epic-m2b-seams · Branch: base (`main`)
In work: S10 (LAD-449, run task/lad-449) · Next: S10 · Open checks: S1–S6a's live e2e (until 0.53.0rc1's live run; OpenRouter had about 4 of 30 credits left on 2026-12-29: a top-up before it); S6b and S7 need none (no agent core touched); S8's and S9's live e2e with the rest (`tests/real_clis.py`'s `with_model` now wraps Codex's `render`; S9 changed every OpenCode-family launch); the integration failures of the server's start (one in S1's build; three in S7's CI, 2026-12-29: not from S6b, 222 stress runs without a failure; a likely old race in the start's throttle stamp) — task LAD-445, outside the epic; the longest `integration` shard (S4 thin: 529 s against 531 s; S5: 462 s against 478 s; S6a: 494 s against 508 s; S6b: 516 s against 508 s, +1.6 %; S7: 488 s against 507 s, −3.7 %; S8: 539 s against 508 s, +6 %, accepted by the human as the runners' noise at #1059; S9: 518 s against 518 s, +0 %; watch)
Standing rules of the human:
- Every step: a full manual check after it, on Linux (`lado-check`, a checker agent, not the builder) and on the Mac (the human runs a fresh Claude Code session through the step's checklist; the checklist asks for a Markdown report in a temporary file, handed back to the LADO chat); the Linux run first, the checklist fixed from it, then the Mac (decisions Q9).
- Before a step whose design rests on an assumption: a light experiment on Linux and the Mac, its result written into the step's design before the build; a step with none says why (Q9).
- Before each step the plan is reviewed and what is no longer needed is struck out (the statement).
- The longest `integration` shard no longer than before (the statement: ~470 s after LAD-349's S19): measured as the median of three CI runs of the pull request against three runs of `main` the same day, the same shard, at most `main` + 5 % (one run varies 467–511 s); past it, the step finds why and asks the human.
- One release for the whole epic, 0.53.0; an earlier one only on the human's word (Q4).
- Texts for the human in plain words, behaviour first.
Last review: 2026-12-30 (S9), base at 730c9bcf

## How the steps map to the statement

The statement's six steps, in its order, become seventeen; one step stays one pull request
(the statement's rule). Step 3 is split as the human approved (Q5), without
`sessions.backend` (deferred, decision B1: the epic changes no schema); steps 4–6 by the
rule of `epic-files` (an on-disk layout apart from the interface; parts that merge
separately; a change users notice apart from a refactor). One move of order, for a walking
skeleton early (decision C): the test container backend and the "boundary" cell (statement
step 6) come right after the seams they need — `ExecutionBackend`, `GitWorkspace` and the
launch bundle's types (S3–S5) and the paths as handles (S6a) — so the other providers' bundles and every later step are
built under the contract test and the cell. The cell is required from the start with a
list of known findings that every later step shortens; S15 empties it.

| Step | Statement step | Old ids |
|---|---|---|
| S1 | 1 | M2a-13 |
| S2 | 2 | part of M2b-2 |
| S3, S4, S5 | 3 | M2b-1, M2b-2, M2b-3a |
| S6a, S6b, S7 | 3 and 6 (moved forward) | M2b-4 without its column, M2b-10, M2b-11 |
| S8, S9 | 3 | M2b-3b, M2b-3c |
| S10, S11 | 4 | M2b-5, extended |
| S12–S15 | 5 | M2b-6, M2b-7, M2b-8 (S14 split from it) |
| S16 | 6 | M2b-12 |

Every step's Check implicitly includes: unit and integration green in CI, smoke green when
it touches a launch, the cell "boundary" green from S7 on, its docs and specs true to the
code in the same pull request, no release of its own (CHANGELOG lines under
`## 0.53.0 (unreleased)`), and the manual check on both machines by the standing rule.
Listed below is what is specific.

## Steps

### S1 — Remove the in-process path (M2a-13)
Status: done (LAD-436, PR #494, merge 05eff24f, 2026-12-24). Measured: the longest
`integration` shard 494 s (median of 3 PR runs) against `main`'s 521 s, 516 s on the final
head; non-test lines added 896 (one PR, the human's word). Grown in the step (the human's
option A after the Linux check): `lado start` and `lado attach` restart a running server of
another LADO version on the same address, `lado doctor` warns about one. Manual: Linux 3 runs
(a bug, the re-run, the attach step), the Mac all pass. Open: live e2e not run (providers,
hook client, runtime changed) — until 0.53.0rc1's live run.
Check: a grep finds no `inprocess`, `\bLADO_AGENT_API\b`, `InThreadBackend`, `--agent-api` or
`lado loop` outside the allowed history (CHANGELOG's released sections, `docs/releases/`,
`docs/epics/`, `docs/research/`, `docs/superpowers/`, `openspec/changes/archive/`);
`LADO_AGENT_API_ADDRESS` stays, its name unchanged. The CI dimension gone; the longest
`integration` shard: the median of three runs of the pull request against three of `main`
the same day, at most `main` + 5 % (the standing rule). A session recorded as
`inprocess` or with no mode resumes after `lado update` in the only mode left, with no line
about modes in the update plan or the UI (Q3a): a test, and by hand from a 0.52.0 install
through a local release index (`LADO_UPDATE_INDEX`) naming the branch's wheel as a version
above 0.52.0 (e.g. `0.53.0.dev0`) and 0.52.0, the installer pointed at the wheel's folder
(`UV_FIND_LINKS`/`PIP_FIND_LINKS`, inherited by the update), and back to 0.52.0 through it. `LADO_AGENT_API` in the shell changes nothing and prints nothing (Q3b).
An agent launched in `inprocess` mode by the previous build, then running the new code
(an upgrade outside `lado update`): its hooks exit cleanly with one clear line in its `hooks.log`
(the one under the `LADO_HOME` of its environment), a `lado mcp` front the CLI starts anew
answers its tools with a clear error and the same line, nothing crashes (decision A2); an integration test and a manual `uv tool install` over a
running session. `lado loop` as a command is gone; the server's passes (`loop.passes`,
`loop.wait_for_lock`, `LOCK_WAIT`) stay. CHANGELOG opens `## 0.53.0 (unreleased)` with a
`### Upgrade` line: the variable is gone and can be removed from a profile; update through
`lado update` or the UI, and restart sessions after an upgrade made otherwise while they ran.
Experiment before: none needed — removal of a path `server` mode has replaced since 0.52.0;
its assumptions (old sessions resume, old agents fail cleanly) are the check.
Touches: `src/lado/mcp_stdio.py`, `agent_client.py`, `agent_env.py`, `providers/base.py`,
`runtime.py`, `runs.py`, `self_update.py`, `doctor.py`, `cli.py`, `console.py`,
`interpreter.py`, `launch_env.py`, `telemetry.py`, `model_lists.py`, `loop.py` (the command
only), `server/run.py`, `.github/workflows/ci.yml`, `Makefile`, `tests/` (the mode plugin
`tests/agent_api_mode.py` and ~31 files), `openspec/specs/` (agent-api and others naming
the mode), `docs/cli.md`, `docs/design/agents.md`, `docs/design/agent-api.md`,
`docs/testing.md`, `docs/install.md`, `docs/design/modules.md`, `CHANGELOG.md` — about 130 files.
Notes: closes two BACKLOG entries, "A stop right after a start can return before the
start's loop took its lock" and the `lado loop` half of "The session loop and `lado update`
try their lock for only 0.1 s" (its `lado update` half stays). The rollback to 0.52.x: that
release resumes a session with no recorded mode as `inprocess`, which still exists there,
so the session works; no mode record is kept for it.

### S2 — The server's git runs no code from an agent's worktree (part of M2b-2)
Status: done (LAD-437, PR #495, merge 73544264, 2026-12-25). Built: `src/lado/trusted_git.py`,
every git command LADO runs in a session's repository goes through it (fixed `-c`
overrides, every transport refused; content and ref commands on a replaced common folder
whose config holds only allowlisted keys, built without a git process); an unknown
command raises; an AST test fails on any other git process in `src/lado`. Vectors closed:
the experiment's 25 (git 2.31–2.54) plus two the review found: hooks named in git 2.54's
config (`hook.<name>.command`) and a partial clone's lazy fetch through
`remote.<name>.uploadpack`. Measured: the longest `integration` shard 520 s (median of 3)
against `main`'s 521.5 s; `src/` +534 lines. The work view's request: Linux +5 %, then
+1…+11 % after the fix; the Mac +109 % at first (`--no-optional-locks` kept `status` from
storing the refreshed index; Apple git's racy entries re-read every call), gate #1031
rejected, fixed (`status` stores the index again, no agent program runs on it: probed on
2.54), then +2…+4 %. Manual: Linux and the Mac both, protection confirmed on both (the
Mac with config hooks live). A repository-only filter is no longer run; a start warning
says how to keep it (the human's choice). Open: live e2e not run (runtime, providers
changed) — until 0.53.0rc1's live run.
Check: an integration test per vector: an agent plants it in its worktree (and in the
repository's common config, which every worktree of the session shares) and then the
server's git operations on that worktree run — the work state, the finish preview, the
merge check, the run's close, the worktree's removal — and the planted command never runs
(a marker file not created); the list of vectors comes from the experiment; the human's own
git in their checkout is out of scope (same OS user; recorded in the docs). CHANGELOG
(`### Fixed`), plainly: the server's git no longer runs settings and hooks an agent left in
its worktree.
Experiment before (Linux and Mac, with the git versions LADO supports): which config keys
and files make `git status`, `diff`, `log`, `merge-base`, `worktree add/remove`, `branch -d`
and `fetch` run a program — at least `core.fsmonitor`, `core.hooksPath` and the hooks
themselves, `diff.external`, `diff.<x>.textconv`, `filter.<x>.clean/smudge/process`,
`core.pager`, `core.sshCommand`, `include.path`/`includeIf`, `credential.helper`,
`protocol.ext.allow` — and which of them `-c key=` on the command line, `GIT_CONFIG_*` or
`--no-optional-locks` neutralise; the result is the step's list.
Touches: `src/lado/runtime.py` (`_run_git` and its callers), `runs.py`, `projects.py`,
`server/` (git reads), `docs/design/agents.md` or `docs/design/agent-api.md` (the git rule),
`docs/research/isolation-threats.md` (T4's row), `CHANGELOG.md`.
Notes: the only step of the epic that closes a real hole now (the statement). The rule in
force: "the trusted side never opens a repository directory a sandbox has written to"
(isolation-plan, Decisions); this step makes the server's git safe where it still does;
S4 moves it behind `GitWorkspace`. The read-only fingerprint runs on the agent's side and
is not this step's (the stage "its own OS user").

### S3 — `ExecutionBackend`: one interface for starting and driving agents (M2b-1)
Status: done (LAD-438, PR #496, merge 71723cba, 2026-12-25). Built: `src/lado/execution.py`,
`ExecutionBackend` with its tmux implementation; a session's backend comes from the socket
it recorded (`execution.for_session`), so every verb reaches that session's tmux server from
any thread; host functions (login windows, the uninstall's teardown) apart from the verbs;
`tests/test_execution_imports.py` allows `lado.tmux` only in `execution.py`, `tmux.py`,
`gui_session.py` (and the doctor's version names). Fixed: the UI's composer, answers and
terminal reach a session on another tmux socket (red on `main`, by hand on Linux too).
Measured: the longest `integration` shard 498 s (median of 3) against `main`'s 518 s; `src/`
+503 −187. The terminal open +12–18 % on Linux at first (the session row read twice),
fixed (0753c062); the Mac −7…+3 %, delivery level on both. Manual: Linux and the Mac, all
pass; the gate's popup seen on the Mac (tmux 3.7c), not on Linux (tmux 3.2: an older bug,
LAD-439). Open: live e2e not run (runtime, agent_env, providers changed) — until
0.53.0rc1's live run.
Check: a grep-style test that no module but the execution module, `tmux.py` and
`gui_session.py` imports `lado.tmux` (the names other modules use for no agent verb moved
or allow-listed by name); every start, kill, liveness check, typed delivery, terminal,
popup and attach command goes through the interface; the whole suite green unchanged
(`fake_tmux` still works); the UI's composer, its answers to questions and an agent's
terminal reach a session started on another tmux socket than the server's (an integration
test that fails before the change).
Experiment before: none — a mechanical move behind an interface, protected by the
unchanged suite.
Touches: a new execution module, `runtime.py`, `cli.py` (`lado attach`), `terminal.py`,
`runs.py` (`_popup`), `logins.py`, `uninstall.py`, `server/feed.py`, `mcp_server.py`,
`agent_env.py`, `docs/design/modules.md`, `docs/design/agents.md`.
Notes: takes the BACKLOG entry "Some of the UI's calls into a session type on the server's
tmux socket, not the session's" (carried item, Q6b) and closes it. The old M2b-1's call
list is from A1; recheck it (`loop.py:79` goes with S1).

### S4 — `GitWorkspace`: all of the core's git on a session's repository (M2b-2)
Status: done (LAD-440, PR #497, merge fd40481d, 2026-12-26). Built: `src/lado/git_workspace.py`,
`GitWorkspace` and `LocalGitWorkspace` over the unchanged `trusted_git`; results are parsed
values (`WorkState`, `Commit`, `WorktreeEntry`, `ReportedPath`); every git of `runtime.py`,
`runs.py`, `uninstall.py`, `server/launch.py`, `commit_authors.py`, `projects.py`,
`providers/gitpaths.py` goes through it; `LadoError` and its kin moved to `errors.py`;
`tests/test_git_workspace_imports.py` allows git processes only there (allow-list:
`gitcache`, `clone`, `setup`, `scratch`, `fingerprint`, each with its reason). Decided
(questions #14605, #14607, #14609): size as net growth; no bound on the submodule walk;
the UI's reads on the server's environment, a finish and a run's close on the session's.
Fixed on the way (review F1): the projects' unpushed scan waited on another lock past its
time limit. Measured: the longest `integration` shard 529 s against a bar of 531 s (thin);
`src/` +869 −542. Manual: Linux (timing ±5 %, the git part level) and the Mac (git work
0 % / −0.6 %, finish preview +0.3 % / +0.4 %), protection confirmed with live hooks.
Nested submodules: Linux 3.5–5 ms each, the Mac 15–28 ms each (Apple git; unchanged from
`main`; the BACKLOG entry has Linux's figures only). Not by hand: closing a run with a live
worker (integration tests cover it). Open: live e2e — until 0.53.0rc1's live run.
Check: a grep-style test that the low-level git call is made only in the git-workspace
module; its results are typed as untrusted data (no path from them opened by the core);
S2's protections live there and S2's tests still pass; the UI's git reads (the finish
preview, an agent's details) go through it too (carried item, Q6a), their time measured
before and after on a repository with a large worktree (a number in the pull request; past
+20 % ask the human).
Experiment before: none, unless the design finds an assumption (then on both OSes).
Touches: a new `git_workspace.py`, `runtime.py`, `runs.py`, `server/models.py`, the UI's git
entries, `hooks.py` (only where it calls the core's git), `docs/design/modules.md`.
Notes: named `GitWorkspace`, not `Workspace` (taken by `server/models.py` and the projects
folder).
From S2's review: `trusted_git` moves behind `GitWorkspace` without changing its rule (S2's
"Out of scope"); its tests (`tests/test_trusted_git.py`, `tests/integration/test_git_vectors.py`)
stay green. The UI reads' timing is measured on both machines, the Mac in particular (S2:
Linux +5 %, the Mac +109 % for the same change; Apple git and APFS differ), the work view's
request on a fresh worker of 3000 files. Unbounded recursion into nested submodules in the
work state (slowness, not a program run; S2's residual risk) — check it there.

### S5 — The launch bundle, part 1: its types, `providers/base.py` and Claude Code (M2b-3a)
Status: done (LAD-441, PR #498, merge 11dc1a12, 2026-12-26). Built: in `providers/base.py`
the bundle's types (`Bundle`, `Text`, `Json`), the placeholder `${LADO}` for LADO's
interpreter, `Provider.render` (pure) and `Provider.materialize` (writes, puts the local
interpreter in, then `first_hook_blocker`), `base.prepare` wrapping the others'
`launch_command`; the interpreter a parameter of `run_module`, `hook_argv`, `mcp_server`,
`mcp_exec.wrap`; Claude Code and the tests' fakes render (`FakeCodexProvider` does not).
A golden record of 10 Claude Code and fake launches, taken on `main` first, equal byte for
byte. Declined in review: F1 (the no-prompt-on-argv test checks `launch_command`'s
signature, empty for a renderer), F2 (`${LADO}` put into every JSON string, not only known
places), F3 (`renders()` true with `render` returning `None` would pass the placeholder on);
all minor, to S8/S9. Measured: the longest `integration` shard 462 s against `main` 478 s
(by job times; `main` had two runs that day); `src/` +228 −77. Manual: Linux (files equal
to `main`, Kilo end to end, launch +1.3 %, the Claude stand-in +0.8 %) and the Mac (a real
Claude Code session, trust, first run and the key's approval recorded as on `main`, launch
−0.9 %). Open: live e2e — until 0.53.0rc1's live run.
Check: for Claude Code `render` is pure (no file written, no process started, a unit test),
`materialize` writes what the launch writes today (a test comparing the files and argv
before and after on a test home); `edit_config` happens at materialize time; the tests'
fake provider implements the same two halves (S6b needs it); smoke green for Claude Code; the
manual check starts a real Claude Code session on both machines.
Experiment before: none planned; the design names one if the materialize order (links,
trust) rests on an assumption.
Touches: `providers/base.py`, `providers/claude.py`, `runtime.py` (the launch), the tests'
fake provider, provider tests, `docs/design/agents.md`.
Notes: S8 and S9 reuse its types.

### S6a — Paths as handles of a place (M2b-4, without its column)
Status: done (LAD-442, PR #499, merge 4a1fbe4a, 2026-12-27). Built: `src/lado/places.py`
(`Place`, `LOCAL`, `Handle` of a place and an absolute `PurePosixPath`, `ForeignPlace`; the
only makers of handles from records: `of`, `repo`, `worktree`, `run_worktree`,
`agent_folder`, `local`); `ExecutionBackend.place`, `GitWorkspace.root`/`place`/`at`/
`handle(reported)`; the seams' verbs take handles and refuse a string (`TypeError`) or
another place (`ForeignPlace`); `render` gets the agent's folder as a handle, `materialize`
resolves it; Codex/OpenCode/Kilo refused at another place by name;
`tests/test_place_handles.py` (AST). One behaviour difference: a run's worktree restore
asks git (`gone`), so a plain file where it was gives git's "already exists". Fixed in
review: F1 (projects made a handle from git's text past its workspace), F2 (a
`ForeignPlace` swallowed as "no repository"). Declined: E1 (one more git call at a run's
restore), E4 (the AST test matches seam verbs by bare name: a false alarm would be loud),
E5 (one more SQLite read per launch). Measured: the longest `integration` shard 494 s
against `main` 508 s; `src/` +351 −145. Manual: Linux (Kilo; launch +6.7 %, work view
+5.5 %, the restore seen) and the Mac (real Claude Code; launch −0.9 %, work view −1.0 %).
Not by hand: the old plain-file behaviour on `main` (OpenRouter credits ran out).
Open: live e2e — until 0.53.0rc1's live run.
Check: the paths the core keeps for agents and runs (an agent's folder, a worktree, the
session's repository) are handles of a place — a place and a path in it — wherever the core
crosses `ExecutionBackend`, `GitWorkspace` or the launch bundle (S3–S5); for the local
backend the path is today's absolute path and nothing changes (the whole suite green
unchanged); no schema change (decision B1): the place of every session is the local one,
not stored.
Experiment before: none — a refactor under the unchanged suite.
Touches: `runtime.py` (`spawn_worker`, the worktree path), `runs.py`, `state.py` (types
only), the execution and git-workspace modules, `providers/base.py`, `docs/design/modules.md`.
Notes (from S5's "Out of scope"): `render` takes today's absolute paths; the bundle's
paths become handles here. (From S4's review:) the providers' use of the paths git reports (a trust entry, a sandbox's writable folder) is typed `ReportedPath` and unchanged; it belongs here (S4's "Out of scope"). split from the container step (critic's P19): a core refactor that merges on its own, apart from
the test backend and the transport.

### S6b — A test-only container backend and a contract test: the walking skeleton (M2b-10)
Status: done (LAD-443, PR #500, merge 26f43271, 2026-12-29). Built: `tests/container_place.py`
(`ContainerPlace`, `ContainerBackend`, `ContainerGitWorkspace`, `launch_fake` through the
seams in the runtime's order, a registry read by the test server), `tests/backend_contract.py`
run by `tests/integration/test_backend_contract.py` (local) and
`tests/container/test_container_contract.py` (container), `tests/container/test_agent_in_container.py`
with `KNOWN_GAPS` as strict xfails (9: hooks.log, the queue, the CLIs' folders, LADO's
variables, the launch files, the temp folder, skill links, `git_workspace.at` local only, a
server restart's new port); in the product (+93 −10): a test-only TCP listener of the Agent
API (`server/agent_socket.py`; no flag, variable or setting opens it), the client's TCP
branch (`agent_client.py`), the neutral `ExecutionError`/`ProgramMissing` (`errors.py`), the
import test catching `execution.tmux.<name>`. OQ1 decided by the experiment (record row 10):
a mounted socket works on Linux and fails on Docker Desktop (EOPNOTSUPP); TCP with the token
on both (~1 ms a call), on Linux on the bridge gateway (read, never written), on the Mac
through `host.docker.internal`. Fixed in review: F3 (the container's git refused the
worktree exclusion a worker's launch needs), F1, E3, X1, X2; from the Mac run M1 (the
helper matched docker's words case-sensitively; Docker 29 writes them in lower case; a unit
test covers both). Declined: F2, X3–X7, X9, X11, E1, D1 (PR text). Measured: the longest
`integration` shard 516 s against 508 s (+1.6 %); the container job's longest cell 331 s
against 341 s. Manual: Linux (Docker 27.0.3; 23 passed, 9 xfailed; Kilo session; launch
−0.3 %) and the Mac (Docker Desktop 4.102, engine 29.10.1; session; launch +0.5 %; the
container tests 23 passed, 9 xfailed after the fix). Not checked: newer Docker text changes
in CI (its Docker is older than 29; this case is a unit test); the leftover-process check
is off on macOS 27 (pytest's note; not this step).
Check: a backend under `tests/` (not shipped, Q7a) runs the fake agent in a Docker container
where `LADO_HOME` and the tmux socket do not exist, through `ExecutionBackend`; the fake
agent's launch bundle (S5) is materialized into the container's place (S6a's handles); the
agent reaches the server and its hooks and MCP calls are answered; a contract test runs
the same cases (start, alive, type, kill, terminal bytes, the git workspace's operations)
against the local backend and this one, green on both; marker `container`; on Linux CI and
on Docker Desktop for Mac (the human's manual run, Q7b). The transport (OQ1), if it adds a
TCP listener to the server: it listens only when asked (by the test backend; never by
default), only on an address other machines cannot reach, and a call without a valid
token is refused (negative tests for each); who else on the machine can connect is written
down from the experiment. What does not work in the container yet is listed and expected,
each with the step that ends it — the first entries of S7's known findings: `hooks.log`
and the on-disk queue under `LADO_HOME` (S10), the CLIs' config and state folders under
`LADO_HOME` (S11; the fake agent's config comes in the bundle), `LADO_HOME`,
`LADO_TMUX_SOCKET`, `LADO_ENV_DIR`, `LADO_REPOS` in the agent's environment (S15). Decides OQ1.
Experiment before (Linux and Docker Desktop for Mac): a mounted socket's owner and mode as
the container sees them, and TCP with the token — reachability, the latency per call
(record row 10's 0.3 ms and 0.8 ms rechecked), who else on the machine can connect.
Touches: `tests/` (the backend, the contract test, fixtures), `docs/testing.md`,
`docs/design/agent-api.md` (row 10 decided), `docs/research/isolation-threats.md` (T13, T14
if a TCP listener is added), and in the product only what the chosen transport needs.
Notes (from S3's review): the import test does not catch `execution.tmux.<fn>` (S3's declined F5): the second backend is where a bypass would matter, so close it here; a neutral base class for the backends' errors comes with this backend (S3's "Out of scope"). From S4's design (the human's answer to question #14609): the UI's git reads run on the server's environment, a finish on the session's; with a container backend the two really differ, so revisit the rule here. From S5's design: the launch bundle covers the provider's files only; LADO's own launch files (the agent's temp folder, the on-disk queue, the token record, `env.json`, the lead's skills, commit authors, gh/glab configs) stay with `runtime`, so the container needs them by another way — list each as a known finding with the step that ends it (S10, S11, S15) or materialize it here. in LADO's image `LADO_CONTAINER=1` is image-wide (carried item, Q6c): look at it
here and in S15, fix only if it reproduces. From S6a: the test backend makes its own
`Place` (an open value) and its git workspace's handles; `tests/test_place_handles.py`
matches the seam verbs by bare name (declined E4) — a new backend's verbs may need the
list widened; the UI server's reads of a session's folder outside the seams (does it
exist, which project) stay host-side. Environment (found 2026-12-27): `lado-check` has
Docker but its user may not reach the daemon (not in the `docker` group), so the Linux
experiment needs the human's choice of where it runs. From S5's "Out of scope": a place that cannot
see the kits' folders needs the skills copied into it instead of linked — here, or a known
finding.

### S7 — The CI cell "boundary", required from the start (M2b-11)
Status: done (LAD-444, PR #501, merge 235ad1ba, 2026-12-29). Built (tests and CI only, no
product code): canaries of four kinds around the container place (a file in the agent's
folder under `LADO_HOME`, another running session's secret, another project's secret, the
tmux socket's name) with controls in the agent's sight; the fake agent's `probe` (its
environment, the process list, processes' environments, files changed in the run; only
hashes reported); the known findings part of `KNOWN_GAPS`' entries, one list (red on a new
finding, on a listed one no longer found, on a control not found); the required job
`boundary` in `ci-ok` (amd64, its own image, prints `docker version`), `container` without
it; marker `boundary`, `make test-boundary`. The epic's gate (#14851): the list empty except
the gaps only a shipped backend closes; each new such entry needs the human's yes. Skill
links end with S11 (#14849). Measured: the longest `integration` shard 488 s against `main`
507 s (−3.7 %); `boundary` 117–142 s, not the slowest job. Declined in review, to BACKLOG:
F1, F3, F4 (in 7423152c); F11, F12 (the other session's temporary-folder check is silent on
a reused machine: a leftover `p-other-app` from an earlier run, or a leak to `/tmp` while
`TMPDIR` is set) — carried to S10. Manual: Linux (11 passed, 9 xfailed; red once; a
`/tmp` leftover fixed) and the Mac (Docker Desktop 4.102, engine 29.10.1: the same; nothing
left, the human's `lado:local` and `~/.docker` untouched). Open: none.
Check: a CI job, a member of `ci-ok` (Q7c), runs agents on the container backend with
canaries — a unique value in a file in `LADO_HOME`, in another session's secret, in another
project's secret and in the tmux socket's path; the fake agent's steps look for each (its
environment, files, `ps` and `/proc/*/cmdline`), and the job fails when one is found that
is not on the list of known findings kept in the test; the list starts with S6b's entries,
each naming the step that removes it; a new finding fails the job (shown red once on
purpose); the same run documented for the human's Mac (one command, Docker Desktop); the
new job's CI time measured (it runs beside the others; the longest `integration` shard
must not grow).
Touches: `.github/workflows/ci.yml`, `tests/integration/fake_agent.py` (probing steps),
`tests/` (the cell's tests), `docs/testing.md`.
Notes (from S6b): the known findings start from S6b's `KNOWN_GAPS`
(`tests/container/test_agent_in_container.py`): one list, not a second one that can drift;
two of its entries name no step of this plan (`git_workspace.at` serves this machine only;
a server restart gives the TCP listener a new port) — they end with a shipped backend
("Later"); the skill links end with S8/S9 or "Later", decide at design. The test backend's
helper mirrors the runtime's launch order (D1 of S6b's design): the cell is where a drift
would show; keep its guard. CI's Docker is older than the Mac's 29.x: docker's words differ
between versions — match them case-insensitively or by exit status, and print `docker
version` in the job. Environment: `lado-check`'s user is in the `docker` group since
2026-12-29, but the daemon is shared with other people's services — a check touches only
the objects it made, never a prune; the build cache grows ~2 GB a build and is left.

### S8 — The launch bundle, part 2: Codex (M2b-3b)
Status: done (LAD-446, PR #503, merge 23196661, 2026-12-30). Built: `CodexProvider.render`
(pure) returning a `CodexBundle`, and `write_launch` (a provider step inside the base's
`materialize`) for the place's facts: the installed Codex's models for a server's
catalogue, LADO's hooks' trust hashes over the written command, the sandbox's probe; the
base gained `Toml` (writer moved to `toml_text.py`), a file's mode, `folders`, `clear` of a
file; the repository's git folders read once by the runtime (`AgentSpec.git`, one
`rev-parse` instead of Codex's ~7), after a worker's worktree exists (review R1: a worker
spawned outside a run got none — fixed and tested); S5's F1–F3 fixed (F2: the interpreter
only in listed places). The golden record gained 13 Codex and fake-Codex cases taken on
`main`, equal byte for byte. Declined in review: R3 (two scenario titles of the
`launch-bundle` spec, "A Codex agent launched" and "Codex at another place", now describe
OpenCode and Kilo only; openspec refuses a renamed scenario in a MODIFIED requirement) —
carried to S9; R4, R5, E1 minor. Measured: `src/` +502 −259 (net ~240); the longest
`integration` shard 539 s against 508 s (+6 %, accepted, #1059). Manual: Linux (Codex
0.162.1 on OpenRouter: files equal to `main`, a session end to end, a worker's commit in the
sandbox, launch +18 %, mostly OpenRouter's slow answer to `lado start`'s model check; the
launch part +2 %) and the Mac (Codex 0.163.0, the human's ChatGPT login linked, the same;
launch +0.2 %; 3 of 8 branch starts slower in Codex's own start, likely chance). The
OpenRouter key on `lado-check` had expired and was replaced by the human on 2026-12-30
(about 3.9 USD left). Open: live e2e — until 0.53.0rc1's live run.
Check: as S5 for Codex (`CODEX_HOME`, its login settling); smoke green for Codex; a real
Codex session on both machines.
Touches: `providers/codex.py`, provider tests (`tests/test_providers.py`, `tests/test_codex.py`).
Notes: may run alongside S9 on the human's word: both change `tests/test_providers.py`;
the one merged second rebases and resolves it. From S5's review (declined, to revisit when
more providers render): F1 — `test_no_prompt_or_input_on_the_command_line` checks
`launch_command`'s signature, which is empty for a renderer: check `render` instead; F2 —
`_put_lado` puts the interpreter into every JSON string, a kit MCP server's args and env
included; F3 — a provider whose `renders()` is true but whose `render` returns `None` would
pass `${LADO}` on unreplaced: refuse it. S8 and S9 each check these for their providers.

### S9 — The launch bundle, part 3: OpenCode and Kilo (M2b-3c)
Status: done (LAD-447, PR #504, merge 730c9bcf, 2026-12-30). Built: OpenCode and Kilo
render (pure) and `write_launch` in materialize, as Codex; the base gained `file_env` (a
variable whose value is one of the bundle's files' text: `KILO_CONFIG_CONTENT`,
`OPENCODE_CONFIG_CONTENT`); the old path removed (`launch_command`, `renders`, `link_skills`,
`prepare`'s fallback), `render` now required of every provider; R3 closed (the two scenario
titles). The golden record gained the family's launches taken on `main`, equal byte for
byte. Fixed in review: F1 (the warning for a user-set config variable was lost). Declined:
F3 (an unused default), F4 (latent: a provider with both `file_env` and a login wait would
start its waiting window without its config; none has both today — carried to S13's notes).
Measured: `src/` +128 −120 (net +8); the longest `integration` shard 518 s against 518 s
(+0 %). Manual: Linux (Kilo 7.8.44 end to end, launch +3.8 %; OpenCode 1.18.35 hangs at
start on `lado-check` with any plugin, `main` too, so only its launch files there) and the
Mac (Kilo 7.8.3 and OpenCode 1.18.34 end to end on OpenRouter; Kilo +0.5 %, OpenCode +0.9 %
over 16 pairs; the human's own login and config files unchanged; 3 of 57 starts refused by
the model check's 5 s). Open: live e2e — until 0.53.0rc1's live run.
Check: as S5 for OpenCode and Kilo; `make test-js` green; smoke green for both; real
sessions on `lado-check` (Kilo and OpenCode on OpenRouter) and on the Mac.
Touches: `providers/opencode_family.py`, `opencode_plugin.js`, `opencode_tui_plugin.js`,
`providers/kilo.py`, `providers/opencode.py`, `tests/js/`, `tests/test_providers.py`.
Notes: S5's F1–F3 are fixed in S8 for every provider that renders; check they hold for
OpenCode and Kilo. From S8's review (R3, declined): two scenario titles of the
`launch-bundle` spec ("A Codex agent launched", "Codex at another place") describe only
OpenCode and Kilo since S8; this step's change of those requirements retitles or removes
them. From S8's runs: time the launch part (the CLI's return to the first hook) apart from
`lado start`'s model check, eight pairs or more; the branch drew more slow starts in S8
(likely chance) — watch it here. S8's `CodexBundle` + `write_launch` is the example of a
provider with place facts.

### S10 — The agent's own files, part 1: logs, the journal, the queue, the baseline (M2b-5)
Status: in progress (LAD-449, run task/lad-449)
Check: an agent's processes write and read nothing under a path found from `LADO_HOME`:
`hooks.log` and the error journal reach the server through the Agent API (where `hooks.log`
lives for a client without `LADO_HOME`: OQ4; `lado log` and the error journal show what
they show today); the on-disk queue and the read-only baseline live in the agent's own
folder, outside `LADO_HOME`, whose path the launch gives; a grep of the agent-side modules
(`agent_client.py`, `hook_entry.py`, `hooks.py`'s client part, `mcp_stdio.py`, `agent_queue.py`)
finds no other read of `LADO_HOME`. Way back: entries queued at the old path before
`lado update` are still read by the server after it (or the update drains the queue first);
after `lado update 0.52.x` the older `lado log` finds `hooks.log`, or the pull request says
that this build's `hooks.log` history is not seen after a rollback — checked by hand on
both machines. The agent's own folder goes when the agent stops for good, with its session,
and with `lado uninstall` (a test each). The cell's list loses these entries.
Touches: `hooks.py`, `hook_entry.py`, `agent_client.py`, `agent_queue.py`, `mcp_stdio.py`,
`telemetry.py`, `agent_api.py`, `providers/base.py` (`queue_folder`, the paths the launch
gives), `runtime.py` (removal with the agent and session), `uninstall.py`, `log.py`, the
tests of the old M2b-5, `docs/design/agents.md`.
Notes: where exactly the agent's own folder lives (a per-agent folder LADO creates, its
owner and mode) is the design's, with an experiment on both OSes if it rests on an
assumption (e.g. the macOS temporary folder's lifetime). From S7's review (F11, F12,
declined): the boundary cell's check of the other session's temporary folder is silent when
a `p-other-app` of an earlier run is left on the machine, and looks under one parent only
(`$TMPDIR` or `/tmp`); when this step moves the agent's temporary folder, make that check
fail loudly on a leftover and look under both, or put both in BACKLOG.

### S11 — The agent's own files, part 2: the CLIs' config and state folders (M2b-5, extended)
Status: planned
Check: the agent CLIs' config and state folders (today `LADO_HOME/agents/…` and
`LADO_HOME/agent-state/…`) live in the agent's own folder (S10); a running session survives
`lado update` across the move (logins kept, a resumed conversation still resumes); way
back: after `lado update 0.52.x` its sessions find their folders (or the step leaves them
where an older release looks) — by hand on both machines, named in the pull request;
`lado uninstall` and the agent's removal take the moved folders too (a test); the cell's
list loses these entries.
Experiment before (Linux and Mac, four CLIs): what each CLI keeps in its config and state
folders (logins, conversation history, trust), and what breaks when they move. Threshold:
if the experiment shows the CLIs need different handling beyond the folder's path (a
login, history or trust to carry over in its own way), the step splits per provider at
design, as S5, S8, S9 (S11a Claude Code, S11b Codex, S11c OpenCode and Kilo).
Touches: `providers/base.py` (`config_path`, `state_path`), each provider, `runtime.py`,
`uninstall.py`, `docs/design/agents.md`.
Notes: split from S10 because it changes an on-disk layout users' sessions depend on.
From S6b's Linux check: Kilo started by LADO writes into the user's own Kilo folders
(`~/.config/kilo/.bash-permission-migrated`, `.gitignore`, `~/.local/share/kilo-uts/`,
`~/.bun/`), on `main` too — the CLI's own state, not LADO editing its config; the experiment
lists what each CLI writes under the user's home and decides what moves (the principle
"never touch the user's global agent config"). From S7's design (the human's answer to
#14849): the boundary cell's gap "skills linked, not copied" ends here — copy skills only
for a place that cannot see the host's folders; a local agent keeps its links.

### S12 — The git credential helper through the Agent API (M2b-6)
Status: planned
Check: the helper in an agent's git config has no `--home` and reads no file: it asks the
server with the agent's token; the server answers only for the git servers the session may
use (OQ3, decided in the design), and an agent of session A asking for a server not
allowed to A gets nothing (a negative test); glab's `valueFromCommand` the same; the
certificate path given by the launch, not under `LADO_HOME`; an old agent's helper argv with
`--home` keeps working until its session restarts; a real push to a saved server through
the helper on both machines; the cell's list loses these entries.
Experiment before: none planned beyond the manual push; the design names one if glab's or
the certificate's path rests on an assumption.
Touches: `git_credential.py`, `git_servers.py`, `agent_api.py`, `providers/base.py`,
`docs/git-servers.md` if it describes the helper.

### S13 — `lado login-wait` through the Agent API (M2b-7)
Status: planned
Check: the agent's login-wait window reads no secret folder and writes no `lado.db`: it
asks the server "may I start" and blocks; a real first login on both machines (a CLI not
logged in, the window opened, the agent starts after the login); the cell's list loses
these entries.
Touches: `login_wait.py`, `logins.py`, `agent_api.py`, `tests/test_login_wait.py`,
integration `test_provider_logins.py`.
Notes (from S5's "Out of scope"): the waiting window calls `first_hook_blocker` once logged
in, outside the launch bundle's materialize; it stays where the agent runs.
From S9's review (F4, declined): `_before_window` builds the waiting window's environment
from the launch before materialize, so a provider with a `file_env` variable that also
waits for a login would start its waiting window without its config; none has both today
(Kilo and OpenCode need no login): when this step moves the window, give it the whole
launch environment, or refuse a provider with both.

### S14 — Who brings the server back once agents cannot (split from M2b-8)
Status: planned
Check: an agent's hook or `lado mcp` no longer starts `lado server` itself; who does is
OQ2, decided in the design (recommended: `lado start`, `lado attach`, the UI and the
sessions' passes only); an agent that finds no server queues on disk as today and its
failed call names why, in words a user understands; the docs (`docs/cli.md`,
`docs/design/agent-api.md`) and a CHANGELOG line say what a user sees when the server is
down; an integration test: the server killed mid-session, the agent's events queued, the
server brought back by the chosen starter, the queue read.
Touches: `agent_client.py`, `server_start.py`, `hook_entry.py`, `mcp_stdio.py`, `cli.py`,
`docs/cli.md`, `docs/design/agent-api.md`, `CHANGELOG.md`.
Notes: split from S15 because it changes what a user may notice (a down server is no
longer brought back by an agent), apart from the environment's cleanup. From S1:
`lado start`/`lado attach` already restart a server of another version (and refuse or
warn when it does not stop); hooks never do; a restart cuts in-flight calls of other
sessions' agents, as `lado ui`'s restart does — the design builds on that path.

### S15 — The agent's environment without LADO's variables: the gate (M2b-8)
Status: planned
Check: an agent gets no `LADO_HOME`, `LADO_TMUX_SOCKET`, `LADO_ENV_DIR`, `LADO_REPOS`, only the
token, the API address, its own folder's path and its session and agent names; the whole
integration suite runs with those variables unset on the agent's side, and the agent side
never falls back to `~/.lado` (a test with a canary home); the `LADO_CONTAINER=1` look (S6b)
closed; the cell's list of known findings is empty — the epic's gate, with the contract
test green on both backends and the integration suite green.
Touches: `providers/base.py` (`agent_env`), `agent_env.py`, `agent_client.py`,
`docs/design/agents.md`, `docs/design/agent-api.md`, `CHANGELOG.md` if a user can notice
(an agent's shell no longer finds `$LADO_HOME`).

### S16 — No secrets in LADO's command lines or tmux's `-e` (M2b-12)
Status: planned
Check: a unit test that a canary secret appears in no argv LADO builds and in no tmux `-e`
(the recorder of `fake_tmux`); an integration test that `ps` of a running session shows no
canary; the audit's list (every `subprocess` and tmux call carrying a value from a secret
layer, message text in argv included) in the pull request with the fate of each.
Touches: `tmux.py` (`popup_command`), `runs.py` (`_popup`), `logins.py`, `git_servers.py`,
`mcp_exec.py`, the execution module.
Notes: mostly met already (the 2026-12-23 review): what is left is message text in argv.
Its files overlap S12 (`git_servers.py`) and S13 (`logins.py`), so it is not marked as a
parallel candidate; its place may move earlier at a review. From S5's "Out of scope":
`env.json` still holds keys on disk until the window reads it; without keys is a later
change — look at it here (a file, not argv: name it in the audit's list with its fate).
From S7's design: the boundary cell's probe does not read what the agent received (its
input, the messages' text), so a secret leaking through a message's text is not caught
there — this step's audit covers the message text; say whether the cell should probe the
agent's input too (BACKLOG [1] of S7's review).

## Open questions

| Id | Question | Decided at | Recommendation |
|---|---|---|---|
| OQ1 | How an agent in a container reaches the server (record row 10; T13, T14) | S6b's design, after its experiment | The socket on native Linux; TCP with the token on Docker Desktop, needed anyway since the Mac runs the cell (Q7b, Q8a) |
| OQ2 | Who brings the host's server back when agents cannot | S14's design | `lado start`, `lado attach`, the UI and the sessions' passes only; an agent queues on disk as today and its failed call names why (Q8b) |
| OQ3 | Q-7: which saved git servers a session's agents may use | S12's design | The hosts of the session repository's remotes; the per-project list with the stage "its own OS user or container per session" (Q8c) |
| OQ4 | Where `hooks.log` lives for a client without `LADO_HOME` | S10's design | In the agent's own folder, read by `lado log` through the server |

## Later

- **`sessions.backend`, the place of a session recorded in `lado.db` (M2b-4's column)** —
  only a user-facing second backend reads it; deferred with it (decision B1) — the stage
  "its own OS user or container per session" or the runner.
- **Secrets per session and a narrow `gh`/`glab` token per project with `lado doctor`'s
  check (M2b-9)** — under one OS user an agent can read every token on disk, so a filter is
  only a courtesy; it becomes real with a separate OS user — the stage "its own OS user or
  container per session" (isolation-plan, Far stages 1).
- **Agent key rotation (M2a-14)** — the same stage.
- **The gaps only a separate OS user closes** (the 2026-12-23 review): the token signing
  key and the UI's token readable by agents; the `lado` CLI unauthenticated; one tmux server
  for every session; `/proc/<pid>/environ`; the read-only fingerprint computed on the agent's
  side — the same stage.
- **A container backend for users** — the test-only one stays in `tests/` (Q7a); a real one
  is the same stage or the runner's. It also ends two of S6b's known gaps: `git_workspace.at` for a
  handle of another place, and the agent learning the TCP listener's new port after a
  server restart. Its shape, talked over with the human on 2026-12-28: one container per
  session (the human's view), agents inside it apart by their own OS users; for LADO in
  Docker, a sibling container started through the host's Docker socket, which only LADO
  holds, never an agent (proposed, not yet decided), not Docker in Docker.
- **The human's own git in their checkout** running what an agent planted in the
  repository's common config — same OS user today, so no escalation; it matters once agents
  run as another user — the same stage; S2 records it.
- **Git keeps adding ways to name a program in its config** — S2 closes the commands on the
  real config by fixed `-c` overrides, so a key git adds later is open until it joins them;
  re-run S2's experiment script (`docs/superpowers/reports/2026-12-24-git-vectors-experiment.md`)
  on each new git LADO supports — a release checklist item or a periodic task; the human
  decides.
- **A remote helper with its own `protocol.<x>.allow`** in the repository's config (S2's
  declined F12): it runs only a `git-remote-<x>` from LADO's own PATH, not an agent's program —
  the stage "its own OS user", when PATHs part.
- **A partial clone's missing objects**: LADO's git fetches nothing now, so a worker's new
  worktree on a commit whose files were never fetched fails (documented in `docs/install.md`);
  a task of its own if users meet it.
- **LAD-439: a gate's popup never shows on tmux 3.2, and the failure is silent** (found in S3's
  Linux check; `main` has it too) — a tracker task outside the epic, derived from LAD-438, on
  the human's word (2026-12-25).
- **The cost of many submodules on the Mac** (S4's Mac check: 15–28 ms each on Apple git,
  3–5 times Linux; 100 submodules ≈ 1.5 s per work view) — the BACKLOG entry carries
  Linux's figures only; add the Mac's when it is next touched, a task of its own if users
  meet it.
- **`lado start` refuses when a model server does not answer its model check in 5 s**
  (S8's Linux check, OpenRouter slow once; `main` has it too) — outside the epic; a task of
  its own if users meet it, on the human's word.
- **A unit test of `lado mcp`'s front end that saw LADO's database at schema version 0**
  (`tests/test_mcp_stdio.py`, once on Python 3.10 at S8's merge, green on a rerun) — the
  integrator's question #14955 to the human: a tracker task outside the epic on their yes.
- **`lado start`'s 5 s model check, seen again** in S9's Mac check: 3 of 57 starts refused
  on a healthy connection to OpenRouter — the entry above; the human decides on a task.
- **LAD-448: Codex's macOS smoke test flaky** (the model server does not see `list_agents`;
  once in S9's CI, green on a rerun) — a tracker task outside the epic, linked to LAD-446
  and LAD-447, on the human's word (#14968).
- **A web UI test of the launch dialog flaky** (`web/src/Launch.test.tsx`, "a CLI not
  logged in": once at S9's merge on loaded runners, green on a rerun) — the integrator's
  question #14994 to the human: a tracker task outside the epic on their yes.
- **OpenCode 1.18.35 hangs at start on `lado-check`** whenever its config names any plugin
  (CPU-bound in its own install of `@opencode-ai/plugin`; `main` too; the Mac's 1.18.34 does
  not) — OpenCode's own; later Linux checks try the newest OpenCode first and run it end to
  end on the Mac only while it hangs; a task if users on Linux meet it.
