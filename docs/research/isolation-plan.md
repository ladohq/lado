# Session isolation and the cloud: the plan

Living plan, rewritten 2026-12-02 around two goals. **Status: M1 done (0.50.0); M2a
next.** The threat model: [isolation-threats.md](isolation-threats.md); the experiments
and their conclusions: [isolation-experiments.md](isolation-experiments.md); the stages
drawn: [isolation-diagram.html](isolation-diagram.html).

The full research before this cleanup is at commit
[`d59ab4a1`](https://github.com/ladohq/lado/tree/d59ab4a10f84b3bbfedfbfc9ec6b5799168a82aa/docs/research):
`docs/research/session-isolation-plan.md` (plan v3), `session-isolation-dev-plan.md` (the
tasks of every milestone), `session-isolation.md` and `session-isolation/` (the gVisor
spikes S1-S4, the analyses A1-A3, the plan's reviews, the M0 briefs and reports, a plain
Russian retelling, two diagrams), `cloud-workers.md`, `cloud-workers-plan.md` and
`cloud-workers/` (the research of LAD-100, R1-R4).

## Goals

**Near: give a person access to one session.** Someone the human chooses watches one
session, answers its gates and writes to its agents, without access to the rest of LADO.
Today that is impossible honestly: an agent runs as LADO's user, so it can read
`~/.lado` (the database, the git servers' tokens, every project's secrets), read other
repositories and drive other sessions through tmux. Whoever talks to one agent gets the
whole machine through it. So session isolation comes first, and access to a session is
built on top of it.

**Far: the cloud.** The control panel runs on one machine, the agents in clusters
elsewhere, and one panel drives several clusters. This is a goal, not a plan: its stages
are one or two lines each below and are planned when reached.

## Rules

- **Small steps.** Every task is one pull request that leaves LADO working and
  releasable: `make check` green, nothing half-wired; releases bundle tasks as today.
- **Review before each stage.** Before a stage starts, its goal, this plan and its tasks
  are reviewed, and anything no longer needed is struck out. Details are written only for
  the nearest stages; far stages stay one or two lines. An experiment's result stays here
  only while a remaining stage needs it.
- **The default does not change until the human decides.** Isolation stays off ("as
  today") until the human decides it at the gVisor stage. The one announced exception is
  D2: `lado server` always runs, from M2a.
- **An explicit switch, no silent fallback.** New behaviour sits behind a named setting;
  when the chosen path cannot work LADO fails or warns loudly, never takes the old path
  quietly. After a default flips, the old path stays at least one minor release (Q-1).
- **Old and new tested side by side** until the old one goes: the integration suite runs
  in both modes in CI, a contract test runs the same cases against each implementation of
  an interface, and every boundary gets a negative test (the refused call is made and seen
  refused).
- **What users see is said exactly** in each task: usually nothing; else a CHANGELOG line,
  a UI label, a `lado doctor` check or a CLI option.

## Stages

The order after M2b is reviewed before M2b ends.

### M1: the Agent API groundwork, done

A token per agent, the hook and `lado mcp` in two halves, the protocol spec
([`openspec/specs/agent-api`](../../openspec/specs/agent-api/spec.md)), the process
model's record ([docs/design/agent-api.md](../design/agent-api.md)), `LADO_HOME` closed to
other accounts; released in 0.50.0 (LAD-321, [report](../epics/lad-321/report.md)).

### M2a: the Agent API in `lado server` (next, epic LAD-349)

The agents' hooks and `lado mcp` stop doing LADO's work themselves: they send requests to
`lado server`, which always runs (D2). It builds against the spec and the record, which
win where this plan disagrees. The switch for the epic: `LADO_AGENT_API=inprocess|server`,
`inprocess` until M2a-12; with `server`, a client that cannot reach the server never falls
back. The full task texts, with code references and tests, are the development plan's
[section 3.2](https://github.com/ladohq/lado/blob/d59ab4a10f84b3bbfedfbfc9ec6b5799168a82aa/docs/research/session-isolation-dev-plan.md#32-m2a-the-agent-api-in-lado-server)
(with its section 4, compatibility and migration); they move to the epic's own records
when it starts.

**Requirement: one session never slows or blocks another through the server.** The
server serves every session of its `LADO_HOME`, so each session's work runs on its own
threads (a thread per connection and per session's pass, the record's row 11) and every
wait has a deadline; nothing one session does holds a lock or a thread another session's
hook or tool call needs. Checked by a test: session A hangs in the middle of a call, and
session B's hooks and tools answer in their normal time.

| Task | What |
|---|---|
| M2a-1 | The Agent API's own Unix socket in `lado server` (`/tmp/lado-<uid>/api-<h>.sock`, Q-12), the token check and the version handshake; no UI route on it, no Agent API route on the UI's port |
| M2a-2 | The client's socket transport (HTTP over `AF_UNIX`, standard library) and a light entry for the hook and `lado mcp` that does not import `lado.cli`; client errors to the server's journal |
| M2a-3a | Hook events through the server, one request each, processed exactly once (ids, age, deadlines) |
| M2a-3b | The on-disk queue when the server is unreachable, read strictly; a message's receipt confirmed apart from the hook's answer |
| M2a-3c | No retyping right after a server start; a launch whose token is refused gets its messages failed with one feed notice, not typed again |
| M2a-4 | Automatic start by `lado start`, CLI commands, the hook client and `lado mcp`; `lado doctor` checks it; a crash goes to the error journal |
| M2a-5 | The integration fixture with a server per test home; CI runs the suite in both modes within the budget (Q-3) |
| M2a-6 | The sessions' passes in the server, a thread per session under the per-session lock |
| M2a-7a | `lado mcp` as the front alone: the server owns the tool set and the tool list, no cache on disk; fixes LAD-318 (the fast start with MCP protocol 2026-07-28) unless it is fixed before |
| M2a-7b | The simple tools on the server, one request per tool call |
| M2a-8 to M2a-11 | The heavy tools, in this order (one per release or per PR: open question below): `list_models` → `finish_worker` → `spawn_worker` (with `flow_start`, `flow_cancel`) → `start_session`; long operations by an operation id; a launch's environment is the session's, never the server's |
| M2a-11b | The checks before the default: the hook table's unchecked rows against each real CLI; the spec's numbers measured on a Mac and on Linux |
| M2a-12 | The flip: `server` by default, a background `lado server` on native installs, a CHANGELOG line; `lado server stop` with sessions running as Q-2 decides |
| M2a-13 | One minor release later (Q-1): the in-process path, its cache, `lado loop` and the CI dimension go |
| M2a-14 | Agent key rotation: a new key on demand, an old key kept while a running launch uses it |

**Gate:** the integration suite green through the server; a server failure mid-turn
checked by a test; the CI budget kept (Q-3); M2a-11b done; **the test that a hung session
does not slow another passes**.

### M2b: the boundary

An agent no longer gets what it does not need: LADO's folder, the tmux socket, other
sessions' secrets, the shared git credential helper; starting agents and running git sit
behind interfaces, so a runner can do them elsewhere. Starts when M2a-11 is merged (M2b-5
to M2b-8 after M2a-12). Full texts:
[section 3.3](https://github.com/ladohq/lado/blob/d59ab4a10f84b3bbfedfbfc9ec6b5799168a82aa/docs/research/session-isolation-dev-plan.md#33-m2b-the-boundary)
at the same commit.

| Task | What |
|---|---|
| M2b-1 | `ExecutionBackend`: every start, kill, liveness check, typed delivery and terminal through one interface; the local one is tmux |
| M2b-2 | `GitWorkspace`: all git the core runs on a session's repository through one interface, holding the git rule below |
| M2b-3 | The launch bundle: a provider's launch as a pure `render` and a `materialize` (3a Claude Code, 3b Codex, 3c OpenCode and Kilo) |
| M2b-4 | Paths kept as handles of a place (`sessions.backend`, `local` by default; a schema bump) |
| M2b-5 | Agent-side files out of `LADO_HOME`: `hooks.log` and the journal through the API, the read-only baseline in the agent's own folder |
| M2b-6 | The git credential helper through the Agent API, answering only for the servers the session may use (Q-7) |
| M2b-7 | `lado login-wait` through the Agent API |
| M2b-8 | The agent's environment without `LADO_HOME`, `LADO_TMUX_SOCKET`, `LADO_ENV_DIR`, `LADO_REPOS` |
| M2b-9 | Secrets per session; a narrow `gh`/`glab` token per project and its check in `lado doctor` |
| M2b-10 | A test-only second backend (a plain container) and a contract test against both |
| M2b-11 | The CI cell "boundary": canaries in `LADO_HOME`, another session's and another project's secrets and the tmux socket's path; the job fails if an agent finds any |
| M2b-12 | No secrets in LADO's command lines or in tmux's `-e` (E10: `ps` shows them across uids) |

Also decided in M2b: the socket inside an agent's container, or TCP (the record's row
10; threats T13, T14), and who brings the host's server back when every agent runs in a
container. **Gate:** the CI cell "boundary" green, the integration suite green.

### Session access

A login or a link to the UI with rights to one session only: watch it, answer its gates,
write to its agents; nothing else of LADO is visible or reachable. The UI says honestly
what protects the rest: the session's agents still run as the same OS user as LADO, so
access should go only to people the human trusts. Its tasks, and the threat model's row
for a guest of one session, are planned when the stage is reached.

### Far stages

1. **A separate OS user or a container per session**, so that access can go to people
   the human trusts less (E10's conditions; E1, E2, E4, E7, E12, E13).
2. **The runner apart from the panel**: sessions run in a runner the panel drives over a
   channel (E9, E11, E14).
3. **Several runners or clusters per panel**: one panel drives agent clusters on other
   machines and clouds.
4. **The network allowlist and keys outside the sandbox**: E3's strict proxy enforcing
   a list of hosts, API keys injected outside, a git relay, logins per sandbox.
5. **gVisor and isolation by default**: runsc locally and on servers (E6, E8, E14,
   E15), then, by the human's decision, isolation switched on by default.
6. **A hosted service**: bring your own key, after the lawyers.

## Decisions in force

| Id | Decision |
|---|---|
| D2 | `lado server` is a required, always-running process; for native installs an announced change of the default, in M2a (record row 1) |
| Q-12 | The Agent API socket is always `/tmp/lado-<uid>/api-<h>.sock` (`<h>`: 12 hex digits of the SHA-256 of the resolved `LADO_HOME`), whoever starts the server; the starter's `TMPDIR` is not used; if `lado-<uid>` exists and another user made it, the server refuses to start, naming the path (record row 3) |
| Off by default | Isolation stays off ("as today") until the human decides, at the gVisor stage |
| Q-10 | The Agent API's decision records live in the repository, in [docs/design/agent-api.md](../design/agent-api.md) |
| Q-11 | No release plan up front: every task is releasable, releases are chosen as the work goes, most likely one after each closed epic |
| Git rule | The trusted side never opens a repository directory a sandbox has written to: the fingerprint, the merge check, the work state and the merge run where the repository lives (`GitWorkspace`), their results are untrusted data, and "merged" is checked on fetched objects |

## Open questions for M2a and M2b

Each has a recommendation; the human decides.

| Id | Question | Where | Recommendation |
|---|---|---|---|
| Q-1 | After the flip, how long the in-process path stays as a way back | M2a-13 | One minor release, documented as temporary in docs/cli.md |
| Q-2 | What `lado server stop` does while sessions run (record row 7) | M2a-12 | Refuse, naming the sessions and `lado stop --all`; `--force` stops anyway |
| Q-3 | The CI time budget for running the integration suite in two modes | M2a-5 | Up to +50 % on the `integration` job while both modes exist, measured before the flip; the old mode's run dropped at M2a-13 |
| Q-7 | Which saved git servers a session's agents may use once secrets are per session | M2b-6, M2b-9 | The hosts of the session repository's remotes plus an explicit per-project list; a refusal names the setting |
| Heavy tools | One per release or one per PR | M2a-8 to M2a-11 | One PR per tool; the human's own LADO runs with `LADO_AGENT_API=server` from M2a-7b, so each moved tool is tried in real work before the flip; releases chosen as Q-11 says |

## Inputs for the far stages

Kept so they are not lost; each is reviewed with its stage, not decided again here.

- **The isolation ladder (Q2, amended after E9):** as today → the Agent API boundary → a
  separate uid → a runc container per session (only on a Linux host's Docker; on Docker
  Desktop straight to runsc) → runsc. Under runc Codex's own sandbox is off and the UI
  says so.
- **Native macOS (Q4):** no isolation beyond the Agent API boundary; full isolation on a
  Mac only through Docker Desktop. The separate uid step: the Docker image first, native
  only on real demand (Q-5). A native install gets the runner mode opt-in per project,
  offered only when Docker answers (Q-9).
- **Repositories (Q3):** bind (the user's folder, labelled "sessions are isolated from
  each other, your folder is not") first, then a volume plus git; the default after E1.
- **The first runner topology (D1):** panel and runner on one server over the Docker
  network. The panel apart from its runners is now the far goal, no longer "last, by a
  separate decision".
- **Who connects (Q1, preliminary):** the runner connects out to the panel; decided
  before the runner stage.
- **A runner's failures:** a session bound to a runner by a lease; two epochs (runner and
  session), the higher wins; the runner is the truth about live agents, the panel about
  the human's decisions; delivery at least once, processing exactly once; unpushed work
  snapshotted under `refs/lado/wip/<agent>` and fetched only into a bare repository.
- **The proxy (Q-4):** address checks in the proxy's code always; kernel owner rules only
  where it runs with `NET_ADMIN`; `lado doctor` says which.
- **The panel on a network:** TLS, a login instead of a token in the URL, limits on the
  terminal's WebSocket, a backup of `lado.db`; a reverse SSH tunnel would revisit 0.48.0's
  "no ssh in the container"; Cloudflare Tunnel and Tailscale may be unreachable from
  Russia.
- **Logins and terms (R4):** refreshing logins (Codex `auth.json`, Claude `/login`) need a
  copy per container; a subscription's OAuth token must live in the sandbox that runs the
  CLI (only API keys can stay outside); a hosted service is BYOK only, Claude
  subscriptions there only through Anthropic's own sign-in and with their written yes.
- **Kits and PRs (Q-8):** when "open a PR/MR" becomes a LADO tool, only runner sessions
  lose the `gh` token, and a kit's tool check refuses loudly there.
- **The protection level is shown per session in the UI**, and bind mode is labelled "the
  host is not protected from the agent's code".
