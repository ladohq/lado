# Roadmap

Where LADO is heading: direction, not promises. Last reviewed: 2026-12 (after 0.50.0rc1);
reviewed at each minor release (docs/release.md, The final). Tasks and bugs live in the
tracker (Yougile), shipped work in [CHANGELOG.md](CHANGELOG.md), the details in the design
documents linked below. An item here is a theme or an outcome, one or two lines; it leaves
this file when it ships or moves into the tracker as an epic.

## Direction

LADO runs a team of AI coding agents for a human who is not sitting in one chat: kits
shape the team (roles, skills, tools), flows drive it (steps and human gates enforced by
LADO, not by the model), and the human answers from a web UI, on a phone too. Any agent
CLI on equal terms: Claude Code, Codex, Kilo and OpenCode today. LADO is developed inside
LADO.

LADO is not an agent itself, not an IDE and not a task tracker: it orchestrates the
agent CLIs people already use, and works with trackers through kits.

## Now

- **Session isolation, M2a: the Agent API in `lado server`.** Agents' hooks and `lado mcp`
  ask the server instead of opening LADO's database themselves; `lado server` always runs.
  The groundwork (M1) shipped in 0.50.0.
  [Plan](docs/research/session-isolation-plan.md),
  [tasks](docs/research/session-isolation-dev-plan.md).

## Next

- **Session isolation, M2b: the boundary.** An agent no longer gets LADO's folder, the
  tmux socket or other sessions' secrets.
- **The isolation experiments (M0)** that gate M3 and M4: speed and storage, logins,
  limits, which Linux hosts run containers; 5 of 15 done.
- **Conversations survive a restart.** Today `lado stop`/`start`, so also `lado update`,
  starts every agent in a new conversation; each CLI's own resume can continue it. Part
  of M3; the local part does not need the runner.

## Long-running track: session isolation

Each session isolated from the others and from the machine, as the first step to running
agents in a cloud: M1 done → M2a → M2b → M3 (restarts, snapshots, a watching proxy) → M4
(sessions in a runner container) → M4b (an allowlist proxy, keys outside the sandbox) →
M5a (LADO on an own server) and M5b (gVisor locally) → M6 (a hosted service). Isolation
stays off by default until M5b's gate. In plain Russian:
[plan-plain.ru.md](docs/research/session-isolation/plan-plain.ru.md).

## Later and ideas

- **ACP runtime**: agents driven over the Agent Client Protocol behind the same interface
  as tmux, LADO answering permission requests. Waits for ACP v2 to leave draft. The
  research of 2026-10-03: over ACP no real terminal attaches to a live session, the CLI's
  own dialogs are lost, a conversation moves between ACP and the TUI only one after the
  other, Claude over ACP wants an API key; so the UI is built on tmux, its data on events.
- **Desktop app** bundling the UI and the runtime, macOS first.
- **Sessions over several repositories** of a project, and a project tied to its tracker
  ([projects.md](docs/design/projects.md), Not now).
- **Kits by name** from a public index, not only by address.
- **The panel apart from its runners** (a hybrid cloud): last in the cloud track
  ([cloud-workers-plan.md](docs/research/cloud-workers-plan.md)).

## Not planned

- **A tracker client in LADO's core**: trackers stay kits with a skill `tracker`
  ([trackers.md](docs/design/trackers.md)).
- **Agent status read from the terminal**: status comes from hooks, plugins or a
  protocol, never from the screen.
- **macOS Seatbelt (`sandbox-exec`) for isolation**: deprecated and clashes with the
  CLIs' own sandboxes; full isolation on a Mac goes through Docker Desktop.
