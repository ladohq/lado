# Plan: Session isolation, M2b — seams and hygiene (LAD-435)

## State
Phase: plan · Epic run: epic/epic-m2b-seams · Branch: base (`main`)
In work: — · Next: S1 · Open checks: none yet
Standing rules of the human:
- Every step: a full manual check after it, on Linux (`lado-check`, a checker agent, not the builder) and on the Mac (the human runs a fresh Claude Code session through the step's checklist; the checklist asks for a Markdown report in a temporary file, handed back to the LADO chat); the Linux run first, the checklist fixed from it, then the Mac (decisions Q9).
- Before a step whose design rests on an assumption: a light experiment on Linux and the Mac, its result written into the step's design before the build; a step with none says why (Q9).
- Before each step the plan is reviewed and what is no longer needed is struck out (the statement).
- The longest `integration` shard no longer than ~470 s (the statement).
- One release for the whole epic, 0.53.0; an earlier one only on the human's word (Q4).
- Texts for the human in plain words, behaviour first.
Last review: 2026-12-23, base at c2f065a7

## How the steps map to the statement

The statement's six steps, in its order, become sixteen. One step stays one pull request
(the statement's rule); step 3 is split as the human approved (Q5), and steps 4–6 by the
rule of `epic-files` (a data or on-disk layout change apart from the interface; parts that
merge separately). Two moves of order, both to get a walking skeleton early: the test
container backend and the "boundary" cell (statement step 6) come right after the seams
(S9, S10), and the cell starts required with a list of known findings that every later
step shortens, instead of waiting at the end. The argv audit (M2b-12) is independent and
is a parallel candidate.

| Step | Statement step | Old ids |
|---|---|---|
| S1 | 1 | M2a-13 |
| S2 | 2 | part of M2b-2 |
| S3–S8 | 3 | M2b-1, M2b-2, M2b-3a/b/c, M2b-4 |
| S9, S10 | 6 (moved forward) | M2b-10, M2b-11 |
| S11, S12 | 4 | M2b-5, extended |
| S13–S15 | 5 | M2b-6, M2b-7, M2b-8 |
| S16 | 6 | M2b-12 |

Every step's Check implicitly includes: unit and integration green in CI, smoke green when
it touches a launch, its docs and specs true to the code in the same pull request, and the
manual check on both machines by the standing rule. Listed below is what is specific.

## Steps

### S1 — Remove the in-process path (M2a-13)
Status: planned
Check: no `inprocess` mode left in the code, CI, Makefile, docs or specs (a grep in the
check, with the allowed history: CHANGELOG, `docs/epics/`, `docs/research/`); the CI
dimension gone and the longest `integration` shard measured against ~470 s (a number in the
pull request); a session recorded as `inprocess` or with no mode resumes after `lado update`
in the only mode left, with no line about modes in the update plan or the UI (Q3a), checked
by a test and by hand from a 0.52.0 install with such a session; `LADO_AGENT_API` set in the
shell changes nothing and prints nothing (Q3b); `lado loop` as a command is gone, the
server's passes (`loop.passes`, `loop.wait_for_lock`, `LOCK_WAIT`) stay; CHANGELOG opens
`## 0.53.0 (unreleased)` with a `### Upgrade` line that the variable is gone and can be
removed from a profile. Experiment before: none needed — removal on a path that `server`
mode already replaced since 0.52.0; the one assumption (old sessions resume) is the check.
Touches: `src/lado/mcp_stdio.py`, `agent_client.py`, `providers/base.py`, `runtime.py`,
`self_update.py`, `doctor.py`, `cli.py`, `loop.py` (the command only), `.github/workflows/ci.yml`,
`Makefile`, `tests/` (the mode plugin `tests/agent_api_mode.py` and ~31 files), `openspec/specs/`
(agent-api and others naming the mode), `docs/cli.md`, `docs/design/agents.md`, `docs/design/agent-api.md`,
`docs/testing.md`, `docs/install.md`, `docs/design/modules.md`, `CHANGELOG.md`.
Notes: closes two BACKLOG entries, "A stop right after a start can return before the
start's loop took its lock" and the `lado loop` half of "The session loop and `lado update`
try their lock for only 0.1 s" (its `lado update` half stays). The downgrade to 0.51.x/0.52.x
keeps working (`lado update <older>`; sessions resume in that release's default). The
update rule of the old dev plan §4.1 (new code accepts the previous shape) holds for an
upgrade outside `lado update`: an old agent's hook argv with the mode keeps working until
the session restarts.

### S2 — The server's git runs no code from an agent's worktree (part of M2b-2)
Status: planned
Check: an integration test per vector: an agent plants it in its worktree (and in the
repository's common config, which every worktree of the session shares) and then the
server's git operations on that worktree run — the work state, the finish preview, the
merge check, the run's close, the worktree's removal — and the planted command never runs
(a marker file not created); the list of vectors comes from the experiment; the human's own
git in their checkout is out of scope (same OS user; recorded in the docs). Experiment
before (Linux and Mac, with the git versions LADO supports): which config keys and files
make `git status`, `diff`, `log`, `merge-base`, `worktree add/remove`, `branch -d` and
`fetch` run a program — at least `core.fsmonitor`, `core.hooksPath` and the hooks
themselves, `diff.external`, `diff.<x>.textconv`, `filter.<x>.clean/smudge/process`,
`core.pager`, `core.sshCommand`, `include.path`/`includeIf`, `credential.helper`,
`protocol.ext.allow` — and which of them `-c key=` on the command line, `GIT_CONFIG_*` or
`--no-optional-locks` neutralise; the result is the step's list.
Touches: `src/lado/runtime.py` (`_run_git` and its callers), `runs.py`, `projects.py`,
`server/` (git reads), `docs/design/agents.md` or `docs/design/agent-api.md` (the git rule),
`docs/research/isolation-threats.md` (T4's row), `CHANGELOG.md` (`### Fixed` or `### Security`,
plainly: the server's git no longer runs settings and hooks an agent left in its worktree).
Notes: the only step of the epic that closes a real hole now (the statement). The rule in
force: "the trusted side never opens a repository directory a sandbox has written to"
(isolation-plan, Decisions); this step makes the server's git safe where it still does;
S4 moves it behind `GitWorkspace`. The read-only fingerprint runs on the agent's side and
is not this step's (the stage "its own OS user").

### S3 — `ExecutionBackend`: one interface for starting and driving agents (M2b-1)
Status: planned
Check: a grep-style test that no module but the execution module, `tmux.py` and
`gui_session.py` imports `lado.tmux` (the names other modules use for no agent verb moved
or allow-listed by name); every start, kill, liveness check, typed delivery, terminal,
popup and attach command goes through the interface; the whole suite green unchanged
(`fake_tmux` still works); the UI's composer, its answers to questions and an agent's
terminal reach a session started on another tmux socket than the server's (an integration
test that fails before the change).
Touches: a new execution module, `runtime.py`, `cli.py` (`lado attach`), `terminal.py`,
`runs.py` (`_popup`), `logins.py`, `uninstall.py`, `server/feed.py`, `mcp_server.py`,
`agent_env.py`, `docs/design/modules.md`, `docs/design/agents.md`.
Notes: takes the BACKLOG entry "Some of the UI's calls into a session type on the server's
tmux socket, not the session's" (carried item, Q6b) and closes it. The old M2b-1's call
list is from A1; recheck it (`loop.py:79` goes with S1). Experiment before: none — a
mechanical move behind an interface, protected by the unchanged suite.

### S4 — `GitWorkspace`: all of the core's git on a session's repository (M2b-2)
Status: planned
Check: a grep-style test that the low-level git call is made only in the git-workspace
module; its results are typed as untrusted data (no path from them opened by the core);
S2's protections live there and S2's tests still pass; the UI's git reads (the finish
preview, an agent's details) go through it too (carried item, Q6a), their time measured
before and after on a repository with a large worktree (a number in the pull request; past
+20 % ask the human).
Touches: a new `git_workspace.py`, `runtime.py`, `runs.py`, `server/models.py`, the UI's git
entries, `hooks.py` (only where it calls the core's git), `docs/design/modules.md`.
Notes: named `GitWorkspace`, not `Workspace` (taken by `server/models.py` and the projects
folder). Experiment before: none, unless the analyst finds an assumption (then on both OSes).

### S5 — The launch bundle, part 1: its types, `providers/base.py` and Claude Code (M2b-3a)
Status: planned
Check: for Claude Code `render` is pure (no file written, no process started, a unit test),
`materialize` writes what the launch writes today (a test comparing the files and argv
before and after on a test home); `edit_config` happens at materialize time; smoke green
for Claude Code; the manual check starts a real Claude Code session on both machines.
Touches: `providers/base.py`, `providers/claude.py`, `runtime.py` (the launch), `tests/`
(provider tests), `docs/design/agents.md`.
Notes: the core of S5–S7; S6 and S7 reuse its types. Experiment before: none planned;
the analyst names one if the materialize order (links, trust) rests on an assumption.

### S6 — The launch bundle, part 2: Codex (M2b-3b)
Status: planned
Check: as S5 for Codex (`CODEX_HOME`, its login settling); smoke green for Codex; a real
Codex session on both machines.
Touches: `providers/codex.py`, provider tests.
Notes: may run alongside S7 (disjoint provider files) on the human's word, after S5.

### S7 — The launch bundle, part 3: OpenCode and Kilo (M2b-3c)
Status: planned
Check: as S5 for OpenCode and Kilo; `make test-js` green; smoke green for both; real
sessions on `lado-check` (Kilo and OpenCode on OpenRouter) and on the Mac.
Touches: `providers/opencode_family.py`, `opencode_plugin.js`, `opencode_tui_plugin.js`,
`providers/kilo.py`, `providers/opencode.py`, `tests/js/`.
Notes: may run alongside S6.

### S8 — Paths as handles of a place, `sessions.backend` (M2b-4)
Status: planned
Check: schema 47 → 48 with `sessions.backend` defaulting to `local` (a `MIGRATIONS` step,
`tests/agent_helpers.previous_schema` updated); the core uses the handle where it crosses
the backend (S3, S4, S5–S7); nothing changes for the local backend. Way back: `lado update
0.52.x` on a test home with sessions restores the previous database from the migration's
copy and the sessions resume there — checked by hand on both machines and named in the
pull request.
Touches: `state.py`, `runtime.py` (`spawn_worker`), `runs.py`, `tests/test_state.py`,
`docs/design/modules.md`.
Notes: the epic's one schema bump unless a later step needs another; then they ship in the
one release and are bundled into one migration step where ready together (old dev plan §4.2).

### S9 — A test-only container backend and a contract test (M2b-10)
Status: planned
Check: a backend under `tests/` (not shipped, Q7a) runs a fake agent in a Docker container
where `LADO_HOME` and the tmux socket do not exist, through `ExecutionBackend`; the agent
reaches the server and its hooks and MCP calls are answered; a contract test runs the same
cases (start, alive, type, kill, terminal bytes, the git workspace's operations) against
the local backend and this one, green on both; marker `container`; runs on Linux CI and on
Docker Desktop for Mac (the human's manual run, Q7b). Decides the open question "how an
agent in a container reaches the server" (below), by the experiment.
Experiment before (Linux and Docker Desktop for Mac): a mounted socket's owner and mode as
the container sees them, and TCP with the token — reachability, the latency per call
(record row 10's 0.3 ms and 0.8 ms rechecked), who else on the machine can connect.
Touches: `tests/` (the backend, the contract test, fixtures), `docs/testing.md`,
`docs/design/agent-api.md` (row 10 decided), and in the product only what the chosen
transport needs (e.g. the server listening on TCP with the token when asked by a test).
Notes: the walking skeleton: the thinnest end-to-end path through the new seams, in CI,
as early as the seams allow (S3–S8 first). In LADO's image `LADO_CONTAINER=1` is
image-wide (carried item, Q6c): look at it here and in S15, fix only if it reproduces.

### S10 — The CI cell "boundary", required from the start (M2b-11)
Status: planned
Check: a CI job, a member of `ci-ok` (Q7c), runs agents on the container backend with
canaries — a unique value in a file in `LADO_HOME`, in another session's secret, in another
project's secret and in the tmux socket's path; the fake agent's steps look for each (its
environment, files, `ps` and `/proc/*/cmdline`), and the job fails when one is found that
is not on the list of known findings kept in the test; the list holds what S11–S15 remove,
each entry naming what removes it; a new finding fails the job (shown red once on purpose);
the same run documented for the human's Mac (one command, Docker Desktop).
Touches: `.github/workflows/ci.yml`, `tests/integration/fake_agent.py` (probing steps),
`tests/` (the cell's tests), `docs/testing.md`.
Notes: the CI time of the new job measured (it runs beside the others; the longest
`integration` shard must not grow).

### S11 — The agent's own files, part 1: logs, the journal, the queue, the baseline (M2b-5)
Status: planned
Check: an agent's processes write and read nothing under a path found from `LADO_HOME`:
`hooks.log` and the error journal reach the server through the Agent API (where `hooks.log`
lives for a client without `LADO_HOME` decided in the design; `lado log` and the error
journal show what they show today), the on-disk queue and the read-only baseline live in
the agent's own folder whose path the launch gives, the `lado.db` existence check in
`hooks.main` is the server's answer; the cell's list loses these entries.
Touches: `hooks.py`, `agent_client.py`, `agent_queue.py`, `mcp_stdio.py`, `telemetry.py`,
`agent_api.py`, `providers/base.py` (paths the launch gives), tests named in the old M2b-5,
`docs/design/agents.md`.
Notes: the agent's own folder is outside `LADO_HOME`; where exactly (a per-agent folder
LADO creates, its owner and mode) is the design's, with the experiment on both OSes if it
rests on an assumption (e.g. the macOS temporary folder's lifetime).

### S12 — The agent's own files, part 2: the CLIs' config and state folders (M2b-5, extended)
Status: planned
Check: the agent CLIs' config and state folders (today under `LADO_HOME/agents/…` and
`LADO_HOME/agent-state/…`) live in the agent's own folder; a running session survives
`lado update` across the move (logins kept, a resumed conversation still resumes); way back:
`lado update 0.52.x` finds its folders (or the step keeps them where an older release looks)
— checked by hand on both machines and named in the pull request; the cell's list loses
these entries.
Experiment before (Linux and Mac, four CLIs): what each CLI keeps in its config and state
folders (logins, conversation history, trust), and what breaks when they move.
Touches: `providers/base.py` (`config_path`, `state_path`), each provider, `runtime.py`,
`uninstall.py` (what it removes), `docs/design/agents.md`.
Notes: split from S11 because it changes an on-disk layout users' sessions depend on.

### S13 — The git credential helper through the Agent API (M2b-6)
Status: planned
Check: the helper in an agent's git config has no `--home` and reads no file: it asks the
server with the agent's token; the server answers only for the git servers the session may
use (Q-7, decided in the design, below), and an agent of session A asking for a server not
allowed to A gets nothing (a negative test); glab's `valueFromCommand` the same; the
certificate path given by the launch, not under `LADO_HOME`; an old agent's helper argv with
`--home` keeps working until its session restarts; a real push to a saved server through
the helper on both machines; the cell's list loses these entries.
Experiment before: none planned beyond the manual push; the analyst names one if glab's or
the certificate's path rests on an assumption.
Touches: `git_credential.py`, `git_servers.py`, `agent_api.py`, `providers/base.py`,
`docs/git-servers.md` if it describes the helper.

### S14 — `lado login-wait` through the Agent API (M2b-7)
Status: planned
Check: the agent's login-wait window reads no secret folder and writes no `lado.db`: it
asks the server "may I start" and blocks; a real first login on both machines (a CLI not
logged in, the window opened, the agent starts after the login); the cell's list loses
these entries.
Touches: `login_wait.py`, `logins.py`, `agent_api.py`, `tests/test_login_wait.py`,
integration `test_provider_logins.py`.
Notes: may run alongside S13 (disjoint files) on the human's word.

### S15 — The agent's environment without LADO's variables (M2b-8)
Status: planned
Check: an agent gets no `LADO_HOME`, `LADO_TMUX_SOCKET`, `LADO_ENV_DIR`, `LADO_REPOS`, only the
token, the API address, its own folder's path and its session and agent names; the whole
integration suite runs with those variables unset on the agent's side, and the agent side
never falls back to `~/.lado` (a test with a canary home); who brings the server back once
agents cannot (decided in the design, below), and an agent's failed call names why; the
`LADO_CONTAINER=1` look (S9) closed; the cell's list of known findings is empty — the
epic's gate.
Touches: `providers/base.py` (`agent_env`), `agent_env.py`, `agent_client.py`,
`server_start.py`, `docs/design/agents.md`, `docs/design/agent-api.md`, `CHANGELOG.md` if a
user can notice (an agent's shell no longer finds `$LADO_HOME`).

### S16 — No secrets in LADO's command lines or tmux's `-e` (M2b-12)
Status: planned
Check: a unit test that a canary secret appears in no argv LADO builds and in no tmux `-e`
(the recorder of `fake_tmux`); an integration test that `ps` of a running session shows no
canary; the audit's list (every `subprocess` and tmux call carrying a value from a secret
layer, message text in argv included) in the pull request with the fate of each.
Touches: `tmux.py` (`popup_command`), `runs.py` (`_popup`), `logins.py`, `git_servers.py`,
`mcp_exec.py`, the execution module.
Notes: parallel candidate with S11–S14 after S3 (it touches the popup code S3 moves), on
the human's word; mostly met already (the 2026-12-23 review): what is left is message text
in argv.

## Open questions

| Id | Question | Decided at | Recommendation |
|---|---|---|---|
| OQ1 | How an agent in a container reaches the server (record row 10; T13, T14) | S9's design, after its experiment | The socket on native Linux; TCP with the token on Docker Desktop, needed anyway since the Mac runs the cell (Q7b, Q8a) |
| OQ2 | Who brings the host's server back when agents cannot | S15's design | `lado start`, the UI and the sessions' passes only; an agent queues on disk as today and its failed call names why (Q8b) |
| OQ3 | Q-7: which saved git servers a session's agents may use | S13's design | The hosts of the session repository's remotes; the per-project list with the stage "its own OS user or container per session" (Q8c) |
| OQ4 | Where `hooks.log` lives for a client without `LADO_HOME` | S11's design | In the agent's own folder, read by `lado log` through the server |

## Later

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
  is the same stage or the runner's.
- **The human's own git in their checkout** running what an agent planted in the
  repository's common config — same OS user today, so no escalation; it matters once agents
  run as another user — the same stage; S2 records it.
