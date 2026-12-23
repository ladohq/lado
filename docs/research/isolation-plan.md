# Session isolation and the cloud: the plan

Living plan, rewritten 2026-12-02 around two goals; M2b rebuilt on 2026-12-23 after the
review of the track at 0.52.0rc1 (the human's yes, question #14178). **Status: M1 done
(0.50.0); M2a done (0.52.0, released as rc1 until the final); M2b next.** The order: M1,
M2a done → M2b (seams and hygiene) → session access → its own OS user or container per
session → the runner apart from the panel → several clusters per panel → the network
allowlist and keys outside the sandbox → gVisor and isolation by default → a hosted
service. The threat model: [isolation-threats.md](isolation-threats.md); the experiments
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

### M2a: the Agent API in `lado server`, done

The agents' hooks and `lado mcp` no longer do LADO's work themselves: they send requests to
`lado server` over its own socket (`/tmp/lado-<uid>/api-<h>.sock`, Q-12) with the agent's
token. Hook events are processed once, with an on-disk queue while the server is
unreachable; the sessions' passes are a thread per session in the server; every MCP tool
runs there, the heavy ones by an operation id; a launch's environment is the session's
recorded one, never the server's. One session never slows or blocks another through the
server, checked by a test (a hung session, the other's hooks, passes and tools in their
normal time). `server` mode is the default since 0.52.0, with `LADO_AGENT_API=inprocess`
as the way back until the old path goes. The gate is met: the integration suite green
through the server, a server failure mid-turn tested, the CI budget kept (Q-3, after S19),
the hung-session test passing; the flip ships with the 0.52.0 final. Released in 0.51.0
and 0.52.0 (LAD-349, 28 pull requests for 14 planned tasks, [report](../epics/lad-349/report.md),
the steps in [plan.md](../epics/lad-349/plan.md)). Two tasks moved on: M2a-13 (removing
the old path) is M2b's first step; M2a-14 (agent key rotation) went to the stage "its own
OS user or container per session".

### M2b: seams and hygiene

**What M2b gives, said plainly.** Agents still run as LADO's OS user. With one OS user, M2b
takes away an agent's knowledge of where LADO's things are, not its access to them:
`~/.lado`, `tmux -L lado` and other repositories stay reachable by their paths. The real
boundary is the stage "its own OS user or container per session". M2b builds what that
stage and the runner need (the old path gone, the seams of execution and git, the agent's
own folder, the agent side reaching LADO only through the Agent API) and closes what is
cheap and real now (git run by the server against code an agent wrote). So the boundary's
canaries run on the container backend, the one place where a same-uid shortcut does not
exist. Starts after the 0.52.0 final and Q-1.

The task texts of the old M2b (M2b-1 to M2b-12) live only in the development plan at commit
d59ab4a1,
[section 3.3](https://github.com/ladohq/lado/blob/d59ab4a10f84b3bbfedfbfc9ec6b5799168a82aa/docs/research/session-isolation-dev-plan.md#33-m2b-the-boundary)
and section 4 (compatibility and migration); M2a-13 and M2a-14 in its section 3.2. They
are brought into the M2b epic's records at its start and refined there against the order
below; the old ids stay in brackets for traceability.

| # | Task |
|---|---|
| 1 | Remove the in-process path: its transport and `InThreadBackend`, the front's answer cache, `lado loop` and the CI dimension `inprocess` (M2a-13), once Q-1 is decided. M2b then builds on `server` mode alone |
| 2 | Harden the server's git against code in agent-written worktrees: no `core.fsmonitor`, `core.hooksPath`, other hooks or config-driven commands run by the server's git there (part of M2b-2, first) |
| 3 | `ExecutionBackend`: every start, kill, liveness check, typed delivery and terminal through one interface, the local one tmux (M2b-1); `GitWorkspace`: all the core's git on a session's repository through one interface, holding the git rule (M2b-2); the launch bundle as a pure `render` and a `materialize` per provider (M2b-3); paths kept as handles of a place, `sessions.backend`, a schema bump (M2b-4) |
| 4 | The agent's own folder outside `LADO_HOME`: `hooks.log`, the journal, the on-disk queue, the read-only baseline and the agent CLIs' config and state folders (M2b-5, extended) |
| 5 | The git credential helper (M2b-6) and `lado login-wait` (M2b-7) through the Agent API; the agent's environment without `LADO_HOME`, `LADO_TMUX_SOCKET`, `LADO_ENV_DIR`, `LADO_REPOS` (M2b-8), the agent side never falling back to `~/.lado` |
| 6 | A test-only container backend and a contract test against both backends (M2b-10); the CI cell "boundary" with canaries on the container backend: `LADO_HOME`, another session's and another project's secrets, the tmux socket's path; the job fails if an agent finds any (M2b-11); no secrets in LADO's command lines or tmux's `-e` (M2b-12, mostly met: the audit left is message text in argv) |

Also decided in M2b: the socket inside an agent's container, or TCP (the record's row
10; threats T13, T14), and who brings the host's server back when every agent runs in a
container. **Gate:** the CI cell "boundary" green on the container backend, the contract
test green against both backends, the integration suite green.

**Carried from M2a** (its plan's "Later", for M2b's epic to take or drop at its start):

- The UI's git reads (the finish preview, an agent's details) run on the server's own
  environment for speed: a question for `GitWorkspace` (task 3).
