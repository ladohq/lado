# Session isolation: the development plan

Date: 2026-11-27, checked against `main` 059e600f; section 3.2 (M2a), its questions in
section 6 and section 4 rechecked after M1 on `main` c44694ae (2026-12-02). **Status (2026-12-02): M1 done** (0.50.0,
LAD-321, [its report](../epics/lad-321/report.md)), **M2a next**; M0 under way, see the plan.
This file turns the living plan, [session-isolation-plan.md](session-isolation-plan.md),
into epics and tasks. The plan
stays the source of truth for **what** is done and **in which order**: its decisions
(D1, D2, Q1-Q5), threats (T1-T11), experiments (E1-E15), failure semantics (6.1-6.4) and
milestones (M0-M6). This file says **how**: one epic per milestone, one task per pull
request, each task written so that a fresh coding agent can start it from its text alone.
Where this file had to go beyond the plan or found a gap, it says so in
[section 6](#6-questions-for-the-human); nothing here overrides the plan.

Who reads it: the human, to approve epics and answer the questions of section 6 (each
epic starts with a plain-words summary); the lead of each development session, to cut
tracker tasks; the developer of one task, who reads its epic's section and its own task.

Code references were verified on `main` 059e600f, those of M2a (section 3.2) and of
section 4 on c44694ae, after M1 moved most lines by 40 to 70. The line numbers of
[A1, the code seams](session-isolation/a1-code-seams.md) still hold for `runtime.py`,
`hooks.py`, `mcp_stdio.py`, `mcp_server.py`, `loop.py`, `state.py` and
`providers/base.py`; `git_credential.py` moved by a few lines (`read_token` 30, `main` 50)
and `git_servers.py` too (`helper_command` 837, `variables` 884, `gh_variables` 928,
`glab_command` 969). A developer rechecks the lines of their own task before starting:
the code moves.

1. [Principles of the transition](#1-principles-of-the-transition)
2. [Map](#2-map)
3. [Epics](#3-epics)
4. [Compatibility and migration](#4-compatibility-and-migration)
5. [How to run the work](#5-how-to-run-the-work)
6. [Questions for the human](#6-questions-for-the-human)

## 1. Principles of the transition

1. **Every task leaves LADO fully working.** Each task is one pull request that can be
   released on its own: the whole of `make check` is green, nothing is half-wired behind
   a missing piece, and a release cut right after it is a good release. Tasks are not
   released one per version: releases bundle tasks as today (an RC per minor,
   [docs/release.md](../release.md)).
2. **The default does not change for users until the human decides.** Isolation stays
   off ("as today", step 0 of the ladder Q2) until M5b's gate. **The one announced
   exception is D2**: in M2a `lado server` becomes an always-running process for native
   installs, in one minor release with a CHANGELOG line (plan 6.1).
3. **New behaviour sits behind an explicit setting; no silent fallbacks.** A switch is a
   named setting (an environment variable for developers and tests while a path is new; a
   per-project or per-session choice in the UI and the CLI once users may choose). When the
   chosen path cannot work, LADO fails or warns loudly, never quietly takes the old path
   (AGENTS.md, "No silent drops").
4. **Each epic has a rollback.** While a new path is being built, the old one is the
   default and the switch goes back to it. After a default flips, the old path stays for at
   least one minor release, so that `lado update <previous>` or the switch is a way back.
   A schema migration's way back is the one LADO already has: the copy
   `LADO_HOME/backups/lado.db.schema-<N>` that `lado update <older>` restores.
5. **Old and new paths are tested side by side** until the old one is removed: the
   integration suite runs in both modes in CI (as the provider matrix does), and a
   contract test runs the same cases against each implementation of an interface.
6. **What the user sees is said exactly** in each task: usually nothing; otherwise a
   CHANGELOG line (written by the rules of [docs/release.md](../release.md), "CHANGELOG.md"),
   a UI label, a `lado doctor` check, a CLI option. Refactors with no visible change get no
   CHANGELOG line.
7. **Tests at the lowest layer that can catch the bug** (AGENTS.md, "Testing"):
   unit by default; integration with the fake agent for anything that crosses processes
   (hooks, `lado mcp`, the server, tmux); container tests for `docker/` and runners;
   smoke and live for changes in how LADO talks to a real CLI. Every boundary gets a
   **negative test**: the call that must be refused is made and seen refused.
8. **The shared parts are done once.** The runsc pieces shared by M5a and M5b (the image,
   seccomp, AppArmor, doctor) are done by whichever track reaches them first (plan 7).

## 2. Map

### 2.1 Epics in order

| Epic | In plain words | Depends on | Waits for experiments | Default for users changes? |
|---|---|---|---|---|
| **M1** Agent API groundwork | Agents get a personal pass; the code that agents run is cut in two halves; the protocol is written down | — | E9, E14, E15, E10 (done) for the threat model | no |
| **M2a** Agent API in the server | The agents' requests go to `lado server` instead of touching LADO's files themselves | M1 gate (passed 2026-12-01) | — | **yes, once (D2)**: `lado server` always runs |
| **M2b** The boundary | An agent no longer gets LADO's folder, the tmux socket or other sessions' secrets; the code can run agents elsewhere | M2a's tools on the server | — | no |
| **M3** Survive restarts | Work is snapshotted, conversations continue after a restart; a network proxy that watches; a separate user for agents if possible | M2b (hooks and `lado mcp` must no longer open `lado.db`: E10) | E12 (conversations); E10 done | no (all opt-in) |
| **M4** The runner | Sessions can run in a separate container (the runner); on a Linux server, a container per session (runc) | M3 | E1 (storage default), E8 (limits, see Q-6), E7 (where runc is offered), E2 (warnings) | no (opt-in per project) |
| **M4b** Closing the network and keys | The proxy enforces a list of allowed hosts; keys and git tokens never enter the sandbox; logins per session | M4 | E4 (logins) | no (opt-in with M4) |
| **M5a** Cloud | LADO on an own server: protected panel, runner beside it, gVisor | M4b | E11 (hybrid only), E5 | no (a new install kind) |
| **M5b** Local gVisor | runsc for local machines; then, by the human's decision, isolation by default | M4b | E1, E2, E5, E6, E7, E8, E12, E13; Q5 | **yes, by the human's decision at M5b's gate** |
| **M6** Cloud service | Hosted LADO, bring your own key | M5a, lawyers | — | a new product |

### 2.2 The diagram

```
M0 experiments (running alongside, results feed the gates below)
 │
 ▼
M1 ──► M2a ──► M2b ──► M3 ──► M4 ──► M4b ──┬──► M5a (cloud) ──► M6 (service)
                 ▲      ▲      ▲      ▲     │
                 │     E10    E1,E8   E4    └──► M5b (local runsc) ──► isolation by default
                 │     E12    E7,E2               ▲
                 │                                E5,E6,E12,E13, Q5
       (M2a tools one per release:
        list_models → finish_worker → spawn_worker → start_session)
```

### 2.3 What can run in parallel

- **M0 and M1.** The M0 experiments still open (E1, E2, E4-E8, E11-E13) run on their own
  machines and in their own sessions (plan, "How M0 and M1 run") while M1 is coded. M1
  needs only the results already in (E9, E14, E15, E10) for the threat model at its gate.
- **Inside M1.** M1-1 (token), M1-4 (artifact confinement) and M1-10 (`LADO_HOME`
  closed) depend on nothing and can go in parallel; M1-10 can ship first. M1-2 (hook split)
  and M1-3 (MCP front) take M1-1's token, touch different files and go in parallel once
  M1-1 is merged (or from its branch); M1-6 (prototype) starts once
  M1-2 and M1-3 are merged or from their branches; M1-7 (spec) and M1-8 (decision record)
  close the epic.
- **Inside M2a.** M2a-1 no longer waits: Q-12 (the socket's parent folder) was decided
  2026-12-02, always `/tmp`. M2a-3a to M2a-3c go in order after M2a-2. After M2a-1 to M2a-4, the session passes (M2a-6) and the MCP
  front (M2a-7a, then M2a-7b) can go in parallel with M2a-3b and M2a-3c; key rotation
  (M2a-14) any time after M2a-3c; the four tools (M2a-8 to M2a-11) are one per release, in
  order, as the plan says, then the checks before the default (M2a-11b) and the flip.
- **Inside M2b.** The execution backend (M2b-1), the git workspace (M2b-2) and the launch
  bundle (M2b-3) are independent; the removal of LADO's variables from the agent's
  environment (M2b-8) waits for every agent-side reader to be moved (M2b-5 to M2b-7).
- **M3's tasks** are independent of each other, except M3-4 after M3-3a; M3-5 needs
  M1-10 and M2b's tasks M2b-5 and M2b-8 merged.
- **M4's images (M4-1)** can start during M3; the runner's channel and backend wait for
  M3's snapshots only for the "across a runner restart" part of M4's gate.
- **After M4b** the two tracks M5a and M5b run in parallel (plan 7).

### 2.4 Experiments and what each one unblocks

| Experiment | Status (plan, section 5) | Unblocks | If it fails |
|---|---|---|---|
| E14 | done, passed | M5a: runsc as the host's runtime on an own server; M4-7 network scheme B | — |
| E9 | done, softened threshold | M4-7: runc mode only on a Linux host with Docker, with its flags | — |
| E3 | done, passed | M3-3 and M4b-1: the strict proxy may live inside the runner | — |
| E15 | done, passed | M5b: R-uid as a candidate (Q5) | — |
| E1 | not started | M4-6: the storage default (bind or volume); M2b-2: whether the read-only fingerprint becomes asynchronous; M5b: runsc only by choice if over 3× slower | the volume becomes the default; runsc stays opt-in |
| E2 | not started | M4: memory warnings; M5b: a shared rootfs and the installer warning | — |
| E4 | not started | M4b-7: logins per sandbox for Claude | a login per sandbox for Claude too |
| E5 | not started | M5a, M5b: the runsc release to pin | pin to a release with the fix |
| E6 | not started | M5b on Windows | fix the installer before M5b |
| E7 | not started | M4-7 and M5: where runc or runsc is offered at all | `lado doctor` says so; not offered there |
| E8 | not started | M5b: limits in the nested runner; see Q-6 for M4 | limits per container |
| E10 | done, passed with conditions | M1-10: `LADO_HOME` closed to other users; M3-5: the separate uid step in the Docker image, strictly after M2a and M2b; M2b-12: secrets out of command lines; M4-1: an entrypoint without sudo | — |
| E11 | not started | M5a step 4 (the hybrid) | asynchronous hooks before the hybrid |
| E12 | not started | M3-1 labels; M5b's default | a CLI that cannot is labelled; Claude or Codex failing blocks M5b's default |
| E13 | not started | M5b: Docker Sandboxes as an external provider | the question is closed |

## 3. Epics

Each task block has the same fields. **Size**: S is under a day of a coding agent's work
and a short review, M is one to three days, L must be split before it starts. **Depends
on** names tasks that must be merged first.

### 3.1 M1: Agent API groundwork

**Goal in plain words.** Today every agent's helper programs (`lado hook`, `lado mcp`) open
LADO's database and LADO's tmux server themselves, with no proof of who they are. M1 gives
each agent a personal pass (a token), splits those helpers into a thin "client" half and a
"server" half that still run in one process, writes the protocol between the halves down,
and tries the whole idea once in a throwaway prototype.

**What the user sees.** Nothing, except two fixes: an agent can no longer make an artifact
out of a file outside its own folders (M1-4), and LADO's folder is closed to other users of
the machine (M1-10).

**What it protects against.** Nothing closed yet (the plan's threat table has no M1
column). M1-4 closes one concrete path of T1 (an artifact of `~/.lado/lado.db` or of a token
file, A1 C13). M1-1 is the base of T2's closure in M2b.

**Entry conditions.** The thresholds approved (done before M0). Nothing else: M1 is
refactoring with no change of behaviour, apart from the two small fixes M1-4 and M1-10. Both fixes
were accepted by the human on 2026-11-28 with their side effects (a kit making an artifact
from a file elsewhere gets a loud refusal; another account can no longer read `~/.lado`).

**Exit gate** (plan 7, M1): the Agent API protocol spec merged in `openspec/specs`; the
decision record on the process model merged; the prototype reviewed; the threat model
(plan, section 4) approved by the human, with the first M0 results (E9, E14, E15, E10) in.

#### M1-1. A token per agent

- **Goal.** Each launch of an agent gets `LADO_AGENT_TOKEN`, a value that proves "I am
  agent A of session S, launch I". The in-process halves check it; env identity
  (`LADO_SESSION`, `LADO_AGENT`) becomes a claim the token must match.
- **Scope.** In: a new module `agent_token.py` with `mint(session, agent, instance)` and
  `verify(token) -> (session, agent, instance)`; HMAC-SHA256 over a versioned string
  `v1|<session>|<agent>|<instance>`, the token carries a key id; keys in
  `LADO_HOME/agent-api/keys/<id>` (mode 600, made on first use); rotation: a new key is
  made on demand, a key is kept while any running agent's launch used it, retired after.
  The check in `hooks.main` and `mcp_stdio.main`: a wrong or missing token is handled like
  an earlier instance today (hooks.py 345-346: exit 0, nothing done), logged to `hooks.log`
  and the error journal. Out: any transport (M2a); permissions beyond what exists
  (`COMMAND_TOOLS`, mcp_server.py 37, and the read-only role, line 106, stay where they
  are; M2a moves them to the server).
- **Where in the code.** `providers/base.py` `agent_env` (686) adds the token;
  `runtime._command` (3673) and the window's `env.json` carry it like other variables
  (never in argv, never in tmux's environment: docs/design/agents.md); `agent_env.RESERVED`
  already reserves every `LADO_*` name; `hooks.main` (332), `mcp_stdio.main` (421),
  `login_wait.main` (69).
- **Compatibility.** A hook or `lado mcp` started with **no** token is an agent launched by
  a LADO before this task (section 4.1): accept it as today, logged once per agent, until
  the session's next restart. A token that is present and wrong is refused.
- **Users see.** Nothing.
- **Switch / rollback.** No switch: there is no behaviour change. Rollback is a revert.
- **Tests.** Unit: mint/verify, a tampered token, another instance's token, a retired key,
  key file mode. Unit `test_providers.py`: the token is in the agent's env, not in argv.
  Integration (`tests/integration/test_agents.py`): a fake agent's hook with a wrong token
  changes no status; with the right one it does.
- **Docs/spec.** docs/design/agents.md (the agent's environment); docs/design/modules.md
  (the new module).
- **CHANGELOG.** No: not visible.
- **Size / depends on.** S. —

#### M1-2. The hook split in two halves, with the two event classes

- **Goal.** `lado hook` becomes a client half (read stdin, take the read-only fingerprint
  when due, call the server half, print the answer) and a server half (the instance fence,
  `parse_event`, `handle`, `_mark_printed`), still in one process. Each neutral event is
  tagged with its class, "needs an answer" or "notification" (plan 6.1).
- **Scope.** In: a new module `agent_api.py` with `hook_event(token, native, payload,
  fingerprint) -> output`; `hooks.main` becomes the client and calls it through one
  function of a client module (`agent_client.py`) whose only implementation in M1 is the
  in-process call; the event class as data next to the neutral events in
  `providers/base.py` (26-38: `SESSION_START` … `HOOK_ERROR`), with a function
  `event_class(provider, native) -> NEEDS_ANSWER | NOTIFICATION` that each provider can
  refine. The fingerprint and its baseline file (`hooks._fingerprint` 119,
  `_write_baseline` 110) move to the client; the client learns `read_only` and the hook
  limit from two new hook arguments that `base.hook_argv` (831) writes (A1, seam 1). Out:
  any socket; the on-disk queue (M2a-3).
- **Where in the code.** `hooks.py` (`main` 332, `handle` 182, `_idle` 292,
  `_wait_for_mcp` 81 stays on the server side); `providers/base.py` `hook_argv` 831;
  the providers' hook writers: `claude.py` 364-373 (settings.json), `codex.py`
  (config.toml `[hooks]`), `opencode_family.py` 258 and 380 (the plugins' options);
  `opencode_plugin.js` and `opencode_tui_plugin.js` pass the argv through unchanged.
- **Compatibility.** The server half accepts the old argv shape (no new flags): it then
  takes the fingerprint itself, as today. Agents launched before the update keep working
  until they restart.
- **Users see.** Nothing.
- **Switch / rollback.** None needed; revert.
- **Tests.** The whole suite unchanged (A1 lists the protecting files:
  `test_read_only_hooks.py`, `test_providers.py`, `test_runtime.py`, `test_liveness.py`,
  `test_error_journal.py`, `test_recommendation.py`; integration `test_agents`,
  `test_read_only`, `test_mid_turn_messages`, `test_human_messages`, `test_session_loop`,
  `test_agent_liveness`; `make test-js` for the plugins' argv). New unit test in the style
  of `tests/test_lazy_imports.py`: importing the client module loads none of `lado.state`,
  `lado.runtime`, `lado.tmux`. New unit test: every neutral event of every provider has a
  class.
- **Docs/spec.** docs/design/agents.md (hooks section: the two halves, the classes).
- **CHANGELOG.** No.
- **Size / depends on.** M. M1-1 (the server half takes the token).

#### M1-3. The `lado mcp` front as a proxy

- **Goal.** The MCP front (`mcp_stdio.Front`, 155) talks to "an MCP backend" through an
  interface instead of to the SDK it loads in-thread. The local backend is today's
  in-thread SDK. The front's own reads and writes of `lado.db` go through `agent_api`.
- **Scope.** In: `McpBackend.open(token) -> (send_line, recv_line)` (A1, seam 2);
  `Front._prepare` (257) and `Front._record_ready` (324) call `agent_api.tool_set(token)`
  and `agent_api.record_ready(token)`; the answer cache (`_cache_folder` 68) keeps its
  place for now. Out: a remote backend (M2a); moving the cache (M2b-5; after M1: not moved, the
  server mode keeps none and the in-process cache goes with M2a-13, see M2a-7a).
- **Where in the code.** `mcp_stdio.py` (`Front`, `main` 421, `_load_server` 121);
  `mcp_server.py` (`build` 131, `serve` 514).
- **Users see.** Nothing; the fast start (openspec `mcp-server-start`) must stay as fast:
  measure the first `tools/list` before and after.
- **Switch / rollback.** None; revert.
- **Tests.** `test_mcp_stdio.py` (also guards the SDK's private `_lowlevel_server`),
  `test_mcp_server.py`; integration `test_mcp_start.py`, `test_mid_turn_messages.py`;
  `tests/smoke/probe_mcp.py` in CI (real CLIs list the tools). New: the front module
  imports no `lado.state` after start (lazy-import test).
- **Docs/spec.** docs/design/agents.md (MCP section).
- **CHANGELOG.** No.
- **Size / depends on.** M. M1-1.

#### M1-4. `write_artifact(file=)` only from the agent's folders

- **Goal.** Close the exfiltration path of A1 C13: today `artifacts.write` resolves
  `Path(me.cwd, file)` and an absolute path stays as it is (artifacts.py 271-274), read by
  `_read_file` (666) as the `lado mcp` process, so any file the user can read can become
  an artifact.
- **Scope.** In: a confined read: the resolved real path (symlinks resolved) must be under
  the agent's cwd, its worktree, or its temp folder (`base.make_temp_dir`, 782); else
  `ArtifactError` naming the rule. Out: reading the file on the client side and sending
  bytes (M2a-7, when a transport exists).
- **Where in the code.** `artifacts.py` `write` (246), `_read_file` (666); the tool's
  description in `mcp_server.py` `write_artifact` (271).
- **Users see.** An agent that tries to attach a file from outside its folders gets an
  error saying where files may come from.
- **Switch / rollback.** None (a security fix); revert.
- **Tests.** Unit `test_artifacts.py`: inside, outside, `..`, a symlink pointing out, an
  absolute path inside. Integration: the fake agent's `artifact_write` with a path in
  `LADO_HOME` is refused.
- **Docs/spec.** docs/design/artifacts.md; the artifacts spec under `openspec/specs/`
  (`artifact-panel` or a new requirement where `write_artifact` is specified: check which
  spec holds it).
- **CHANGELOG.** Yes, `### Fixed`: "**Artifacts only from the agent's own folders.** …".
- **Size / depends on.** S. —

#### M1-5. The event-class table per CLI

- **Goal.** For each of the four CLIs, a table: native hook event → neutral event → class
  → what the CLI does with the hook's output and at its deadline (`hooks.deadline`, 67;
  `TURN_END_HOOK_TIMEOUT`, base.py 828) → what happens when the hook exits empty. This is
  the input of the spec (M1-7) and of M2a-3.
- **Scope.** In: read each provider's hook writer and the facts already checked by hand in
  docs/design/agents.md; check by hand what is not written there (a short smoke run per
  CLI if needed). Out: code.
- **Where.** `providers/claude.py`, `codex.py`, `opencode_family.py`, `kilo.py`,
  `opencode.py`; the M1-2 code.
- **Users see.** Nothing.
- **Tests.** M1-2's "every event has a class" test is the code's half of this table.
- **Docs/spec.** A section of the M1-7 spec.
- **CHANGELOG.** No.
- **Size / depends on.** S. M1-2.

#### M1-6. The throwaway end-to-end prototype

- **Goal.** Prove the whole path once, cheaply, before the spec is fixed: the Agent API
  over a Unix socket served by `lado server`, a second execution backend that runs an
  agent in a plain container (no sandbox), the fake agent, one supervisor and one worker
  exchanging a message and the worker's commit reaching merge.
- **Scope.** In: whatever is quickest; findings written as a list for the spec and the
  decision record (latency of a hook over the socket; what broke when LADO_HOME was not
  mounted; how the MCP front's calls map onto the server; how long ops behave). Out:
  quality, tests, reuse. Per the plan: a draft PR on ladohq labelled "prototype, do not
  merge", closed and its branch deleted once its findings are in the spec; no CHANGELOG.
- **Where.** A separate branch from M1-2/M1-3.
- **Users see.** Nothing.
- **Tests.** None required; a script that runs it end to end is the deliverable.
- **Docs/spec.** The findings, as an artifact of the session and attached to the tracker
  task; then folded into M1-7 and M1-8.
- **CHANGELOG.** No.
- **Size / depends on.** M (timeboxed to three days). M1-2, M1-3.

#### M1-7. The Agent API protocol spec

- **Goal.** A capability spec in `openspec/specs/agent-api/` that M2a implements.
- **Scope.** In (plan 6.1 and M1 step 5): the version and its handshake (modelled on
  `state.SchemaError`, which `hooks.main` already swallows); the token and what it
  permits (tool sets per role, `COMMAND_TOOLS`, read-only roles); event ids and "at least
  once, processed exactly once"; retries and their budget against each CLI's deadline;
  the two event classes and the M1-5 table; the on-disk queue (where, size limits, strict
  parsing on replay); long operations (`spawn_worker`, `start_session`: an operation id,
  a timeout, polling for the result); the separate entry (a Unix socket, not the UI's
  routes); errors and what the client prints. As a proposal for the spec to confirm or
  change: HTTP/1.1 over the Unix socket with JSON bodies, headers `Authorization: Bearer
  <token>`, `Lado-Api-Version`, `Lado-Event-Id`; a client of the standard library only
  (A1 4.10: the client must not import the MCP SDK or `state`). Out: the runner channel
  (M4-2).
- **Where.** The repository's OpenSpec flow: a change under `openspec/changes/` with
  `proposal.md`, `design.md`, `tasks.md` and the spec delta, archived on merge into
  `openspec/specs/agent-api/spec.md` (as `openspec/changes/archive/` shows).
- **Users see.** Nothing.
- **Tests.** None (a document). Links checked.
- **CHANGELOG.** No.
- **Size / depends on.** M. M1-5, M1-6.

#### M1-8. The decision record on the process model

- **Goal.** Decide and write down: `lado server` is mandatory (D2) and how it is kept up
  (auto-start by `lado start`, any CLI command and the hook client; the Docker
  entrypoint); where the Agent API entry is (the socket's path; macOS limits a Unix
  socket path to 104 bytes, so a long `LADO_HOME` needs a short path, e.g. under
  `/tmp/lado-<uid>/` as the temp folders are, `base.py` 760-782); the fate of `lado loop`
  (the plan recommends moving the passes into the server, a thread per session with the
  same per-session lock, `loop.take_lock` 84); what `lado server stop` does while sessions
  run (Q-2).
- **Where.** A new design document `docs/design/agent-api.md` with a "Decisions" table in
  the style of `docs/epics/*/decisions.md` (Q-10), linked from docs/design/agents.md.
- **Users see.** Nothing.
- **CHANGELOG.** No.
- **Size / depends on.** S. M1-6.

#### M1-9. The threat model approved

- **Goal.** The human approves plan section 4 with the M0 results in. A docs task: update
  the plan's threat table with what M0 changed, bring it to the gate.
- **Where.** `docs/research/session-isolation-plan.md`, section 4 and the M1 row.
- **CHANGELOG.** No. **Size / depends on.** S. E9, E14, E15, E10 (done). E10 adds to
  the table: the agents read `lado.db` across uids until M1-10; the uid step's setuid
  helper is a new setuid-root path in the image (M3-5b).

#### M1-10. LADO's folder closed to other users

- **Goal.** `LADO_HOME` and the home of LADO's user in the Docker image have mode `700`,
  so that no other uid on the machine can list them or copy `lado.db`. E10 found
  `~/.lado` at `755` and `lado.db` at `644`: a second uid copied the database and read its
  23 tables (the projects, the git servers' addresses). What LADO already writes with
  `700`/`600` (secrets, tokens, `server-token`) stays as it is. Useful without the uid
  step: on a shared Linux machine other local users can read `lado.db` today.
- **Scope.** In: `state.home()` makes the folder with `700`; at start (`lado server`,
  `lado start`) LADO tightens `LADO_HOME` to `700` when it owns it and it is wider,
  silently (the folder should have been closed from the start; the human, 2026-11-28);
  the server's umask `077` for the files it creates under `LADO_HOME`
  (`lado.db`, `server.json`, lock files, messages, artifacts); the image's entrypoint does
  `chmod 700 /home/lado`; a `lado doctor` check "LADO's folder is readable by others" with
  the command that fixes it. Out: a `LADO_HOME` the user set to a folder LADO does not own
  (doctor warns, LADO does not change it); the agent's uid (M3-5).
- **Where in the code.** `state.py` (`home` 1482), `server/run.py` and `cli.py` (the
  start), `docker/entrypoint.sh`, `doctor.py`.
- **Users see.** Nothing at start; a doctor check for a folder LADO cannot close. Docs: docs/cli.md (`lado doctor`).
- **Switch / rollback.** No switch: a revert. A user who relied on reading `~/.lado` from
  another account loses that (CHANGELOG says how to read it as LADO's user).
- **Tests.** Unit: a new home is `700`; a wide home is tightened, with no message; a home
  owned by another uid is left and reported by doctor. Container: `stat` of `/home/lado`
  and `~/.lado/lado.db` in the image.
- **CHANGELOG.** Yes, `### Improved`: "**LADO's folder is closed to other users of the
  machine.** …".
- **Size / depends on.** S. —

**Risks of M1 and how it limits them.** The split could slow every hook (an extra layer):
M1-2 keeps one process and the prototype measures the socket. The prototype could grow
into the product: it is timeboxed and never merged. The token could leak into argv or
tmux's environment: a test checks both.

### 3.2 M2a: the Agent API in `lado server`

Brought up to date after M1 (0.50.0, LAD-321) on `main` c44694ae, 2026-12-02. M2a now
builds against three approved sources, which win where this section and they disagree:
the protocol spec [`openspec/specs/agent-api`](../../openspec/specs/agent-api/spec.md)
(24 requirements; "the spec" below), the process model's record
[docs/design/agent-api.md](../design/agent-api.md) ("row N" below) and the epic's records
[docs/epics/lad-321/](../epics/lad-321/) (its plan's "Later", its report). Line numbers
below were rechecked on c44694ae.

**Goal in plain words.** The agents' helpers stop doing LADO's work themselves: they send
requests to `lado server`, which does it. For a native install this means `lado server`
always runs in the background (D2). The tools that change the most are moved one per
release: `list_models`, then `finish_worker`, then `spawn_worker`, then `start_session`.

**What the user sees.** Until the flip (M2a-12): nothing. At the flip, in one minor
release: `lado server` runs in the background on a native install whenever a session runs
(it starts by itself); `lado doctor` checks it; when it is unreachable, the session's feed
says "LADO server was unreachable from <agent> for <n> s" and messages arrive late, never
lost and never twice; an agent whose token is refused gets one feed notice with the way
out instead of messages typed again (M2a-3c). Docker users see nothing: the image already
runs the server as its main process.

**What it protects against.** Nothing closed by itself; it makes M2b possible (the plan's
M2b column). After M2a-11 no agent process starts panel processes (A1 4.12: a detached
`lado loop` from the supervisor's `lado mcp`). The spec's refused mark (M2a-3c) is the
plan's T16.

**Entry conditions.** M1's gate passed: done 2026-12-01 (the spec, the record, the
prototype reviewed, the threat model approved; [report](../epics/lad-321/report.md)).

**Exit gate** (plan 7, M2a): the integration suite green through the server; a server
failure mid-turn checked by a test (plan 6.1); the CI budget kept (Q-3); the spec's
"checks before the default" done (M2a-11b).

The switch for the whole epic: `LADO_AGENT_API=inprocess|server`, read by the client.
Default `inprocess` until M2a-12. With `server`, a client that cannot reach the server
never falls back to in-process: it follows the spec's failure rules (plan 6.1).

**What M1 built, which M2a starts from.** `agent_token.py` (the launch's token; `mint` 50,
`verify` 57, `refusal` 82; keys in `LADO_HOME/agent-api/keys/`, never rotated);
`agent_client.py` (the client half: `HookCall`, `hook_event`, `hook_done`, `McpCall`,
`mcp_refusal`/`mcp_tool_set`/`mcp_ready`; `STARTUP_RESERVE` 26, `QUEUE_RESERVE` 27; its only
implementation the in-process call into `agent_api`); `agent_api.py` (the server half:
`hook_event` 34, `hook_done` 71, `mcp_refusal` 123, `mcp_tool_set` 135, `mcp_ready` 148);
`hooks.main` (335) is the client of the hook, still in `hooks.py`, which loads `state`;
`mcp_stdio.Front` (223) talks to an `McpBackend` (175) whose `open` returns an `McpStream`
(167), a pair of line pipes to the SDK running in a thread (`InThreadBackend`, 186); the
event classes per CLI (`providers/base.py`, the hook table in docs/design/agents.md);
`state.SCHEMA_VERSION` is 45.

**Carried from M1 into M2a** (the epic's plan, "Later" and S11's review; the record's open
rows; the human's answers). Each lands in a task below or is placed later:

| Item | Source | Where |
|---|---|---|
| G1: a notification answered 5xx other than 503 is neither queued nor refused; make exact | S11's review | M2a-2 |
| G4: a hook event's effects and its id committed together | S11's review | M2a-3a |
| F7: a client alive that never reads holds `lado mcp`'s exit on a write | S11b's review | M2a-7a |
| The spec's numbers (10 s, 2 s, 60 s, 25 s, 24 h, 10 min, 120 s, the queue's caps) are first estimates: measure them | S11's review | M2a-11b (measured), M2a-5 (CI time) |
| The hook table's "not checked" rows the spec names (a limit other than `Stop`; Kilo's and OpenCode's awaiting of plugin handlers; `dispose` at exit): checked before the default | the spec, "leans on no fact of a CLI nobody checked" | M2a-11b |
| Where `hooks.log` lives for a client without `LADO_HOME` | S11's build report | placed later: M2b-5 (every M2a client has `LADO_HOME`); M2a-2 sends client errors to the server's journal |
| A refused token is visible only in `hooks.log`, and the message is typed again up to 4 times | S5's manual check (#9159) | M2a-3c |
| Agent key rotation (a new key on demand, an old key kept while a running launch uses it, then retired), promised to M2a by #9106; in no spec yet | #9106 (S5) | M2a-14 |
| The light client entry: `lado hook` / `lado mcp` without `lado.cli`; `hooks.main` leaves `hooks.py` | row 9; S6b's leftover | M2a-2 |
| `mcp_stdio` loaded a second time by `agent_api` for `tool_set` until the tool set moves to the server | S7's review F1 | M2a-7a |
| The MCP front's answer cache under `LADO_HOME/mcp-cache/` | S7's Out of scope ("M2a") | M2a-7a: in server mode the front keeps no cache (the spec); the in-process cache goes with M2a-13 |
| The socket's parent folder | row 3 | Q-12, decided 2026-12-02 (#9931): always `/tmp`; built in M2a-1 |
| `lado server stop` while sessions run | row 7, open (Q-2) | M2a-12 |
| The socket inside an agent's container; TCP | row 10, open | placed later: M2b (the second backend) |
| Who brings the host's server back when every agent runs in a container | S10's review E5 | placed later: M2b |
| One uid or one per agent, and the queue's folder under `LADO_HOME` 700 | #9731 | placed later: M3-5 |

#### M2a-1. The Agent API entry in `lado server`

- **Goal.** `lado server` listens on its own Unix socket for the Agent API, with the
  token check and the version handshake, beside the UI's HTTP port. None of the UI's routes
  are reachable on it, and no Agent API route on the UI's port.
- **Scope.** In: a listener in the server process, a thread per connection (row 11), not a
  mount on the FastAPI app of `server/app.py`; the socket at
  `/tmp/lado-<uid>/api-<h>.sock` (row 3: `<h>` the first 12 hex digits of the SHA-256
  of the resolved `LADO_HOME`; the parent always `/tmp`, whoever starts the server, the
  starter's `TMPDIR` not used (Q-12, decided 2026-12-02); the socket 600, its folder 700
  and checked as `base.make_temp_dir` checks (not a link, a folder, the user's own); a
  folder another user made first stops the server naming the path, never taken over; the
  path written to `server.json`; never under an agent's own temporary folder; the periodic
  chores make the socket again when a cleaner of temporary files removed it); the path's
  length is fixed (about 35 bytes) whatever `LADO_HOME` and `TMPDIR` are, so the server has
  no length check and no "set a shorter `TMPDIR`" hint; HTTP/1.1 with JSON bodies; the
  size cap before any read (413), strict parsing of known fields (400), never a request
  applied in part; `Lado-Api-Version`, an integer, the server serving N and N-1, 409 naming them otherwise,
  no retry; `Authorization: Bearer <token>` on every route, 401 with a fixed reason before
  any read of `lado.db`; through the Agent API **no request goes on without a token** (an
  agent launched before tokens is refused, unlike the in-process path's "no token: as
  today", `agent_token.refusal`); the token alone gives session, agent, launch and tool set
  (no request names its role); the handlers call `agent_api.*`. Out: the client (M2a-2);
  TCP (row 10, M2b).
- **Where in the code.** `server/run.py` (`serve` 315, `housekeeping` 94,
  `resume_sessions` 71, `stop` 498); `agent_api.py`; `agent_token.py` (`refusal` 82);
  `providers/base.py` (`temp_path` 817, `make_temp_dir` 824: the folder's check).
- **Users see.** Nothing (no client uses it yet), except a server that refuses to start
  when `/tmp/lado-<uid>` is not a folder of the user's own (a link, a file, another user's),
  naming the path.
- **Switch / rollback.** Unused until the client's switch says `server`.
- **Tests.** Unit: handlers with a fake request (each version case of the spec, a missing,
  forged and another launch's token, unknown route, oversize body, unknown field,
  malformed JSON); the path the same with a long test home and a long `TMPDIR`, and far
  below 104 bytes; the folder's check (a link, a file, another owner refused, naming the
  path). Integration
  (`test_server_process.py`): the socket exists with mode 600 in a folder 700; a UI route
  asked on the socket is 404; a request without a token is 401 and reads nothing; the
  socket removed under a running server is made again by its chores.
- **Docs/spec.** docs/design/agent-api.md (row 3's parent decided); docs/design/ui.md
  ("Server").
- **CHANGELOG.** No.
- **Size / depends on.** M. Nothing (Q-12 decided 2026-12-02).

#### M2a-2. The client transport and the light client entry

- **Goal.** `agent_client.py` gains a socket transport (HTTP over the Unix socket with the
  standard library, `http.client` on an `AF_UNIX` socket), and the hook and `lado mcp` get
  an entry of their own that does not import `lado.cli` (row 9: most of a hook's time today
  is that import, 85-96 ms against 22-27 ms for the client alone in the prototype).
- **Scope.** In: the transport, chosen by `LADO_AGENT_API`; the address from a new launch
  variable (`LADO_AGENT_API_ADDRESS`, set by `providers/base.agent_env` 725 from
  `server.json`), never computed by the client (the spec, "reaches the server by the
  socket's path"); headers `Lado-Api-Version`, `Lado-Event-Id` (128 random bits per hook
  run, the same in every attempt), `Lado-Age` (seconds since the hook or call began, by
  the monotonic clock, never a time of day), `Lado-Wait` (the request's timeout); the
  retry budgets by class (the spec: "needs an answer" retries with the same id until the
  CLI's limit from its age less LADO's reserves, at most 10 s, then ends empty and exits 0;
  "notification" makes one attempt within 2 s, or the CLI's limit less the reserves where
  shorter, never retries, and is queued only when the server is unreachable; 400, 401,
  409, 413 are logged, never queued); **G1**: what a 5xx other than 503 is for each class,
  made exact here and written into the spec; the client's own unexpected errors go to the
  server's error journal (`where`, both versions, the agent), queued as notifications while
  it is unreachable; the light entry, a module that imports `agent_client` and the
  standard library only, so `hooks.main` (`hooks.py` 335) leaves `hooks.py` (S6b's
  leftover); `base.hook_argv` (879) and `base.mcp_server` (903) write it. The old argv
  (through `lado.cli`) keeps working until the session restarts (section 4.1). Out: the
  queue (M2a-3b); where `hooks.log` lives for a client without `LADO_HOME` (M2b-5).
- **Where.** `agent_client.py`; `hooks.py` (`main` 335); `providers/base.py` (`agent_env`
  725, `hook_argv` 879, `mcp_server` 903, `lado_command` 697); `telemetry.py` (`record` 334,
  the journal's line from a client).
- **Users see.** Nothing.
- **Tests.** Unit: retry until the budget, no retry after it, the same id in each attempt,
  a notification's single attempt, each refusal code logged and not queued, the age
  header. Lazy-import tests (`tests/test_lazy_imports.py`): the entry and the client import
  no MCP SDK, no `lado.cli`, `lado.state`, `lado.runtime` or `lado.tmux`. Integration: a
  hook of the old argv shape still works; `make test-js` (the plugins pass the argv).
- **Docs/spec.** agent-api spec (G1); docs/design/agents.md (the hook's entry).
- **CHANGELOG.** No. **Size / depends on.** M. M2a-1.

#### M2a-3a. Hook events through the server: ids, age, deadlines

- **Goal.** With `server` mode, every hook event goes to the server as one request and is
  processed exactly once.
- **Scope.** In: the hook route on the server calling `agent_api.hook_event` and
  `hook_done`; event ids kept under their launch for 24 h with the stored answer (a repeat
  gets the first answer; a repeat while the first is processed waits for it, or 503 past
  its `Lado-Wait`; the same id from another launch is that launch's own); **G4**: an
  event's effects and its id committed in one transaction; a live event dated as the
  server's clock less its age; `Lado-Wait` bounds every wait of the server; work a client
  gave up on is finished and recorded, and what its answer handed over is typed in by the
  sweep (`runtime.sweep` 2570); `_wait_for_mcp` (`hooks.py` 75, a 20 ms poll of
  `lado.db`, up to `MCP_READY_TIMEOUT` 20 s) becomes a wait inside the session-start
  request, which the client waits for up to 25 s or the CLI's limit less the reserves; the
  table of ids: schema bump `state.SCHEMA_VERSION` 45 → 46, a step in `MIGRATIONS`,
  `tests/agent_helpers.previous_schema` updated (one table for hook event ids and tool call
  ids, started and answered, would save M2a-7b a second bump: the design decides).
  Out: the on-disk queue (M2a-3b); the refused mark (M2a-3c).
- **Where.** `agent_api.py`, `hooks.py` (`handle`, `_wait_for_mcp` 75), `state.py`,
  `server/run.py`.
- **Users see.** Nothing.
- **Switch / rollback.** `LADO_AGENT_API=inprocess`.
- **Tests.** Unit: the spec's scenarios of "processed exactly once", "tells its age",
  "both sides keep deadlines" (a slow MCP start of 15 s still answered; `Lado-Wait: 8.5`
  answered at 8.5 s). Integration with the fake agent: a lost answer re-sent hands nothing
  over twice; `tests/test_state.py` for the migration.
- **Docs/spec.** docs/design/agents.md (hooks over the server).
- **CHANGELOG.** No (not default yet; the schema bump makes its release minor).
- **Size / depends on.** M. M2a-2.

#### M2a-3b. The on-disk queue and the receipt apart from the answer

- **Goal.** A hook that cannot reach the server queues the event's facts on disk; the
  server reads them strictly; a message's receipt is confirmed apart from the hook's answer.
- **Scope.** In: the queue folder of each launch, under the agent's state folder
  (`base.state_path` 772, `LADO_HOME/agent-state/<session>/<agent>/`, e.g.
  `api-queue/<instance>/`), its path given **in a launch variable from this task on**, and
  the client finds it from that variable alone, without `LADO_HOME` (the spec, "the on-disk
  queue lives where the launch says"; M2b-8 keeps that variable); entries of facts only
  (messages received, the turn's end, its error, notifications), never an answer to print;
  one file per entry, written whole and renamed; caps of entries and bytes per launch, the
  dropped count kept beside it and told to the journal and the feed; the server reads a
  launch's queue at its start, at that launch's next request (before the live one, oldest
  first, by the written time) and in its chores, refusing an entry over the cap, not JSON,
  with an unknown field or naming another session, agent or launch (moved aside,
  journaled); queued entries ordered and measured by their own clock, never compared with
  the server's; receipts confirmed by message id (a confirmed message is never typed
  again); one feed notice per agent and outage, "LADO server was unreachable from <agent>
  for <n> s".
- **Where.** `agent_client.py`, `agent_api.py`, `providers/base.py` (`agent_env` 725,
  `state_path` 772), `runtime.py` (the receipt), the feed (`server/feed.py`).
- **Users see.** Only in `server` mode: the notice above.
- **Switch / rollback.** `LADO_AGENT_API=inprocess`.
- **Tests.** Integration with the fake agent, the gate's test: the server is killed in the
  middle of a turn; the turn ends; the agent stops as if it had no messages; a message
  sent meanwhile is delivered once after the server comes back; no event is applied twice;
  at most one notice per agent; the socket removed by a cleaner and made again by the
  chores, the queue read with no live event. Unit: the queue's parsing refuses oversize,
  malformed and another agent's entries; the full queue's count.
- **Docs/spec.** docs/design/agents.md; agent-api spec only where the build changes a
  number.
- **CHANGELOG.** No. **Size / depends on.** M. M2a-3a.

#### M2a-3c. No retyping after a server start; refused agents get no message typed again

- **Goal.** The two delivery rules of the spec that keep a message from reaching an agent
  twice or forever: after its own start the server holds back retyping; a launch whose
  hooks are refused gets its messages failed, not typed again.
- **Scope.** In: after its start the server types nothing again into an agent whose last
  contact was before that start, until the agent made a request, its queue was read with
  nothing for that message, or 60 s passed; the usual delays count from then (the
  prototype's duplicate, S9's x2); the refused mark: a hook naming an agent's current
  launch refused because LADO's key is gone or unreadable, or its version refused with a
  valid token, marks the launch refused; its messages fail at once with their senders
  told; one feed notice per launch with the agent, the reason and the way out (`lado
  stop`, then `lado start`); a forged key id and an earlier launch's refusal mark nothing.
  This answers S5's observation (a refused token visible only in `hooks.log`, the message
  typed up to 4 times). The mark lives in the server half (`agent_api`), so it holds in
  both modes. Out: rotation (M2a-14).
- **Where.** `runtime.py` (`sweep` 2570, `_plan` 2620), `agent_api.py`, `agent_token.py`
  (`refusal` 82), `server/run.py` (the start's time), `server/feed.py`.
- **Users see.** In both modes: a feed notice for a refused agent instead of silence
  (`### Fixed` line if it ships before the flip; wording by the human).
- **Tests.** Integration: the spec's scenarios (the key gone; a forged token; an earlier
  launch; a message taken while the server was down not typed again 15 s later; no receipt
  in 60 s and the retyping goes on).
- **Docs/spec.** docs/design/agents.md (delivery); the plan's T16 note if the build changes
  what is left.
- **CHANGELOG.** Yes if users see the notice before M2a-12: `### Fixed`.
- **Size / depends on.** M. M2a-3b.

#### M2a-4. Automatic start and `lado doctor`

- **Goal.** `lado start`, any CLI command that needs it, the hook client and `lado mcp`
  start the server if it is not running (row 2), the way `loop.ensure` (loop.py 134;
  cli.py 1070) starts a loop today; `lado doctor` checks it is up and its socket answers;
  a crash goes to the error journal.
- **Scope.** In: `server/run.start_background` (412) from the CLI and the clients (once per
  call, never waiting past the client's budget, and only with the `LADO_HOME` the launch
  gave: a client without `LADO_HOME` starts nothing and its call fails as an unreachable
  server's); the doctor check; the Docker entrypoint needs no change (the server is the
  container's command), checked by a container test. Out: the flip of the default
  (M2a-12).
- **Where.** `cli.py`, `server/run.py`, `doctor.py`, the client entry (M2a-2).
- **Users see.** In `server` mode only.
- **Tests.** Integration: no server running, `lado start` brings one up; a hook with no
  server running brings up the server of its own home; a client without `LADO_HOME` starts
  none. Container: the image's server answers on the socket.
- **CHANGELOG.** No. **Size / depends on.** M. M2a-1, M2a-2.

#### M2a-5. The integration fixture with a server per test, and the CI budget

- **Goal.** The integration suite can run with a real `lado server` per test home, and
  CI runs the suite in both modes (as it runs the provider matrix).
- **Scope.** In: a fixture in `tests/integration/conftest.py` that brings up a server per
  test's `LADO_HOME` when the mode is `server` (each test has its own home and tmux
  socket, docs/testing.md; the socket's path stays under the limit with the test homes'
  long paths, row 3); a CI job dimension in `.github/workflows/ci.yml` (job
  `integration`); the measurement of the extra time, written into the tracker task and the
  plan. Out: deciding the budget (Q-3); the spec's own numbers (M2a-11b).
- **Users see.** Nothing.
- **Tests.** The suite itself.
- **Docs.** docs/testing.md (the fixture, the second mode).
- **CHANGELOG.** No. **Size / depends on.** M. M2a-4.

#### M2a-6. The sessions' passes in the server

- **Goal.** Decided (row 4): the session loop's pass (`loop.run` 151: `check_windows`,
  `check_starts`, `check_turns`, `sweep`) runs in `lado server`, a thread per session,
  under the same per-session lock (`loop.take_lock` 84), so that a running `lado loop` and
  the server never both run one session's pass.
- **Scope.** In: the threads, their start and stop with sessions, the lock; `lado loop`
  stays as a command for the old mode. Out: removing `lado loop` (M2a-13, row 5).
- **Where.** `loop.py`, `server/run.py`, `runtime.py` (`start_session` 904,
  `stop_session` 3123, `resume_at_start` 3258).
- **Users see.** Nothing (in `server` mode, one fewer process per session).
- **Switch / rollback.** The mode switch.
- **Tests.** Integration `test_session_loop.py` in both modes; a test that a loop process
  and the server never run one session's pass at once.
- **Docs.** docs/design/agents.md ("the session loop").
- **CHANGELOG.** No. **Size / depends on.** M. M2a-5.

#### M2a-7a. The front answers MCP itself; the server owns the tool list

- **Goal.** In `server` mode `lado mcp` is the front alone: it answers the CLI's MCP
  protocol itself, with the tool set and the tool list (schemas included) the server gives
  from the code it runs, and keeps no cache of them on disk (the spec, "the server owns
  the tool set and the tool list").
- **Scope.** In: the front's own answers to `initialize`, `tools/list` and the protocol's
  housekeeping, with the standard library only (the client imports no MCP SDK); the
  server's route for the agent's tool set and list; a front that cannot reach the server
  at its start retries within 10 s and exits with the error on stderr before it answers
  `initialize`; `agent_api` stops loading `mcp_stdio` for `tool_set` (S7's review F1);
  **F7** (S11b's review): the front's exit is held by a write to a client that never
  reads, which the server mode answers, as no SDK runs in the front; the answer cache
  (`mcp_stdio._cache_folder` 78, `LADO_HOME/mcp-cache/`) is not used in `server` mode and
  goes with the in-process path (M2a-13). **Related bug: LAD-318**, `lado mcp`'s fast start
  does nothing with MCP protocol 2026-07-28 (Claude Code 2.1.332): the cache is keyed by
  the protocol version the client asks for; the front's own `initialize` must serve that
  version (or the versions the CLIs send), and the fast start measured with it
  (openspec `mcp-server-start`: the first `tools/list` before and after). Out: tool calls
  (M2a-7b).
- **Where.** `mcp_stdio.py` (`Front` 223, `_prepare` 347, `_cached` 405, `main` 506,
  `cache_key` 61), `agent_api.py` (`mcp_tool_set` 135), `mcp_server.py` (`build` 131).
- **Users see.** Nothing (the tools agents see do not change).
- **Tests.** `test_mcp_stdio.py`; integration `test_mcp_start.py` in both modes (no cache
  folder written in `server` mode; no server at the start: exit within about 10 s);
  `tests/smoke/probe_mcp.py` in CI (each real CLI lists the tools); lazy-import test.
- **Docs/spec.** docs/design/agents.md (MCP section); `mcp-server-start` and
  `mcp-front-halves` specs modified for the server mode (the spec's Purpose says each
  change that builds a part of it modifies them).
- **CHANGELOG.** No. **Size / depends on.** M. M2a-2, M2a-4.

#### M2a-7b. The simple calls on the server

- **Goal.** The tools that only read or write LADO's state and type messages
  (`send_message`, `read_messages`, `ask_human`, `recommend`, `list_agents`,
  `list_artifacts`, `read_artifact`, `write_artifact`, `flow_status`, `flow_advance`) run
  in the server in `server` mode, each **one request per tool call** (row 6).
- **Scope.** In: **what happens to M1-3's seam.** `McpBackend.open → McpStream`
  (`mcp_stdio.py` 167-221) is a long-lived pair of line pipes to the SDK: carried over a
  socket it would be the prototype's stream that died with the server (row 6 (a)), which
  the spec forbids ("holding no connection between calls"). So the stream is not carried
  over the socket: in `server` mode the front sends each `tools/call` as one request with
  its own id and no backend stream; the stream seam stays only behind `InThreadBackend`
  for the `inprocess` mode and goes with it in M2a-13. On the server, a call runs the
  tool's function of `mcp_server.py` (`build` 131, the tools 134-516) for the token's
  agent, the tool set checked from the token (`COMMAND_TOOLS` 37; the read-only refusal,
  106), not an SDK session per agent. Retries with the same id for at most 10 s, then
  "LADO server is unreachable; the call was not made; it can be repeated", `lado mcp`
  running on; the next call after the server is back works; a call's id recorded started,
  durably, before any effect, and its answer once done, so a call cut by a restart ends
  with "LADO server restarted during <tool>; check <where its effect shows> before calling
  it again" and is never made twice (M2a-3a's table, or a bump of its own); a refused
  token's text with the way out. `write_artifact(file=)` is read by the front from the
  agent's folders (M1-4's rule, applied on the client side) and sent as bytes: a new
  server-side parameter (base64 content). `flow_advance`: the spec names only `spawn_worker` and
  `start_session` as long operations, so it moves here (it moves a run and may tell other
  agents); if the build finds it starts a process, it moves with `spawn_worker`. Out: the four heavy tools.
- **Where.** `mcp_stdio.py`, `mcp_server.py` (131-516), `artifacts.py`, `agent_api.py`.
- **Users see.** Nothing.
- **Tests.** Integration `test_mid_turn_messages.py`, `test_human_messages.py`,
  `test_flow_runs.py` in both modes; the spec's scenarios: a call during an outage over
  10 s, a short restart (4 s, made once), a send cut by a crash (error, sent once), a call
  that never started (made once); unit for the new parameter.
- **CHANGELOG.** No (the MCP tool's parameters agents see do not change). The internal
  parameter is not an agent-facing change. **Size / depends on.** M. M2a-7a.

#### M2a-8 to M2a-11. The heavy tools, one per release

Each of these is one task and one release, in this order (plan 7, M2a). In `server` mode
the tool runs in the server; the supervisor's `lado mcp` no longer resolves the login
shell, reads secret layers or starts processes for it. What a launch needs (the
environment's layers, `LADO_ENV_DIR`, `LADO_REPOS`, `LADO_AGENT_ENV`, the tmux socket) is
the session's, recorded with it, never the server process's own environment (row 8).

| Task | Tool | Code | What leaves the agent's process tree | Tests |
|---|---|---|---|---|
| M2a-8 (S) | `list_models` | `runtime.list_models` 1254; `mcp_server.py` 362 | the agents' environment and the model servers' keys (A1 N4) | unit `test_mcp_server.py`; integration `test_worker_model.py`, `test_session_model.py` both modes |
| M2a-9 (M) | `finish_worker` | `runtime.finish_worker` 1700, `close_worker` 1810, `remove_work` 1759; `mcp_server.py` 466 | git on worktrees, `tmux kill-window` | integration `test_agents.py` (finish, discard) both modes |
| M2a-10 (M) | `spawn_worker`, `flow_start`, `flow_cancel` | `runtime.spawn_worker` 1319, `agent_layers` 3579, `_ours` 3635; `runs.spawn_worker` 389, `runs.start` 45; `mcp_server.py` 380, 432, 453 | `$SHELL -ilc`, every secret layer, git and model keys, `env.json`, `git worktree add`, `tmux new-window` (A1 2.2); the session's recorded environment replaces the caller's (row 8). The GitHub login is no longer taken over on the way (`github_takeover` was removed with LAD-340 in 0.50.0), so nothing of it moves | integration `test_agents.py`, `test_flow_runs.py`, the canaries `test_project_secrets_canary.py`, `test_model_settings_canary.py` both modes |
| M2a-11 (M) | `start_session` | `runtime.start_approved_session` 2383; `loop.start` 121; `mcp_server.py` 495 | a detached `lado loop` Popen from the agent's tree (A1 N18); with M2a-6 the server runs the new session's pass itself | integration `test_session_start.py` both modes; a test that no process of the agent's tree is the parent of a loop |

Each: long operations follow the spec (`spawn_worker` and `start_session` at least): the
result within 2 s, else an operation id (random, kept under its launch, another launch's
is 404) that the front polls up to the tool's deadline (120 s in the epic's estimate);
a result kept 10 minutes; an unknown id after a restart or the deadline passed ends the
call with an error to check before calling again ("check list_agents" for
`spawn_worker`), and the operation is not stopped. The operations' table is a schema bump
unless an earlier one carries it (section 4.2). Users see nothing; no CHANGELOG line;
rollback is the mode switch. Each depends on the one before it and on M2a-7b.

#### M2a-11b. The checks before the default

- **Goal.** What the spec and the epic require before `server` becomes the default.
- **Scope.** In: the hook table's "not checked" rows the spec names (what a CLI does past
  a hook's limit other than Claude Code's and Codex's `Stop`; whether Kilo and OpenCode
  wait for their plugin's handlers; whether their `dispose` runs at exit), checked against
  each real CLI by smoke or live runs, or the row says why it cannot be; the spec's numbers
  (10 s, 2 s, 60 s, 25 s, 24 h, 10 min, 120 s, the queue's caps) measured on the server
  mode on a Mac and on Linux, and changed in the spec where the measurement says so. Out:
  code beyond the tests the checks need.
- **Where.** docs/design/agents.md (the hook events table); `openspec/specs/agent-api`;
  `tests/smoke/`, `tests/live/`.
- **Users see.** Nothing.
- **Tests.** The smoke and live runs themselves (each provider), recorded in the table
  with the CLI's version and date.
- **CHANGELOG.** No. **Size / depends on.** M. M2a-11.

#### M2a-12. The flip: `server` mode by default (D2)

- **Goal.** `LADO_AGENT_API` defaults to `server`. A native install runs `lado server` in
  the background whenever a session runs.
- **Scope.** In: the default; `lado server stop` with sessions running behaves as decided
  in Q-2 (row 7, open); `lado update`, `lado uninstall` and the session stop paths stop
  and start the server in the right order (`self_update.py`, `uninstall.py`);
  docs/install.md and docs/cli.md say that the server always runs and why. Out: removing
  the in-process path (M2a-13).
- **Users see.** A background process `lado server` on native installs; the doctor line;
  the "server unreachable" notice when it happens.
- **Switch / rollback.** `LADO_AGENT_API=inprocess` for one minor release (documented in
  docs/cli.md as a temporary way back); `lado update <previous>`.
- **Tests.** The CI default flips; the `inprocess` dimension stays until M2a-13.
  Integration `test_update_process.py` and `test_uninstall_process.py`: the server is
  stopped and started around them.
- **Docs.** docs/install.md, docs/cli.md, docs/design/agents.md, docs/design/ui.md,
  docs/design/agent-api.md (rows 1, 7).
- **CHANGELOG.** Yes, a minor release, `### Improved` (or `### Upgrade`): "**LADO's server
  now always runs.** On a computer without Docker, LADO keeps its server running in the
  background while any session runs; `lado doctor` checks it." Wording by the human.
- **Size / depends on.** M. M2a-11b; Q-2's answer; the human's yes at the gate.

#### M2a-13. Remove the in-process path

- **Goal.** One minor release after M2a-12 (Q-1): the in-process transport, the stream seam
  (`InThreadBackend`, `McpStream`), the front's answer cache under `LADO_HOME`, the `lado
  loop` command (row 5: removed with the old path) and the CI dimension go.
- **Scope.** Remove the switch; stale tests rewritten or removed in the same PR
  (docs/testing.md, "When to add, merge or remove a test").
- **Users see.** Nothing (unless they set the switch: the CHANGELOG says it is gone).
- **CHANGELOG.** Yes if the variable was documented: `### Upgrade`.
- **Size / depends on.** M. M2a-12 plus one minor release.

#### M2a-14. Agent key rotation

- **Goal.** LADO's agent keys can be rotated, as M1-1 first planned and #9106 (S5) moved to
  M2a: a new key is made on demand, a key is kept while any running launch's token was
  signed by it, and retired after; today keys are never rotated (`agent_token.py`'s
  docstring, `_current_key` 138, `_make_key` 153).
- **Scope.** In: a way to make a new key current (a CLI command or a doctor action: the
  design proposes, the human chooses); new launches signed by it; a key retired only when
  no running launch uses it; the spec's refused mark (M2a-3c) never set by a rotation;
  a requirement added to the `agent-token` spec (rotation is in no spec yet). Out: rotation
  on a schedule (only on real need).
- **Where.** `agent_token.py`, `runtime.py` (the launches), `cli.py` or `doctor.py`.
- **Users see.** The new command or action, if the human takes one.
- **Tests.** Unit: a token of the old key verifies while its launch runs; a new launch
  gets the new key; the old key is retired after its last launch ends. Integration: a
  rotation under a running session changes no agent's status and fails no message.
- **Docs/spec.** `openspec/specs/agent-token` (a change); docs/design/agents.md (the
  token: "never rotated" changes); docs/cli.md if a command is added.
- **CHANGELOG.** Yes if users get a command: `### Added`.
- **Size / depends on.** S. M2a-3c (the refused mark); any time before M2a-13.

**Risks of M2a and how it limits them.** A server crash now stops every session's hooks:
the queue, the loud notice and the error journal make it visible, and the gate's test
proves nothing is lost. A crash in the middle of a tool call: the call's id is recorded
before its effect, so it is never made twice (M2a-7b). CI time grows: measured in M2a-5
before the flip (Q-3). The Unix socket path may be too long on macOS: decided in row 3
and Q-12 (always `/tmp/lado-<uid>/api-<h>.sock`, about 35 bytes whatever `LADO_HOME` and
`TMPDIR` are), tested with a long test home and a long `TMPDIR`. The spec's numbers are
estimates: measured in M2a-11b before the flip. Old agents across `lado update`: section
4.1.

### 3.3 M2b: the boundary

**Goal in plain words.** After M2a the agents ask the server for everything; M2b takes away
what they no longer need: LADO's folder path, the tmux socket, other sessions' secrets and
the shared git credential helper. It also puts the places where LADO starts agents and runs
git behind interfaces, so that a later runner can do them somewhere else.

**What the user sees.** Nothing, except: `lado doctor` warns when a project's GitHub or
GitLab token has broader rights than the project needs (M2b-9), with a link to making a
narrow one.

**What it protects against** (plan, section 4, column M2b): T1 partly (same uid, but no
paths and no other sessions' secrets handed to the agent); T2 closed for the API (not for
the same uid, which can still open `~/.lado` by path); T4 closed for the core (the rule
of plan 6.3 applies to the core's git); T11 a narrow token per project plus the doctor's
check.

**Entry conditions.** M2a-11 merged (every tool runs on the server). The flip M2a-12 is
not needed to start M2b's refactors, only for M2b-5 to M2b-8 (the agent-side readers and
the environment).

**Exit gate** (plan 7, M2b): **the CI cell "boundary"**: the agent cannot reach
`LADO_HOME`, the socket or others' secrets; the integration suite is green; no canaries
found (M2b-11).

#### M2b-1. The execution backend, the local one is tmux

- **Goal.** Every start, kill, liveness check, typed delivery and terminal of an agent goes
  through one interface, `ExecutionBackend`, whose local implementation calls today's
  `tmux` functions.
- **Scope.** In (A1, seam 4): the verbs `start_session_host`, `launch`, `alive`, `kill`,
  `kill_session`, `type_text`, `open_terminal`, `close_viewers`, `popup` (optional; a
  backend that has none says so), `attach_command`; a new module `execution.py`. The
  local backend calls `tmux.<fn>` by module attribute so that `tests/conftest.py`
  `fake_tmux` (494) keeps working unchanged. Out: a second backend (M2b-10).
- **Where in the code.** About 25 call sites (A1 C1, C2, C10): `runtime.py` 941, 1054,
  1342, 1440, 1527, 1747, 2495, 2534, 2802, 3065, 3085, 3170, 3248, 3266; `loop.py` 79;
  `cli.py` 2381 (`lado attach`); `terminal.py` (`open` 74, `open_login` 203,
  `close_viewers` 242); `runs.py` `_popup` 860; `logins.py` (`open_window` 345,
  `end_windows` 388); `uninstall.py` (pane pids); `server/feed.py` (the derived status).
  Line numbers are those of A1, rechecked for `runtime.py`; recheck the rest.
- **Users see.** Nothing.
- **Tests.** The whole suite unchanged. New: a grep-style test (like
  `tests/test_lazy_imports.py`) that no module but `execution.py`, `tmux.py` and
  `gui_session.py` imports `lado.tmux`. Today `mcp_server.py` (`tmux.TmuxError`),
  `agent_env.py` (`tmux.without_agent_vars`) and `providers/base.py` (`tmux.socket`, gone
  with M2b-8) import it too, for no agent verb: move those names or allow-list them.
- **Docs.** docs/design/modules.md; docs/design/agents.md.
- **CHANGELOG.** No. **Size / depends on.** M (mechanical). —

#### M2b-2. The git workspace, with the rule of plan 6.3

- **Goal.** All git the core runs on a session's repository goes through one interface,
  so that a runner can run it where the repository lives, and so that the rule "the
  trusted side never opens a repository directory the sandbox has written to" has one
  place to hold.
- **Scope.** In (A1, seam 5): the operations `branches`, `add_worktree`,
  `remove_worktree`, `delete_branch`, `restore`, `work_of`, `gone`, `tip`, `remote`,
  `exclude`/`include`, `session_worktrees`, plus the read-only fingerprint and the merge
  check; their results typed as data that is not trusted (no path from them is opened by
  the core). The local implementation is `runtime.git` (503) as today. **Name:** the
  module `git_workspace.py`, class `GitWorkspace`, because `server/models.py` already has
  a `Workspace` (316, the projects folder) and `projects.py` uses "workspace" for
  `LADO_REPOS`. Out: making the fingerprint asynchronous (only if E1 says the read-only
  fingerprint takes over 2 s: then a task of its own).
- **Where in the code.** `runtime.py` (1248-1371, 1629-1864, `session_worktrees` 3323,
  `exclude_worktrees` 3800, `remote` 518); `runs.py` (45-94, `_restore_worktree` 436,
  `_close` 918); `server/models.py` (work state); `fingerprint.py`; `hooks.py`.
- **Users see.** Nothing.
- **Tests.** `test_runtime.py`, `test_runs.py`, `test_closed_refusals.py`; integration
  `test_flow_runs.py`, `test_agents.py`. New: a grep-style test that `runtime.git(` is
  called only in `git_workspace.py`.
- **Docs.** docs/design/modules.md.
- **CHANGELOG.** No. **Size / depends on.** M. —

#### M2b-3. The launch bundle

- **Goal.** A provider's launch becomes `render` (pure: what files, variables and argv an
  agent needs, with `${LADO}` in place of the local interpreter) and `materialize` (write
  it at the place of execution). Locally `materialize` does what the launch does today,
  links included.
- **Scope.** Split by provider, one PR each:
  - **M2b-3a (M):** the types and `providers/base.py` (`launch_command` 513,
    `config_path` 709, `state_path` 730, `make_temp_dir` 782, `link_skills` 858,
    `hook_argv` 831, `mcp_server` 850, `lado_command` 658) and Claude Code
    (`providers/claude.py` 344-426; `edit_config` 747 is done at materialize time in the
    agent's own HOME).
  - **M2b-3b (M):** Codex (`providers/codex.py`, CODEX_HOME, `_settle_login` 672).
  - **M2b-3c (M):** OpenCode and Kilo (`opencode_family.py` 248-259, 372-380, the two JS
    plugins).
  Out: copying skills (only the remote materialize copies: M4-4); `env.json` without keys
  (M4b-3).
- **Users see.** Nothing.
- **Tests.** `test_providers.py`, `test_codex.py`, the per-provider launch tests;
  `make test-js`; smoke in CI (each real CLI parses its config). New: `render` is pure
  (no file written, no process started) for each provider.
- **CHANGELOG.** No. **Size / depends on.** 3 × M. —

#### M2b-4. Paths relative to the place of execution

- **Goal.** The paths the database keeps for agents and runs (`agents.cwd`,
  `runs.worktree`, `sessions.repo`) become handles of a place (a backend and a path in
  it). For the local backend the path is today's absolute path, so nothing changes.
- **Scope.** In: a `sessions.backend` column, default `local` (schema bump, a
  `MIGRATIONS` step, `previous_schema`); the core uses the handle where it crosses the
  backend (M2b-1, M2b-2, M2b-3). Out: any non-local value (M4).
- **Where.** `state.py`; `runtime.spawn_worker` (the worktree path, 1294); `runs.py` 88.
- **Users see.** Nothing.
- **Tests.** `tests/test_state.py` (migrations); the suite.
- **CHANGELOG.** No (a schema bump makes the release minor; the CHANGELOG's `### Upgrade`
  line about restarting sessions is the release's, not this task's).
- **Size / depends on.** S. M2b-1, M2b-2.

#### M2b-5. Agent-side files out of `LADO_HOME`

- **Goal.** Nothing an agent's processes write or read lives under a path they find from
  `LADO_HOME`: `hooks.log` and the error journal go to the server through the API
  (`telemetry.record` from hooks and `lado mcp`; the client's errors already reach the
  journal through the API from M2a-2); where `hooks.log` lives for a client without
  `LADO_HOME` is decided here (carried from M1, S11's build report); the read-only baseline
  (`hooks._baseline_path` 99) moves to the agent's own state folder, whose path the launch
  gives; the `lado.db` existence check in `hooks.main` (341) becomes the server's answer.
  The MCP answer cache no longer moves (after M1): the server mode keeps none (M2a-7a)
  and the in-process cache goes with M2a-13.
- **Where.** `hooks.py`, `mcp_stdio.py`, `telemetry.py`, `agent_api.py`.
- **Users see.** Nothing (`lado log` and the error journal show the same).
- **Tests.** `test_error_journal.py`, `test_mcp_stdio.py`, `test_read_only_hooks.py`;
  integration `test_telemetry_processes.py`.
- **CHANGELOG.** No. **Size / depends on.** M. M2a-12.

#### M2b-6. The git credential helper through the Agent API

- **Goal.** Today the helper command in the agent's git config is LADO's Python with
  `lado.git_credential --home <LADO_HOME> --server <id>`, and it reads
  `<LADO_HOME>/git-servers/<id>/token` (git_credential.py 30, 50; git_servers.py 837,
  844): any agent can run it for any saved server (A1 2.4). After: the helper asks the
  Agent API with the agent's token, and the server answers only for the servers this
  session may use (Q-7).
- **Scope.** In: the helper's new form (no `--home`, no file read); glab's
  `valueFromCommand` (`glab_command` 969) the same; the certificate path
  (`sslCAInfo`, git_servers.py 880) given by the launch, not under `LADO_HOME`. Out:
  `GH_TOKEN` in the environment (stays until M4b-6 replaces PRs by a tool).
- **Users see.** Nothing (agents push and pull as before).
- **Tests.** `test_git_credential.py`; integration `test_git_server_access.py`,
  `test_git_server_certificate.py`, `test_git_server_host_tool.py`; live (the push to a
  saved server, docs/testing.md layer 6) on the next RC. Negative: an agent of session A
  asking for a server not allowed to A gets nothing.
- **CHANGELOG.** No. **Size / depends on.** M. M2a-12.

#### M2b-7. `lado login-wait` through the Agent API

- **Goal.** The agent's own window waiting for a login (login_wait.py `main` 69) stops
  reading secret folders and writing `lado.db`: it asks the server "may I start" and
  blocks.
- **Where.** `login_wait.py` (`layers` 48, `main` 69), `logins.py`, `agent_api.py`.
- **Users see.** Nothing.
- **Tests.** `test_login_wait.py`; integration `test_provider_logins.py`.
- **CHANGELOG.** No. **Size / depends on.** S. M2a-12.

#### M2b-8. The agent's environment without LADO's variables

- **Goal.** `providers.agent_env` (base.py 686) stops giving agents `LADO_HOME`,
  `LADO_TMUX_SOCKET`, `LADO_ENV_DIR`, `LADO_REPOS` (A1 2.7). They get the token, the API
  address, their own state folder's path and the session/agent names.
- **Scope.** In: the variables; every remaining reader found by a test that runs the
  integration suite with them unset. Out: the window's `env.json` (it is this agent's
  own launch file: it stays, read and deleted by `agent_env.main` 640).
- **Users see.** Nothing. An agent's shell no longer finds `$LADO_HOME` (documented in
  docs/design/agents.md).
- **Switch / rollback.** Revert; this task is small and comes last.
- **Tests.** Unit `test_providers.py` (the env's names); the whole integration suite.
- **CHANGELOG.** No. **Size / depends on.** S. M2b-5, M2b-6, M2b-7.

#### M2b-9. Secrets per session and a narrow `gh`/`glab` token

- **Goal.** An agent gets only its session's secrets: its project's secrets, LADO's
  secrets for its CLI's login, and the git servers its session may use (Q-7). `lado
  doctor` checks each project's GitHub/GitLab token for rights broader than needed
  (plan 6.3, T11).
- **Scope.** In: `runtime.agent_layers` (3508) and `_ours` (3569) filtered per session;
  a per-project token on the Git servers page (or the project's settings) used before the
  server's one; the doctor's check where the server reports a token's scopes (GitHub
  classic tokens report scopes in a response header; for fine-grained tokens and GitLab,
  find what the APIs tell before promising a check: not verified here). Out: PRs through
  the API (M4b-6).
- **Users see.** A project can have its own narrow token; `lado doctor` warns about broad
  ones. Docs: docs/git-servers.md.
- **Tests.** Unit; integration canaries (`test_project_secrets_canary.py`): an agent of
  project A finds no secret of project B.
- **CHANGELOG.** Yes, `### New`: "**A narrow token per project.** …"; `### Improved` for
  the doctor's check.
- **Size / depends on.** M (split UI from core if the page changes). M2b-6.

#### M2b-10. A second backend in the tests and a contract test

- **Goal.** A test-only execution backend that runs agents where `LADO_HOME` and the tmux
  socket do not exist: a plain container (the M1 prototype's form) on Linux CI. A contract
  test runs the same cases against the local backend and this one.
- **Scope.** In: the backend under `tests/` (not shipped); the contract test (start, alive,
  type, kill, terminal bytes, git workspace operations). Out: any user-facing runner.
- **Users see.** Nothing.
- **Tests.** The contract test; marker `container` (needs Docker, like layer 7).
- **Docs.** docs/testing.md.
- **CHANGELOG.** No. **Size / depends on.** M. M2b-1, M2b-2, M2b-3.

#### M2b-11. The CI cell "boundary"

- **Goal.** The gate's proof. A CI job runs the integration suite's agents in the second
  backend, with canaries: a unique value in a file in `LADO_HOME`, in another session's
  secret, in another project's secret and in the tmux socket's path; the agents' fake
  steps try to read each (also in `ps` output and `/proc/*/cmdline`, which E10 found
  readable across uids), and the job fails if any is found in an agent's output, an
  artifact or a commit.
- **Scope.** In: the job in `.github/workflows/ci.yml`, a member of `ci-ok`; the fake
  agent's probing steps (`tests/integration/fake_agent.py`). Out: a same-uid native
  check, which cannot pass by design (T2's "not for the same uid").
- **Users see.** Nothing.
- **Docs.** docs/testing.md; plan, M2b row status.
- **CHANGELOG.** No. **Size / depends on.** M. M2b-8, M2b-10.

#### M2b-12. No secrets in command lines or in tmux's `-e`

- **Goal.** E10: an agent sees the command lines of LADO's processes in `ps`, even as
  another uid. No secret may be in an argv of LADO's or in the variables LADO gives tmux
  with `-e` (`tmux.popup_command` 317, the popups only).
- **Scope.** In: a review of every `subprocess` and tmux call that carries a value from a
  secret layer; values moved to files or the environment of the started process; a test
  that fails when a canary secret appears in an argv. Out: the agent's own processes.
- **Where.** `tmux.py` (`popup_command`), `runs.py` `_popup`, `logins.py`,
  `git_servers.py`, `mcp_exec.py`.
- **Users see.** Nothing.
- **Tests.** Unit: the canary is in no argv LADO builds (the recorder of `fake_tmux`);
  integration: `ps` of a running session shows no canary.
- **CHANGELOG.** No. **Size / depends on.** S. —

**Risks of M2b and how it limits them.** The refactors touch many call sites: each is
mechanical and protected by the unchanged suite plus a grep test. Something still reads
`LADO_HOME` from the agent's side: M2b-8 runs the suite with the variable unset, M2b-11
proves it in a container. A same-uid agent can still open `~/.lado` by path: the plan
accepts this for M2b; M3's uid and M4's runner close it.

### 3.4 M3: survive restarts, observe the network, a separate uid

**Goal in plain words.** Before sessions run in a separate container that may restart, LADO
must lose nothing when an agent's process dies: the conversation continues, and the work
not yet committed is kept. M3 also adds a network proxy that only watches (it shows which
hosts the agents reach, so that the later allowlist is known) and, if the experiment E10
says it works, runs agents as a separate user in the Docker image.

**What the user sees.** Opt-in features: per project, "send the agents' network through
LADO's proxy and show where they go" (M3-3); in the session's view, which CLI continues its
conversation after a restart and which starts over (M3-1). Nothing changes by default.

**What it protects against.** T3 is observed, not closed (plan, the M4 column says
"open (the proxy observes, but is never an open proxy)"). With the uid step (M3-5): T1 and
T2 for the image, as the agents' user cannot read `~/.lado`.

**Entry conditions.** M2b's gate. E12 for M3-1's labels. M3-5 strictly after M2a-12 and
M2b-5: E10 showed that hooks and `lado mcp` running as another uid fail on `lado.db`
("attempt to write a readonly database"), which breaks the statuses and the tools.

**Exit gate** (plan 7, M3): a restart mid-turn loses nothing.

#### M3-1. Conversations continue after a restart

- **Goal.** When an agent's process is restarted (a crash, `lado stop`/`start`, later a
  runner restart), each CLI continues its conversation where it can; where it cannot, the
  UI says loudly "the conversation starts over" (plan E12).
- **Scope.** In: per provider, the CLI's own way to continue a conversation, kept in the
  agent's state folder; what LADO does today on resume (docs/design/agents.md describes
  the resume of an agent; check what each provider's resume continues before coding);
  the label. Out: a runner restart (M4).
- **Where.** `providers/*`, `runtime.resume_at_start` (3187), the UI's agent card.
- **Users see.** The label, for CLIs that cannot continue.
- **Tests.** Integration with the fake agent (a restart mid-turn); live per provider on
  the next RC.
- **CHANGELOG.** Yes if behaviour changes for some CLI: `### Improved`.
- **Size / depends on.** M per provider group; E12.

#### M3-2. Work snapshots

- **Goal.** Inside the place where the agent works, a service commit of its working tree
  (uncommitted and new files) is made periodically under `refs/lado/wip/<agent>`, without
  touching the agent's index; the panel takes it by fetch into a bare repository (plan
  6.3, P5).
- **Scope.** In: the snapshot with a temporary index (`GIT_INDEX_FILE` to a temp file,
  `git add -A`, `write-tree`, `commit-tree`, `update-ref`), run through the git workspace
  (M2b-2) at the place of execution; the fetch into `LADO_HOME/snapshots/<session>.git`
  with `fetch.fsckObjects`, no submodules, no checkout, a size quota; the period and quota
  as settings; a restore operation for a stopped agent (used by M4-11). Out: the UI for
  restoring (M4-11).
- **Users see.** Nothing until restore exists (a hidden ref in the repository; check it
  is excluded from pushes: refs outside `refs/heads` are not pushed by default).
- **Tests.** Unit: the agent's index is unchanged; a quota breach is refused. Integration:
  an agent killed mid-turn with uncommitted files; the snapshot has them.
- **Docs.** docs/design/agents.md or a new section in docs/design/agent-api.md.
- **CHANGELOG.** No (internal until restore exists). **Size / depends on.** M. M2b-2.

#### M3-3. The proxy in observe mode

- **Goal.** A proxy that agents' HTTPS goes through, opt-in per project, which records the
  hosts reached and never acts as an open proxy (E3).
- **Scope.** In: a new module (e.g. `egress_proxy.py`) implementing E3's strict proxy:
  CONNECT only; strict head parsing (CRLF only, no control bytes, no obs-fold, 4 KiB a
  line, 50 headers, 16 KiB in all, 10 s for the head); the target `name:port`, a DNS name
  only, no IP literals in any notation; a port list; the name resolved, **all** resolved
  addresses global (no private, loopback, link-local, metadata), and the connection made
  to the checked address; per-client connection limits. "Observe" means the allowlist is
  not enforced: every allowed-by-address host passes and is recorded, as "would be
  refused" where it is not on the project's future list. The agents get `HTTPS_PROXY`
  and the CLIs' own proxy settings (check each CLI honours them). E3's probe table
  becomes the proxy's regression suite. Out: enforcing (M4b-1); kernel owner rules (M3-4).
- **Where.** New module; `runtime._command` (env); the project's settings (UI and
  `lado project set`).
- **Users see.** A per-project setting and a list of hosts the agents reached.
- **Switch / rollback.** The setting, off by default.
- **Tests.** Unit: E3's table (each row a case). Integration: a fake agent through the
  proxy to a local fake endpoint is refused (a loopback address) and to a test name that
  resolves to a global address passes (needs a resolver stub). Smoke: each real CLI starts
  with the proxy set.
- **Docs.** docs/design/agents.md; a user doc section in docs/install.md or a new page.
- **CHANGELOG.** Yes, `### New`.
- **Size / depends on.** L → split: M3-3a the proxy and its suite (M), M3-3b the wiring
  and setting (M), M3-3c the UI list (S). M2b-8.

#### M3-4. The proxy under its own uid with owner rules

- **Goal.** The plan asks the proxy to run "from day one under its own uid, with owner
  rules" (`iptables -m owner` OUTPUT rules on the proxy's uid: no private, loopback,
  link-local except Docker's DNS, E3). This needs root or `NET_ADMIN` where the proxy
  runs.
- **Scope.** In: in LADO's Docker image, where the container is given `NET_ADMIN` (an
  opt-in compose line), the entrypoint starts the proxy as its own user and installs the
  rules; `lado doctor` says whether the rules are in place. Out: native installs (no root;
  see Q-4).
- **Where.** `docker/Dockerfile`, `docker/entrypoint.sh`, `docker/compose.yaml`,
  `doctor.py`.
- **Users see.** In the image, with the opt-in: the doctor line.
- **Tests.** Container (layer 7): the proxy's user cannot reach a private address even
  with an open request.
- **CHANGELOG.** Yes, `### Docker image`. **Size / depends on.** M. M3-3a.

#### M3-5. A separate uid for the agents in the Docker image (E10 passed with conditions)

- **Goal.** In LADO's Docker image, the agents' process tree runs as a second user that
  cannot read `LADO_HOME`, LADO's tmux socket or other sessions' folders, while the
  bind-mounted repositories stay writable for both it and the human (E10's layout A: LADO
  stays the uid of the workspace's owner, the agents get their own).
- **Scope.** Split in three:
  - **M3-5a (S): the agent's own HOME.** A `700` home per agent user with the CLIs'
    configs in it; `CLAUDE_CONFIG_DIR` and `NPM_CONFIG_PREFIX` (Dockerfile 221, 227, today
    in LADO's home) overridden for the agent; the CLIs' logins moved there or passed as
    variables, as LADO's secrets already are (with real logins: E4). Codex needs a
    writable HOME or an existing `CODEX_HOME`.
  - **M3-5b (M): starting as the agent and its tmux.** A narrow helper in the image
    (setuid root, `root:lado 4750`, it can only become the agent's user, with a check that
    root cannot be regained) or a sudo rule limited to that user; `setpriv` and `runuser`
    do not work without capabilities (E10). The agent's tmux server belongs to the agent;
    LADO joins it with `server-access -a lado` (tmux ≥ 3.3; the image has 3.3a). The local
    backend's `launch` (M2b-1) uses it. In the runner (M4, M5) the runtime sets the uid
    (`docker exec -u`, `runsc exec --user`), no helper. Note: the helper brings back a
    setuid-root path the entrypoint removes today; the threat model says so.
  - **M3-5c (S): bind-mounted repositories.** ACLs on the workspace for the agents' uid
    (`setfacl` with default entries, so the host's later files are covered too): set by
    `install.sh` and by `lado doctor --fix`, checked by `lado doctor`. A shared group is not
    enough (the host's new files with umask 022). `safe.directory '*'` stays in the image
    for layout A. **Open item:** Docker Desktop's bind mounts on macOS and Windows
    (virtiofs) were not checked; the host's ACLs may not get through. Check it before
    offering the step there; until then the step is for a Linux host's Docker only.
  - Out: native Linux and macOS (Q-5); `codex sandbox` under runc. It needs user
    namespaces, which Docker's default seccomp refuses; opening them weakens the
    container, so in this step codex runs without its own sandbox (labelled), and the
    sandbox comes with runsc (M5).
- **Where.** `docker/` (Dockerfile, entrypoint, install.sh), `execution.py` (the local
  backend's launch), `tmux.py`, `providers/codex.py`, `providers/claude.py`, `doctor.py`.
- **Users see.** In the image, with the setting on: the session's protection level
  "separate user" (M4-8 or a first version of it here), the label that Codex's own sandbox
  is off, a doctor line about the ACLs.
- **Switch / rollback.** An image setting, off by default until the human decides.
- **Tests.** Container: an agent cannot list `~/.lado` or copy `lado.db`, nor reach LADO's
  tmux socket or processes; the four CLIs start; a commit by the agent and by the host in a
  bind-mounted repository both ways, also for a file the host made later; LADO's own
  `git worktree add` works. E10's table as the regression suite.
- **CHANGELOG.** Yes, `### Docker image`. **Size / depends on.** M in all (3 tasks).
  M1-10, M2a-12, M2b-5, M2b-8.

**Risks of M3 and how it limits them.** A proxy is a new attack surface: E3's table is its
regression suite, and it is opt-in. A CLI may ignore `HTTPS_PROXY`: the smoke layer checks
each. Snapshots may grow the repository: a quota, a bare repository outside the user's.

### 3.5 M4: the runner

**Goal in plain words.** A session can run in a separate container, the runner, instead of
on the machine where LADO's panel runs. First without a sandbox (the runner itself is the
boundary between the sessions and the host); then, on a Linux machine with Docker, one
container per session (runc mode). The panel keeps the database and the UI; the runner
starts agents, holds their terminals and talks to the panel over one channel.

**What the user sees.** A per-project choice "where sessions run": on this machine (the
default, as today), in a runner, in a runner with a container per session (Linux with
Docker only). The session shows its protection level (plan, section 4: "The UI shows each
session's protection level"). With a bind-mounted folder the label says "sessions are
isolated from each other, your folder is not" (Q3). In runc mode the UI says that Codex's
own sandbox is off and the container takes its place (Q2 amended).

**What it protects against** (column M4): T1 closed with secrets per session; T2 closed;
T6 closed (Docker's limits under runc, E9, E14); T3 still open (the proxy observes); T5
open; T9 appears (a compromised runner has all its sessions).

**Entry conditions.** M3's gate (snapshots and continued conversations are needed for
"across a runner restart"). Q1 decided finally (the runner connects to the panel). E1
for the storage default (M4-6); E7 for where runc mode is offered; E8 for limits (Q-6).
The reconciliation rules written (M4-3a, the plan's open item of M4).

**Exit gate** (plan 7, M4): a LADO session reaches merge in a runner, also across a runner
restart.

#### M4-1. Two images: `lado` (the panel) and `runner`

- **Goal.** The image splits: the panel (UI, server, database) and the runner (agent CLIs,
  tmux, git, the gateway). `safe.directory '*'` is removed from the panel's image
  (Dockerfile 148; plan 6.3). The runner image keeps it while the agents' user is not the
  owner of a bind-mounted repository (E10's layout A). The runner image's entrypoint needs no sudo or setuid: the
  runtime sets the uid from outside (E10: today's image exits under runsc at the
  entrypoint's sudo step, and works with `no-new-privileges` only by skipping it).
- **Scope.** In: two Dockerfile targets or files; the release workflow builds and pushes
  both (openspec `image-release`); `make docker` builds both; compose runs the panel
  alone for today's users (the runner is not needed until a project chooses it). Out: the
  runner's program (M4-2).
- **Where.** `docker/`, `.github/workflows/release.yml`, `Makefile`, `scripts/`.
- **Users see.** Nothing for today's compose users (same command, same service); a second
  image on the registry.
- **Tests.** Container tests on both images; `tests/test_docker.py`.
- **Docs.** docs/install.md; docs/release.md (4.5, 8: the images).
- **CHANGELOG.** Yes, `### Docker image`, only when users can see a difference.
- **Size / depends on.** M. —

#### M4-2. The runner program and the runner → panel channel

- **Goal.** `lado runner` runs in the runner image, connects **out** to the panel (Q1),
  registers with a token, authenticates both ways, checks the protocol version, and keeps
  a heartbeat.
- **Scope.** In: the channel (over the Docker network locally, D1; a WebSocket or HTTP
  long-poll from the runner, decided in this task's design note); registration tokens
  made in the panel (a `runners` table: schema bump); the version handshake; a buffer in
  the runner for when the panel is away. Out: TLS and a network-reachable panel (M5a).
- **Where.** New modules (`runner.py` and a panel-side `server/runners.py`); `cli.py`.
- **Users see.** Nothing until a project chooses a runner.
- **Tests.** Unit: the handshake, a wrong token, a wrong version. Integration: a runner
  process against a panel on one machine (no Docker needed for the protocol).
- **Docs.** docs/design/agent-api.md (or a new docs/design/runner.md); openspec spec of
  the channel.
- **CHANGELOG.** No. **Size / depends on.** L → split: M4-2a the protocol and spec (M),
  M4-2b the runner side (M), M4-2c the panel side and the table (M). M2b.

#### M4-3. Lease, two epochs, the buffer, reconciliation (plan 6.2)

- **Goal.** A session is bound to a runner by a lease; when the lease is lost its agents
  are `runner_lost` and wait; the runner's epoch and the session's epoch fence old work;
  after the panel is restored from a backup, the runner is the truth about live agents and
  the panel about the human's decisions.
- **Scope.** **M4-3a (S, docs):** the reconciliation rules in detail, each with its test,
  in the channel's spec: the plan's open item of M4; the human approves it. **M4-3b (M):**
  the lease, the epochs (columns: schema bump), `runner_lost` as an agent status (UI
  label), at-least-once delivery with processing once (event ids from M2a-3a).
  **M4-3c (M):** reconciliation, a test per rule; events for agents the panel does not
  know are shown to the human, not applied.
- **Where.** `state.py`, `runtime.py`, `server/runners.py`, the UI's agent status.
- **Users see.** A "runner lost" status when it happens.
- **Tests.** Integration: kill the runner, restart it with a higher epoch, the lower
  epoch's agents are stopped; restore the panel from a copy, the runner's unknown events
  are shown and not applied.
- **CHANGELOG.** No until users can choose a runner (M4-9). **Depends on.** M4-2.

#### M4-4. The runner backend

- **Goal.** The second real implementation of the execution backend (M2b-1), the git
  workspace (M2b-2) and the launch bundle's materialize (M2b-3), driven over the channel.
  In the runner a gateway serves the Agent API to its agents on its own port and forwards
  to the panel with the buffer (plan 6.1, E3: only the gateway's and the proxy's ports
  open from `veth+`, nothing on `0.0.0.0`/`[::]`, the gateway answers each sandbox only by
  its own veth address; that last part applies from M4-7).
- **Scope.** In: the backend; the gateway; skills copied in, not linked; `${LADO}`
  resolved to the runner's client; the contract test of M2b-10 run against it. Out:
  sandboxes (M4-7).
- **Users see.** Nothing until M4-9.
- **Tests.** The contract test; container: a session of the fake agent in a runner
  reaches merge.
- **CHANGELOG.** No. **Size / depends on.** L → split per interface (3 × M). M4-2, M4-3b.

#### M4-5. The terminal and `lado attach` through the runner

- **Goal.** The UI's terminal of an agent in a runner is a byte stream relayed by the
  runner; the browser's protocol does not change (resize, input, end detection, view and
  control modes, the 44xx/45xx close codes; A1 4.7). `lado attach` relays or prints the
  command to use.
- **Where.** `terminal.py`, `server/terminals.py`, `cli.py` (2381), the runner.
- **Users see.** The same terminal.
- **Tests.** Integration `test_agent_terminal*.py` against the runner backend; UI e2e one
  case through a runner.
- **CHANGELOG.** No. **Size / depends on.** M. M4-4.

#### M4-6. Where the repository lives: bind first, then volume plus git

- **Goal.** Q3: per project, **bind** (the user's folder mounted into the runner,
  labelled honestly) first; then **volume plus git** (the runner clones into its volume,
  results leave by push or fetch through the workspace).
- **Scope.** M4-6a (M): bind, with the label. M4-6b (M): the volume, the clone, the way
  results come back, the "merged" check on fetched objects (plan 6.3). The default between
  them after E1 (Q3).
- **Users see.** The per-project choice and its label.
- **Tests.** Container: both modes reach merge; in bind mode the label is shown (UI e2e).
- **CHANGELOG.** Yes with M4-9. **Depends on.** M4-4; E1 for the default.

#### M4-7. The sandbox provider and runc mode on a Linux host

- **Goal.** A "sandbox provider" interface with the first provider: on a Linux host with
  Docker, a container per session of the host's Docker (`--runtime=runc`), in network
  scheme B, with the `INPUT`/`ip6tables` REJECT rules from the session bridges installed
  by the launching component at its start and checked by `lado doctor` (E9, E14).
- **Scope.** In (E9, E14): a bridge network per session, the proxy in its own network,
  `DOCKER-USER` rules over the pool (replies in, new connections in refused, out only to
  the proxy); `--dns 192.0.2.1 --cap-drop NET_RAW --tmpfs /sys/devices/virtual/dmi:ro`;
  Docker's memory and CPU limits per session container; the launching component holds
  `docker.sock` (root on the host), so it exposes a narrow API (start, stop, exec, logs of
  LADO's session containers only) and is a trusted part of the host; offered only where
  E7 says it works (`lado doctor` says why not elsewhere: Docker Desktop, SELinux,
  rootless, as E7 finds). Out: runsc (M5a, M5b); Docker Desktop (no runc step there, Q2
  amended).
- **Where.** New modules (`sandbox.py`, a launcher); `doctor.py`.
- **Users see.** On Linux with Docker: the choice "a container per session"; the label
  that Codex's own sandbox is off in this mode.
- **Tests.** Container (Linux CI): E9's isolation table as a regression suite (processes,
  files, the other session, the host's services, metadata, IPv6, DNS, the internet
  directly); the limits (a memory hog is killed). Negative: a session container reaches
  neither the host's port 22 nor the other session.
- **CHANGELOG.** Yes with M4-9.
- **Size / depends on.** L → split: M4-7a the interface and the launcher's narrow API
  (M), M4-7b the network scheme and rules with doctor (M), M4-7c limits and the
  regression suite (M). M4-4; E7.

#### M4-8. The protection level in the UI

- **Goal.** Each session shows its protection level: "as today", "API boundary",
  "separate user", "runner", "container per session", later "gVisor"; bind mode adds
  "the host is not protected from the agent's code" (plan, section 4).
- **Where.** `web/`, `server/models.py`; docs/design/ui.md first (a mockup if the human
  wants one).
- **Tests.** vitest; one UI e2e.
- **CHANGELOG.** Yes with M4-9. **Size / depends on.** M. M4-6a.

#### M4-9. The per-project choice "where sessions run"

- **Goal.** The explicit setting that exposes M4 to users: per project, in Settings and
  `lado project set`, default "this machine". A choice that cannot work here (no Docker,
  Docker Desktop for runc) is refused loudly with the reason.
- **Users see.** The setting.
- **Tests.** Unit and integration; UI e2e for the setting.
- **CHANGELOG.** Yes, `### New`: "**Run a project's sessions in a separate container.**
  …".
- **Size / depends on.** M. M4-4 to M4-8.

#### M4-10. `lado update` with runners

- **Goal.** `lado update` updates the runner image too; a panel update does not kill the
  sessions in a runner (plan 6.2); the protocol's version check refuses a runner too old
  or too new loudly.
- **Where.** `self_update.py`, `update.py`, the runner.
- **Tests.** Integration `test_update_process.py` with a runner; container.
- **CHANGELOG.** Yes, `### Upgrade` if the user must act. **Size / depends on.** M. M4-2.

#### M4-11. Raise a session from a snapshot on another runner

- **Goal.** The manual operation of plan 6.2: after a runner is lost, the human raises the
  session from its last snapshot (M3-2) on another runner; the session's epoch goes up.
- **Users see.** An action on a session whose runner is lost.
- **Tests.** Integration: a lost runner, the raise, the work of the snapshot is there.
- **CHANGELOG.** Yes with M4-9 or after. **Size / depends on.** M. M3-2, M4-3c.

**Risks of M4 and how it limits them.** The runner is a big new part: everything goes
through interfaces with a contract test, and the setting is off by default. The launching
component is root on the host: a narrow API and the docs say plainly it is trusted. Docker
updates or a dockerd restart kill containers without a restart policy (E14): the runner's
containers get one, and the lease rules handle a lost runner.

### 3.6 M4b: closing the network and the keys (shared by both tracks)

**Goal in plain words.** In a runner the agents can still send data anywhere on the
internet and still hold real keys. M4b closes that: the proxy lets through only the hosts
on the project's list; API keys and git tokens stay outside the sandbox and are added on
the way out; opening a pull request becomes a LADO tool, so the agent holds no GitHub
token; each session logs in to its CLI on its own.

**What the user sees.** With a runner chosen: a project's list of allowed hosts (prefilled
from what M3-3 observed); a question in the session when an agent needs a host not on the
list ("allow api.example.com for this project?"); logins per session instead of one for
all. Nothing for projects that run on this machine.

**What it protects against** (column M4b): T3 closed outside the allowlist (the strict
proxy of E3); T6 with per-sandbox connection limits on the shared proxy; T11 closed (PR/MR
through the Agent API); T10 decided (its open item).

**Entry conditions.** M4's gate; E4 for M4b-7.

**Exit gate** (plan 7, M4b): rows T3 and T11 closed by tests; two Codex sessions in
parallel.

#### M4b-1. The strict proxy enforces the allowlist

- **Goal.** M3-3's proxy in enforce mode inside the runner: outside the list, refused;
  owner rules on its uid; `ip6tables` REJECT from `veth+` (else IPv6 link-local reaches the
  runner's services, E3); per-sandbox connection limits (E3: one client took all 256
  slots).
- **Where.** The proxy module; the runner's start script.
- **Users see.** Refusals, shown in the session (M4b-2).
- **Tests.** Container: E3's full table inside the runner, as uid 1000 and root in the
  sandbox; the runner's rules unchanged after the probes; the T3 row's test.
- **CHANGELOG.** Yes with M4b-2. **Size / depends on.** M. M4, M3-3a.

#### M4b-2. "A host outside the list is needed"

- **Goal.** A refused host becomes a question to the human, not a silent failure: the
  proxy records it, LADO asks the human in the session (as `ask_human` does) with the host
  and the agent, and on yes adds it to the project's list.
- **Scope.** Whether the agent asks through a new MCP tool or LADO asks on the proxy's
  record: decided in the task's design note (a new MCP tool is a minor release).
- **Users see.** The question; the list in the project's settings.
- **Tests.** Integration with the fake agent and the proxy; UI e2e of the question.
- **CHANGELOG.** Yes, `### New`. **Size / depends on.** M. M4b-1.

#### M4b-3. API keys injected through each CLI's base URL

- **Goal.** The sandbox gets a placeholder key and the proxy's base URL; the runner's
  proxy adds the real key on the way to the model provider (A1 N4). `env.json` stops
  carrying keys for runner sessions.
- **Scope.** Per provider (one PR each where the CLI's setting differs): Claude Code's
  base URL setting, Codex's, OpenCode's and Kilo's provider config; model servers of
  `model_settings.py` the same. Subscription logins are not keys: M4b-7.
- **Users see.** Nothing (agents work as before).
- **Tests.** Smoke per CLI against the fake endpoint (it sees the real key, the sandbox's
  environment has only the placeholder); the canary test for keys.
- **CHANGELOG.** No (unless the UI says it). **Size / depends on.** 2-4 × M. M4b-1.

#### M4b-4. The git relay

- **Goal.** Push and fetch from the sandbox go through a relay that injects the token and
  checks branches (only the session's branches may be pushed); the credential helper of
  M2b-6 is no longer needed in the sandbox.
- **Tests.** Container: a push to an allowed branch passes, to `main` or another session's
  branch is refused; live on the next RC (the push to a saved server).
- **CHANGELOG.** No (unless branch rules are visible). **Size / depends on.** M. M4b-1.

#### M4b-5. The agent's configuration from the repository (T10)

- **Goal.** Decide, then do: what LADO does with `.claude/settings.json` hooks, `.mcp.json`
  and the like in the session's repository, which can override LADO's hooks. The plan
  leaves this an open item of M4b; the decision goes to the human first (a design note
  with options: refuse to start, ignore with a loud notice, allow per project).
- **CHANGELOG.** Yes if behaviour changes. **Size / depends on.** S (decision) + M. —

#### M4b-6. "Open a PR/MR" as an Agent API tool

- **Goal.** Agents open pull and merge requests through a LADO tool; the CLI's
  environment gets no `GH_TOKEN`/`GH_ENTERPRISE_TOKEN` (git_servers.py `gh_variables`
  928) and no glab token in runner sessions (T11).
- **Scope.** A new MCP tool (minor release). Kits that run `gh pr create` (e.g. the sdlc
  kit) must switch: Q-8.
- **Tests.** Integration with the fake git server; the T11 row's test (the sandbox has no
  token and `gh` fails).
- **CHANGELOG.** Yes, `### New` and `### For integrators` (`MCP:`). **Size / depends
  on.** M. M4b-4.

#### M4b-7. Logins per sandbox

- **Goal.** Each session in a runner has its own CLI login: the login window runs in the
  session's sandbox (A1 N1, N14), with no shared `auth.json` link (codex.py 672) and no
  shared `~/.claude.json` edits.
- **Scope.** Size L, the UI designed ahead (plan 7, M4b): **M4b-7a (S):** the UI design
  and mockup approved by the human; **M4b-7b (M):** Codex device login per session;
  **M4b-7c (M):** Claude (setup-token or a pasted code; one subscription in two sandboxes
  over a refresh, as E4 finds); **M4b-7d (M):** OpenCode and Kilo (check whether their
  OAuth uses a localhost callback, which the terminal relay cannot carry: A1 4.6).
- **Tests.** Integration `test_provider_logins.py` against the runner backend; the gate's
  "two Codex sessions in parallel" as a live test; the human by hand with real
  subscriptions.
- **CHANGELOG.** Yes, `### New`. **Depends on.** E4; M4.

**Risks of M4b and how it limits them.** The allowlist can break agents that need hosts
nobody listed: M3-3 prefills it from what was observed, M4b-2 asks instead of failing
silently. Kits that use `gh` break when the token goes: Q-8, and a loud refusal from the
kit's checks.

### 3.7 M5a: cloud (epic level)

- **Goal.** LADO runs on an own server: the panel protected for the network, the runner
  beside it over the Docker network (D1), sessions in gVisor as the host's runtime (E14).
- **Scope, in the plan's order.** 1) panel protection: TLS, a login instead of a token in
  the URL, limits on the terminal's WebSocket, a backup of `lado.db`; 2) panel and runner
  on one server with compose, runsc as the host's Docker runtime (E14's one installer step:
  download and check sha512, unpack to `/usr/local/bin`, `runsc install`, restart dockerd;
  containers without a restart policy die), network scheme B and the host's rules as in
  M4-7 (under runsc AppArmor does not apply to its processes: the protection is gVisor);
  Docker's DNS does not work under runsc, so the proxy is reached by IP; 3) k8s with an
  external sandbox provider (a pod with a RuntimeClass per session); 4) the hybrid, by a
  separate decision (E11 first; a reverse SSH tunnel would revisit 0.48.0's "no ssh in the
  container").
- **Dependencies.** M4b; E5 (the runsc release to pin); E11 for step 4.
- **Exit gate.** Dogfooding LADO on the server, an 8-hour run.
- **Open questions.** The login method for the panel; where backups go; the
  server's installer (a new install kind for docs/install.md); one runner per owner (T9).
- **Rough tasks.** TLS and login (2-3 M); WebSocket limits (S); `lado.db` backup and
  restore with the reconciliation of M4-3c (M); the compose bundle for a server (M); the
  runsc installer step and `lado doctor` (M); the runsc sandbox provider (M); k8s provider
  (L, split later); the hybrid (decision first).

### 3.8 M5b: local gVisor (epic level)

- **Goal.** runsc on the user's own machine through the nested runner (Docker Desktop on
  macOS and Windows; Linux), then, by the human's decision at the gate, isolation by
  default.
- **Scope.** runsc in the runner image, updated through `lado update`; the nested
  runner's profile R-uid or R+net (Q5, after E1, E2, E7, E8); a narrow seccomp profile
  with a loud fallback; the image's entrypoint without the sudo step (E10); AppArmor (`lado-runner-lite` with `userns,`, E15) installed by the
  installer; `lado doctor`; cleaning device nodes; the integration suite inside the runner
  in CI (runc and runsc); then isolation by default.
- **Dependencies.** M4b; E1, E2, E5, E6, E7, E8, E12, E13 closed; Q5.
- **Exit gate.** E1-E15 closed, an 8-hour run, a release cycle of dogfooding.
- **Open questions.** Q5; what the default flip looks like for an existing user (a
  migration of running sessions, a one-time notice); E13's Docker Sandboxes as an
  external provider; Windows path from PowerShell (E6).
- **Rough tasks.** the runsc runner image (M); R-uid profile and AppArmor in the
  installer (M each, per platform); seccomp profile (M); doctor checks (S); CI cells (M);
  device-node cleaning (S); the default flip (M, with the human's decision).

### 3.9 M6: cloud service (epic level)

- **Goal.** A hosted LADO, bring your own key.
- **Dependencies.** M5a; the lawyers' answer (subscription terms for a hosted service,
  A3 2.3).
- **Open questions.** Multi-user (the attacker "another user" of the threat model);
  billing; a GitHub App for push (plan 6.3); runner per owner (T9).
- **Rough tasks.** Decided after M5a.

## 4. Compatibility and migration

### 4.1 Running sessions across `lado update` mid-epic

- `lado update` stops every session and the UI, installs, and resumes them
  (`self_update.py`; docs/release.md, "Versions"): after an update every agent is launched
  again by the new version, with its new hook argv, token and environment. In LADO's
  Docker image a new image restarts the container and `runtime.resume_at_start` (3258)
  resumes the sessions.
- **The gap:** an upgrade that does not go through `lado update` (`uv tool upgrade lado`,
  `pip install -U` under running sessions). Old agents then run the new code through
  their old hook argv (the argv names a module and `sys.executable`, `interpreter.run_module`).
  Rule for every task that changes the hook argv, the agent's environment or the
  protocol: **the new code accepts the previous shape** (no token, old argv flags) and
  handles it as today, logged once per agent, until the session restarts. A schema skew is
  already safe: the server half catches `state.SchemaError`
  (`agent_api.hook_event`, agent_api.py 63).
- After M2a-12, an old agent whose hooks still run in-process keeps working until restart
  by the rule above; after M2a-13 the in-process path is gone, so M2a-13 ships only once
  a minor release has passed (every `lado update` restarts the agents).
- Runners (M4 on): the panel and the runner check the protocol version at registration;
  a mismatch is refused loudly and `lado update` updates both (M4-10).

### 4.2 Schema migrations

Tasks that bump `state.SCHEMA_VERSION` (45 since 0.50.0; each bump a step in
`state.MIGRATIONS`, `tests/agent_helpers.previous_schema` updated, a minor release):

| Task | What | Way back |
|---|---|---|
| M2a-3a | 45 → 46: event ids for de-duplication (and tool call ids if one table holds both) | the migration's copy, `lado update <older>` restores it |
| M2a-7b | tool call ids, started and answered (unless M2a-3a's table holds them) | the same |
| M2a-10 | long operations' ids and results (unless an earlier bump carries them) | the same |
| M2b-4 | `sessions.backend` | the same |
| M4-2c | `runners` | the same |
| M4-3b | lease, epochs, `runner_lost` | the same |
| M4b-2 | a project's allowlist (if kept in `lado.db`) | the same |

Bundle bumps that land in one release into one migration step where they are ready
together. The RC checks the way back on a test home (docs/release.md 4.4).

### 4.3 Install kinds

| Install | M1-M2b | M3 | M4-M4b | M5 |
|---|---|---|---|---|
| Native macOS | the server always runs (M2a-12); boundary as on Linux | proxy observe (no owner rules); no uid step (Q-5) | runner only through Docker Desktop, no runc mode (E9) | M5b through Docker Desktop (Q4) |
| Native Linux | the same | proxy observe; no uid step (Q-5) | runner with Docker; runc mode where E7 allows | M5a on an own server; M5b local |
| WSL2 (Windows) | the same as Linux (native Windows is refused, `console.py`) | the same | runner with Docker Desktop's engine or Docker in WSL2: runc mode only with a Linux Docker engine, to be checked by E7 or E6 | M5b; E6 for the PowerShell path |
| LADO's Docker image | nothing visible (the server is the container's process) | owner rules with an opt-in `NET_ADMIN` (M3-4); uid step (M3-5) on a Linux host's Docker; on Docker Desktop only after its bind mounts are checked (M3-5c) | the panel image; the runner image beside it | M5a's compose |

### 4.4 The four providers

| Epic | Claude Code | Codex | Kilo, OpenCode |
|---|---|---|---|
| M1 | hook argv in settings.json (M1-2); event table (M1-5) | hook argv in config.toml; event table | the plugins' options carry the argv; `make test-js` |
| M2a | hooks over the server; smoke | the same | the plugins spawn the same argv |
| M2b | launch bundle M2b-3a; `edit_config` at materialize; credential helper | M2b-3b; CODEX_HOME; credential helper | M2b-3c |
| M3 | conversation continue (E12); `HTTPS_PROXY` honoured?; the agent's own `CLAUDE_CONFIG_DIR` (M3-5a) | the same; as a second uid its own HOME, `codex sandbox` off under runc (E10) | the same |
| M4 | in a runner; keychain does not exist there (A1 4.5: say so loudly) | runc mode turns off its own sandbox (label) | the same |
| M4b | base URL key injection; login per sandbox (setup-token, E4) | base URL; device login per sandbox; two sessions in parallel (the gate) | base URL; OAuth callback check |

Every task that changes how LADO configures a CLI runs the smoke layer in CI (all four),
and the live layer on the next RC.

## 5. How to run the work

### 5.1 Epics, tasks, sessions, pull requests

- **One epic per milestone in the tracker** (M1, M2a, M2b, M3, M4, M4b; M5a, M5b, M6 when
  they are near). Its description links to its section here. As in LAD-162
  ([decisions](../epics/lad-162/decisions.md)), only the epic is created at the start;
  its tasks are created one at a time when their step is reached, and findings and leftovers go into the next task; this file's task list is the
  plan, not a promise of tracker items (the human, 2026-11-28).
- **One development session per epic** (the human, 2026-11-28). Its lead gives each task
  to a worker; tasks that do not depend on each other run in parallel. **One task = one
  pull request**, reviewable in one sitting. After each task the lead reviews it and
  carries its findings into the next tasks, or adapts this file in a docs pull request.
  An L task is split before it starts (the splits are named above).
- **Releases are decided as the work goes** (Q-11). Every task is releasable on its own;
  most likely a release follows each closed epic, and the human's own LADO instance is
  updated to it to check it in real work.
- **An epic's records** go to `docs/epics/<key>/` (brief, decisions, plan, report), as
  the earlier epics do.
- **The gate** of each epic is the human's yes on the plan's milestone gate, with the
  checks listed in that epic's "Exit gate".

### 5.2 The task text to paste into a new session

```
Task <id> (<tracker key>): <title>

Goal: <the task's Goal, in one or two sentences>

Context (read first):
- docs/research/session-isolation-dev-plan.md, section <epic>, task <id>
- docs/research/session-isolation-plan.md, sections <the ones the task names>
- AGENTS.md; docs/design/agents.md (for hooks, runtime, loop, mcp, agent_env, providers)
- <the spec or design doc the task changes>

Where in the code: <files and functions from the task; recheck line numbers on main>

Scope: in: <...>. Out: <...> (do not do these here).

Behaviour for users: <none | exactly what changes>. Switch: <name, default>.

Checks before the PR:
- make lint; make test; make test-integration (and both Agent API modes while they exist)
- <make test-js | make test-container | smoke in CI> as the task says
- the new negative test is seen failing without the change
- docs/spec updated in the same PR; CHANGELOG line <yes: group | no>

Do not:
- change the default for users unless this task says so
- add a fallback to the old path when the new one fails: fail or warn loudly
- touch the user's global agent config; copy code from other projects
- merge or push to main; open the PR and report

Report (to the lead, in the session): what was done, the PR, what was left out and
where it should go, the numbers measured (if any), questions for the human.
```

### 5.3 How results flow back

- When a task is merged: its tracker task is closed; nothing changes here.
- When an epic's gate passes: the plan's milestone row gets its Status ("done,
  <date>") and its header's status line is updated; this file's header status says which
  epic is under way.
- When an experiment finishes: the plan's section 5 row gets its result, as the M0
  reports do; the epics it unblocks (section 2.4 here) are named in that update.
- When a task finds that this file is wrong (a seam that does not exist, a test that
  cannot be written): the task's report says so, and the lead fixes this file in a docs
  PR before the next task of the epic starts.

## 6. Questions for the human

Each blocks the epic named; a recommendation for each.

| # | Question | Blocks | Recommendation |
|---|---|---|---|
| Q-1 | After the flip to the server (M2a-12), how long does the in-process path stay as a way back? | M2a-13 | One minor release, then removed; documented as temporary in docs/cli.md |
| Q-2 | Once the server is mandatory, what does `lado server stop` do while sessions run? (Open in [agent-api.md](../design/agent-api.md) row 7, with the prototype's input: a stopped server cuts every running agent off LADO's tools until it is back) | M2a-12 | Refuse with the sessions named and the command that stops them (`lado stop --all`), with `--force` that stops anyway; `lado update` and `lado uninstall` already stop sessions first |
| Q-3 | The CI time budget for running the integration suite in two modes (plan 6.1: an open item of M2a) | M2a-5 | Allow up to +50 % on the `integration` job while both modes exist, measured in M2a-5 before the flip; drop the old mode's run at M2a-13 |
| Q-4 | **Gap in the plan.** M3 asks the observe proxy to run "under its own uid with owner rules" from day one, but owner rules need root or `NET_ADMIN`, which native installs and today's image do not have | M3-4 | Address checks in the proxy's code always (never an open proxy); kernel owner rules only where the proxy runs with `NET_ADMIN` (the image with an opt-in, then the runner); `lado doctor` says which; native installs get the proxy without owner rules |
| Q-5 | The separate uid step (M3, Q4): only in the Docker image, or also native Linux and a separate macOS user? Native needs admin rights to create a user | M3-5 | The Docker image only in M3 (E10 passed there, with conditions); native only on real demand |
| Q-6 | **Deviation.** The brief asks for E8 before M4's limits. E8 measures cgroups per sandbox under runsc in the nested runner; for M4's runc mode (a container per session on the host) E9 and E14 already showed Docker's limits work | M4-7c | Let M4-7c go on E9/E14's evidence; keep E8 as the entry condition for limits in the nested runner (M5b) |
| Q-7 | With secrets per session (M2b-9), which saved git servers may a session's agents use: all (today), or only the hosts of its project's remotes plus a per-project list? | M2b-6, M2b-9 | The hosts of the session repository's remotes plus an explicit per-project list; a refusal names the setting |
| Q-8 | When "open a PR/MR" becomes a LADO tool (M4b-6), kits that call `gh pr create` lose the token in runner sessions. How do kits move? | M4b-6 | Only runner sessions lose the token; the kit's tool check refuses loudly there; the sdlc kit gets a release that uses the tool |
| Q-9 | Does a native install get M4's runner mode (it needs Docker on the machine)? | M4-9 | Yes, opt-in per project, offered only when Docker answers; `lado doctor` says why not otherwise |
| Q-10 | Where do the decision records of M1 live (the process model, later the channel)? | M1-8 | **Decided 2026-11-28:** in the repository; a new design document `docs/design/agent-api.md` with a decisions table, linked from docs/design/agents.md and docs/design/modules.md |
| Q-12 | Where the Agent API socket's parent folder comes from ([agent-api.md](../design/agent-api.md) row 3). The socket is `<parent>/lado-<uid>/api-<h>.sock`, one per `LADO_HOME`; the path must be the same whoever starts the server (the human's terminal, a CLI command, a hook that inherited an agent's `TMPDIR`) | M2a-1 | **Decided 2026-12-02 (#9931): always `/tmp`**, so the socket is `/tmp/lado-<uid>/api-<h>.sock` whoever starts the server; the starter's `TMPDIR` is not used. Why: the same path for every starter, about 35 bytes (far below macOS's 104), no remembered state to go stale. Then: `lado-<uid>` 700 is checked as the agents' temporary folders are (not a link, a folder, the user's own); a folder another user made first refuses the start, naming the path (a denied start, not a takeover); cleaners of old files in `/tmp` (systemd-tmpfiles, macOS) are covered by the chores that make the socket again; no setting can take the path over the limit, so there is no length check and no "set a shorter `TMPDIR`" hint. Options considered: (a) the parent written at the server's first start and kept in `LADO_HOME`; (b) **always `/tmp`**; not enough: the starter's `TMPDIR` without the launch's variables (`agent_env.without_launch`) |
| Q-11 | The principle "every task is a release": tasks with an MCP or schema change force a minor release, and each minor needs an RC and a freeze. Release per task, or bundle? | all | **Decided 2026-11-28:** no release plan up front; every task is releasable, releases are chosen as the work goes, most likely one after each closed epic, with the human's LADO instance updated to it (5.1) |

Not questions, but points where this file goes beyond the plan, for the human to notice:

- **Names.** The plan's "`Workspace`" is named `GitWorkspace` in `git_workspace.py`
  (M2b-2), because `server/models.py` has a `Workspace` already and "the workspace" is
  `LADO_REPOS` in `projects.py`.
- **The boundary cell (M2b-11)** can only be proved where the agent does not share LADO's
  uid and file system: it runs in the second backend (a container), not on a native
  same-uid setup. The plan's M2b column says the same ("partly, same uid").
- **A Unix socket path limit** (104 bytes on macOS): decided in M1-8
  ([agent-api.md](../design/agent-api.md) row 3) and Q-12 (2026-12-02): the socket is
  `/tmp/lado-<uid>/api-<h>.sock`, one per `LADO_HOME`, not in `LADO_HOME`, its parent
  always `/tmp` (not the starter's `TMPDIR`), so the path is about 35 bytes whatever
  `LADO_HOME` and `TMPDIR` are and cannot reach the limit; no length check is needed.
- **Tasks from E10's results** that the plan's milestone rows do not list: M1-10
  (`LADO_HOME` closed to other users, E10's condition 2) and M2b-12 (no secrets in command
  lines, as `ps` shows them across uids). The plan's E10 row is their source.
- **The on-disk hook queue** lives in the agent's own state folder, its path in a launch
  variable from M2a-3b on (the spec), so it still works once the agent has no `LADO_HOME`
  (M2b-8); the server reads it with strict parsing, as a file an agent could have written.
  Where it lives for an agent under its own uid while `LADO_HOME` is 700 is M3-5's
  (#9731).
- **After M1 (2026-12-02)** M2a gained tasks the first version did not have, each from an
  approved source: M2a-3 split into 3a to 3c (the spec's ids, queue and delivery rules),
  M2a-7 into 7a and 7b (the front answers MCP itself; one request per tool call, row 6),
  M2a-11b (the spec's checks and numbers before the default) and M2a-14 (key rotation,
  #9106). The table "Carried from M1 into M2a" in section 3.2 lists the rest.
