# Session isolation: the threat model

The threat model of [the isolation plan](isolation-plan.md), approved by the human at M1's
gate on 2026-12-01 and moved here unchanged from the plan as it was then. Later stages
update their columns.

**Names from the full research.** The columns and cells name the milestones, sections and
questions of the research before the cleanup of 2026-12-02, kept at commit
[`d59ab4a1`](https://github.com/ladohq/lado/tree/d59ab4a10f84b3bbfedfbfc9ec6b5799168a82aa/docs/research):
sections 6.1-6.4 and the questions Q1-Q5 are those of `session-isolation-plan.md`; the tasks
(M2b-12, M3-5, ...) and the questions Q-1 to Q-12 those of `session-isolation-dev-plan.md`.
The old milestones map onto [the plan's stages](isolation-plan.md#stages) so: **M2b** is
M2a and M2b; **M3** is the separate OS user or container per session (and restarts,
snapshots, the watching proxy; since M2b's rebuild of 2026-12-23 also secrets per session,
the narrow `gh`/`glab` token and agent key rotation);
**M4** the runner apart from the panel, with a container per session on a Linux host;
**M4b** the network allowlist and the keys outside the sandbox; **M5a** LADO on an own
server and the clusters; **M5b** gVisor locally and isolation by default; **M6** the
hosted service. The experiments E1-E15 are in [isolation-experiments.md](isolation-experiments.md).

Version of 2026-12-01, with the M0 results (E3, E9, E10, E14, E15), the Agent API's
throwaway prototype (draft pull request [#388](https://github.com/ladohq/lado/pull/388),
never merged) and its protocol spec ([`openspec/specs/agent-api`](../../openspec/specs/agent-api/spec.md),
with the process record [docs/design/agent-api.md](../design/agent-api.md)). The human
approves it at M1's gate; later milestones update their columns. Updated 2026-12-23: Today
is 0.52.0, and M2b's column follows its rebuild.

**Attackers:** an agent under prompt injection; a malicious dependency or repository; a
neighbouring session; a local process outside LADO (another account of the machine, or a
program of the human's own account), new with the Agent API's entry; another user (only in
M6).

**Columns.** Each column is the state after that milestone, counting all before it.
**Today** is 0.52.0: M1 (a token per agent, `LADO_HOME` closed to other accounts) and M2a
(the agents' hooks, the sessions' passes and every MCP tool in `lado server`, reached over
its Agent API socket with the agent's token; the on-disk queue of hook events; the refused
mark). **M2b**: seams and hygiene (the old path gone, the server's git hardened, execution
and git behind interfaces, the agent's own folder, LADO's variables out of the agent's
environment); with one OS user it hides LADO's paths but closes no access (below, "What
M2b's rebuild changed"). **M3**: restarts lose nothing, the proxy
observes, a separate uid for the agents in the Docker image (opt-in, a Linux host's Docker
first, E10). **M4**: the runner, runc mode on a Linux host only (E9); on Docker Desktop the
runner's sessions run without a sandbox until M5b. **M4b**: the allowlist, keys and the
relay. **M5a**: the cloud, on an own server runsc as the host's Docker runtime (E14).
**M5b**: runsc locally. "—": the part the threat needs does not exist yet. A cell that
names an open item names where it is decided; the plan's questions (Q1-Q5, Q-1 to Q-11)
are referred to, never decided here.

| Threat | Today | M2b | M3 | M4 | M4b | M5a | M5b | Never closed |
|---|---|---|---|---|---|---|---|---|
| T1. Reading other sessions' and the panel's files and secrets | open (agents run as LADO's user) | partly (same uid) | image: LADO's files and secrets closed (uid step, E10); between agents: M3-5 ¹; native: as M2b (Q-5) | Linux host: closed with secrets per session (M3, M2b-9); Docker Desktop: as M3 | as M4 | closed | closed | machine-identifying facts under runc: the host's `boot_id`, overlay2 paths (E9, accepted) |
| T2. Driving other agents (tmux, `lado.db`, another agent's token) | open (same uid) | closed for the API (the token), not for the same uid | image: LADO's tmux socket and `lado.db` closed (E10); between agents: M3-5 ¹; native: as M2b | Linux host: closed; Docker Desktop: as M3 | as M4 | closed | closed (R-uid: signals and ptrace between sandboxes closed, E15) | within one session: closed if M3-5 gives each agent its own uid, else never (the boundary is the session, T8) |
| T3. Sending data out over the network | open | open | observed where a project opts in, never an open proxy (E3); owner rules only with `NET_ADMIN` (Q-4) | open; Linux host: DNS and raw sockets closed (`--dns 192.0.2.1 --cap-drop NET_RAW`, E9), the host's services by `INPUT`/`ip6tables` REJECT (E14) | closed outside the allowlist (the strict proxy of E3) | closed outside the allowlist | the same | through the allowed hosts |
| T4. The agent's code run by a trusted party | open | closed for the core (6.3): the server's git hardened against worktrees agents wrote (`trusted_git`); the human's own git in their checkout open (same OS user) | the same; snapshots go into a bare repository, never checked out (6.3) | the same | the same | the same | the same | bind mode: the human's IDE and git |
| T5. An escape through the kernel | — | — | — | open (runc, Linux host) | open | closed with runsc; AppArmor does not apply to runsc's processes under the host's runtime, gVisor itself protects (E14) | mostly closed; under R-uid the network goes through the host kernel's TCP stack (E15; the profile: Q5) | bugs in gVisor and the runner |
| T6. Neighbours exhausting resources | open | open | open | Linux host: closed (Docker's limits work under runc, E9); Docker Desktop: open | closed, with per-sandbox connection limits on the shared proxy (E3) | closed (E14) | closed if E8 passes | — |
| T7. Theft of the own session's subscription token | open | open | open | open | open | open | open | always, for subscriptions |
| T8. An agent acting in its supervisor's name | open | open | open | open | open | open | open | the boundary is the session; dangerous tools need the human's answer |
| T9. A compromised runner (the sessions' keys in the proxy, PTYs, the channel to the panel) | — | — | — | all its sessions | all its sessions; the panel checks epochs and event ids and does not trust git state from the runner (6.3) | the same; a runner per owner. On an own server the launching component holds the Docker socket, root on the host: a narrow API (E14) | the same | all the runner holds in memory |
| T10. The agent's configuration in the repository (`.claude/settings.json` with hooks, `.mcp.json`) overrides LADO's hooks | open | open | open | limited by the sandbox (Linux host); Docker Desktop: open | the same | the same | the same | the decision is an open item of M4b |
| T11. A `gh`/`glab` token with broad rights | open | open | a narrow token per project plus `lado doctor` (M2b-9, moved here at M2b's rebuild) | the same | closed: PR/MR through the Agent API (kits: Q-8) | closed | closed | — |
| T12. The setuid helper "become the agent" (M3-5b), a new setuid-root path in the image | — | — | open, bounded ² | in the runner the runtime sets the uid, no helper; the image's uid step without a runner keeps it | as M4 | as M4 | as M4 | the image's uid step without a runner, while it exists ² |
| T13. The Agent API's TCP port, open to every local process ³ | — | taken for the tests' container backend only (record decision 10): its listener is on loopback (Docker Desktop) or the default bridge's gateway (Linux), so every local user and, on Linux, every container of the machine can connect; the launch's token is the only guard; versions answered without a token; the shipped backend decides again | as M2b | runner sessions: closed (the gateway answers each sandbox only on its own veth address, E3); local sessions: as M2b | as M4 | closed | closed | a stolen launch token, until the launch ends (as T7); versions are not secret (accepted) |
| T14. Root at the entry of an agent's container, to hand it the socket ³ | — | not needed by the tests' container backend (record decision 10): nothing in the agent's container runs as root, its agent reaches the server over TCP; the entry as root and the socket's group would widen the container | as M2b | runner sessions: closed (the gateway, no socket handed over); local sessions: as M2b | as M4 | closed | closed | — |
| T15. Facts planted in a launch's on-disk queue ⁴ | host: open to the same uid, which can read the launch's token | host: as today; container: partly (only the launch's own folder is mounted) | image: where the queue lives for the agent's uid while `LADO_HOME` is `700` is decided in M3-5 ⁴; native: as M2b | Linux host: closed (a sandbox has its own launch's folder only); Docker Desktop: as M3 | as M4 | closed | closed | a launch planting facts into its own queue (it harms only itself) |
| T16. Making an agent's messages fail through the "refused" mark ⁵ | partly: the mark comes only from facts the server sees itself; a holder of the launch's token or of LADO's user still can | as today | image: LADO's key closed (`LADO_HOME` `700`); the token: as T2 | Linux host: closed between sessions; Docker Desktop: as M3 | as M4 | closed between sessions | closed between sessions | within one session: closed if M3-5 gives each agent its own uid, else never (the boundary is the session, T8); an agent marking its own launch |
| T17. LADO's command lines visible in `ps` (E10) | open | closed for secrets: none in a command line or tmux's `-e` (M2b-12); the lines stay visible | the same (a second uid sees them too, E10) | Linux host: closed (a session's own PID namespace); Docker Desktop: as M3 | as M4 | closed | closed | — |

The UI shows each session's protection level. Bind mode is labelled "the host is not
protected from the agent's code".

**Notes to the rows.**

1. **Between agents in M3.** The uid step separates the agents from LADO. Whether agents of
   different sessions get different uids is decided in M3-5: with one shared uid they still
   read each other's worktrees, environment (and so tokens) and tmux. E10 also found
   `/run/secrets` open to the agent's uid when Docker's secrets are mounted with that
   owner: M3-5's condition. Within one session the same choice decides T2 and T16: an
   agent that reads a neighbour's environment holds its token; a uid per agent closes
   that, one uid per session leaves it to the session's boundary (T8).
2. **T12, the setuid helper.** It exists only with the image's uid step on. It is
   `root:lado 4750`, so only LADO's user runs it, not the agents; it can only become the
   agent's user (`initgroups`, `setgid`, `setuid`, then a check that root cannot be
   regained) and passes the environment on (E10). It does not work under
   `no-new-privileges` or gVisor, where the runtime sets the uid instead. A sudo rule
   limited to that user is the same class of risk. What is left: a bug in it gives root
   to whatever runs as LADO's user.
3. **T13 and T14, the socket in an agent's container** (prototype, record decision 10).
   Docker Desktop shows a mounted socket as `root:root 0660`, whatever it is on the host,
   so the agent cannot open it. The ways out are the record's options: the entry, as root,
   changes the socket's owner (against rootless Docker, `--user` and `no-new-privileges`:
   T14); whoever hands the socket out makes it the agent's (native Linux); TCP with the
   token, reachable by every local process (T13); the socket's group, gid 0 (T14). Over
   TCP, a request with no token is refused 401, but one of an unknown version is
   answered 409 with the supported versions named whatever the token: an oracle of the
   versions, accepted (the protocol's review). Measured since (2026-12-29): Docker Desktop
   no longer shows the socket as root's but refuses it for every user, root included
   (`EOPNOTSUPP`), so only TCP works there; native Linux keeps the host's owner and mode.
   The tests' container backend takes TCP with the token on both: a listener on the
   host's loopback reached as `host.docker.internal` (Docker Desktop), or on the default
   bridge's gateway (Linux), never on an outside interface; another machine reaches the
   bridge's address only through a route added to the host on purpose. Who can connect:
   any local user, and on Linux any container of the machine, each refused 401 without
   the token (a container given nothing and one on a network of its own both reached it
   in the experiment). No option or variable of LADO opens the listener.
4. **T15, the queue.** Since M2a a launch's queue is on disk (docs/design/agent-api.md,
   "The on-disk queue"). Each entry carries the launch's token; the server refuses one
   whose token does not verify, that names another session, agent or launch than its
   folder's, or that is over a cap, and applies only facts (messages received, a turn's
   end, an error), never an answer. So who can write a launch's folder and holds its token
   (the same uid reads it from the agent's environment) can set that launch's status and
   confirm its messages received (they are then never typed), and nothing of another
   launch. In a container the execution backend is to mount only that launch's folder (the
   protocol's design, D8; M2b's container backend). The folder is under `LADO_HOME` (`agent-state/`) until M2b moves
   the agent's files to its own folder; with the uid step `LADO_HOME` is `700`, so M3-5
   places it where the agent's uid writes its own folder and no other's.
5. **T16, the "refused" mark** (the protocol spec, "An agent whose hooks are refused gets
   no message typed again"). A launch marked refused gets its messages failed at once.
   The protocol's review closed two holes: a refused version marks a launch only with
   that launch's valid token, and a forged key id never marks, as the mark for a lost key
   comes from the server seeing its own key gone. What is left: the launch's token in
   anyone's hands (the agent itself, or a process of the same uid that read its
   environment) marks it with a wrong version; whoever can remove LADO's key
   (`LADO_HOME/agent-api/keys`, LADO's uid) fails every launch; with the key gone, the
   launch a request names is read from a token nobody can verify, which changes only
   which launches get the notice, as all fail anyway.

**Closed on the way.**

| Threat | Found by | Closed by | Since | Left |
|---|---|---|---|---|
| T18. Another account of the machine reads `lado.db` (`~/.lado` was `755`, `lado.db` `644`: a second uid copied it and read its 23 tables) | E10 | `LADO_HOME` `700`, new files `600`, `lado start` closes an open folder, `lado doctor` checks it (M1-10) | 0.50.0 | a `LADO_HOME` LADO does not own: `lado doctor` warns, LADO leaves it |
| T19. A temporary `LADO_HOME` (a trial run, a script, a test) silently takes the human's GitHub login into its folder | the prototype (#388) | LADO no longer takes a GitHub login over into a new folder ([#391](https://github.com/ladohq/lado/pull/391)) | 0.50.0 | a github.com server taken over before stays |

**What M0 changed in the table.**

- **E9** (runc): runc mode exists only on a Linux host's Docker, so M4's closures of T1,
  T2, T5, T6, T10 and T17 hold there; on Docker Desktop they wait for M5b. Under runc the
  flags `--dns 192.0.2.1 --cap-drop NET_RAW --tmpfs /sys/devices/virtual/dmi:ro` close DNS
  exfiltration, raw sockets and DMI (T3); the host's `boot_id` and overlay2 paths stay
  visible, accepted as identification only (T1). Codex's own sandbox does not work under
  runc: the container takes its place.
- **E14** (runsc as the host's runtime): on an own server isolation holds only with
  `INPUT`/`ip6tables` REJECT from the session bridges (T3, M4 and on); AppArmor does not
  apply to runsc's processes (T5, M5a); the launching component holds the Docker socket,
  root on the host, so its API is narrow (T9).
- **E15** (R-uid): a uid per sandbox closes signals, ptrace and `/proc` between sandboxes
  (T2, M5b); the network then goes through the host kernel's TCP stack (T5, M5b). The
  profile is Q5's, decided at M5b.
- **E10** (a separate uid in the image): the agents read `lado.db` across uids, closed by
  M1-10 (T18); the uid step closes LADO's files, tmux and key from the agents only after
  M2 (T1, T2, T16 in M3); its setuid helper is a new root path (T12); the agents see LADO's
  command lines in `ps` (T17).
- **E3** (the proxy and the gateway): the strict proxy (T3, M4b), per-sandbox connection
  limits (T6, M4b), the gateway on the veth only (T13, T14, M4).

**What M2b's rebuild changed** (2026-12-23, [the plan](isolation-plan.md#m2b-seams-and-hygiene)).
M2b is now "seams and hygiene": with one OS user it takes LADO's paths out of what an agent
is handed, but the same uid still reaches them, so its column claims no closure the uid can
undo. Which stage closes each threat now:

- **T1, T2, T15, T16 between sessions:** M3, its own OS user or container per session. M2b
  only moves the agent's files out of `LADO_HOME` and LADO's variables out of its
  environment (M2b-5, M2b-8).
- **T4:** M2b, first (the server's git hardened against worktrees agents wrote, then
  `GitWorkspace` and the git rule).
- **T11:** M3 (the narrow token, M2b-9, moved there); closed in M4b.
- **T13, T14:** decided for the tests' container backend (the record's decision 10: TCP with the token, no root); the shipped container backend decides again.
- **T17:** M2b (M2b-12, mostly met; the audit left: message text in command lines).
- **Found by the review, closed only by M3:** the token signing key readable by agents
  (any agent's token forged, T2); the UI's token readable by agents (the UI and every
  session's terminal); the `lado` CLI runs any command for whoever calls it,
  unauthenticated (T2); one tmux server for every session (T2); another agent's
  environment in `/proc/<pid>/environ` on Linux (T1, T2); the read-only fingerprint
  computed on the agent's side.

**Open items the table refers to.** The record's decision 10, the socket in an agent's
container (T13, T14), decided in M2b. M3-5: one uid or one per session for the agents, and
the queue's folder (T1, T2, T15). Q-4: the proxy's owner rules (T3). Q5: the nested
runner's profile (T5). M4b's open item on the agent's configuration (T10).