- In LADO's container `LADO_CONTAINER=1` is image-wide, so a server a trial session with
  another `LADO_HOME` starts takes itself for the container's server; worth a look with the
  container backend (task 6).
- Calls of the UI's server into a session that do not yet bind its recorded tmux socket
  (BACKLOG, "Some of the UI's calls into a session type on the server's tmux socket"): they go through
  `ExecutionBackend` (task 3).

### Session access

Directly after M2b. A login or a link to the UI with rights to one session only: watch
it, answer its gates, write to its agents; nothing else of LADO is visible or reachable. The UI says honestly
what protects the rest: the session's agents still run as the same OS user as LADO, so
access should go only to people the human trusts. Its tasks, and the threat model's row
for a guest of one session, are planned when the stage is reached.

### Far stages

1. **A separate OS user or a container per session**, so that access can go to people
   the human trusts less (E10's conditions; E1, E2, E4, E7, E12, E13). The real boundary;
   only it makes these worth doing: secrets per session and a narrow `gh`/`glab` token per
   project with its check in `lado doctor` (M2b-9, Q-7); agent key rotation, a new key on
   demand and an old one kept while a running launch uses it (M2a-14). And the gaps the
   review of 2026-12-23 found, which only this stage closes: the token signing key and the
   UI's token are readable by agents; the `lado` CLI runs any command for whoever calls it,
   unauthenticated; one tmux server for every session (or a tmux socket per session);
   another agent's environment in `/proc/<pid>/environ` on Linux; the read-only fingerprint
   computed on the agent's side, against a baseline in its own folder.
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
| Q-2 | `lado server stop` refuses while sessions started in `server` mode run, naming them and `lado stop --all`; `--force` stops anyway (decided 2026-12-15, record row 7) |
| Q-3 | The CI budget: up to +50 % on the longest `integration` shard while both modes exist (decided 2026-12-03); met again by S19's six `server` shards per Python; the old mode's run goes with the old path |
| Heavy tools | One pull request per heavy tool (M2a-8 to M2a-11), releases chosen as Q-11 says |
| Git rule | The trusted side never opens a repository directory a sandbox has written to: the fingerprint, the merge check, the work state and the merge run where the repository lives (`GitWorkspace`), their results are untrusted data, and "merged" is checked on fetched objects |

## Open questions

Each has a recommendation; the human decides.

| Id | Question | Where | Recommendation |
|---|---|---|---|
| Q-1 | After the flip, how long the in-process path stays as a way back | M2b, task 1 | One minor release: remove it in 0.53.0, documented as temporary in docs/cli.md until then |
| Q-7 | Which saved git servers a session's agents may use once secrets are per session | M2b-6 (task 5), M2b-9 (its own OS user or container) | The hosts of the session repository's remotes plus an explicit per-project list; a refusal names the setting |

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
