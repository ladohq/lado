# Roadmap

Where LADO is heading: direction, not promises. Last reviewed: 2026-12 (after 0.51.0);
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
  ask the server instead of opening LADO's database themselves, and one session never
  slows another through it. Since 0.51.0 hooks, the sessions' passes and the simple MCP
  tools run there with `LADO_AGENT_API=server`; next the heavy tools (`list_models` with
  the session's recorded environment, `finish_worker`, `spawn_worker`, `flow_start`,
  `start_session`), agent key rotation and the spec's numbers measured, then the server
  mode by default and `lado server` always running. [Plan](docs/research/isolation-plan.md).

## Next

- **Session isolation, M2b: the boundary.** An agent no longer gets LADO's folder, the
  tmux socket or other sessions' secrets.
- **Access to one session.** A login or a link to the UI with rights to one session:
  watch it, answer its gates, write to its agents, nothing else of LADO. Labelled
  honestly: its agents still run as the same OS user, so only for people you trust.
- **Conversations survive a restart.** Today `lado stop`/`start`, so also `lado update`,
  starts every agent in a new conversation; each CLI's own resume can continue it; the
  local part does not need a runner.

## Long-running track: session isolation and the cloud

Near goal: give a person access to one session without access to the rest of LADO,
which needs each session isolated first. Far goal: the cloud, the control panel on one
machine and the agents in clusters elsewhere, one panel driving several clusters. M1 done
→ M2a → M2b → access to one session → its own OS user or container per session → the
runner apart from the panel → several clusters per panel → a network allowlist and keys
outside the sandbox → gVisor and isolation by default → a hosted service. Small steps,
each releasable; the order after M2b is reviewed before M2b ends; isolation stays off by
default until the human decides. [Plan](docs/research/isolation-plan.md).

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

## Not planned

- **A tracker client in LADO's core**: trackers stay kits with a skill `tracker`
  ([trackers.md](docs/design/trackers.md)).
- **Agent status read from the terminal**: status comes from hooks, plugins or a
  protocol, never from the screen.
- **macOS Seatbelt (`sandbox-exec`) for isolation**: deprecated and clashes with the
  CLIs' own sandboxes; full isolation on a Mac goes through Docker Desktop.
