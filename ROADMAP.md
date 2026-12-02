# Roadmap

A view of the whole project from above: what LADO is for, what is built, what is under way
and the ideas kept for later. No details here: they are in the design documents linked
below. Tasks and bugs go to the task tracker (Yougile); an idea comes here while it is too
early for a task.

## Goal

LADO runs a team of AI coding agents. Its value over a single agent CLI: a team shaped by
kits (which roles, skills and tools are active), driven by flows (steps and human gates
enforced by LADO, not by the model), and a human who answers gates asynchronously from a
web UI instead of sitting in one chat. LADO treats agent CLIs equally: Claude Code is the
first provider, not the only one. LADO is developed inside LADO.

## Built

- **Foundation**: `lado` on PyPI and as a Docker image, `lado doctor`, `lado update` with
  a way back, release candidates before each minor ([docs/release.md](docs/release.md)).
- **Sessions and agents**: a supervisor and workers in tmux, each worker in its own git
  worktree; LADO's MCP tools for agents; status from hooks and plugins, never from the
  screen ([docs/design/agents.md](docs/design/agents.md)).
- **Providers**: Claude Code, Codex CLI, Kilo and OpenCode behind one interface, chosen
  per session and per worker; model servers, local models included.
- **Kits**: roles, skills, MCP servers and flows in one bundle, combined per session,
  parts switched off; installed from git and from marketplaces
  ([docs/kits.md](docs/kits.md), [docs/marketplaces.md](docs/marketplaces.md)).
- **Flows**: steps, outcomes and human gates enforced by LADO; a step reads the run's
  artifacts it names.
- **Web UI**: sessions, agents, the chat, gates and questions, notifications on Needs
  you, artifacts, the agents' terminals, settings, a first-run guide; works on a phone
  ([docs/design/ui.md](docs/design/ui.md)).
- **Artifacts**: named, versioned documents of a session, attached to messages and gates
  ([docs/design/artifacts.md](docs/design/artifacts.md)).
- **Projects**: a project's repositories, variables, secrets and commit author
  ([docs/design/projects.md](docs/design/projects.md)).
- **Git servers**: tokens, certificates and commit authors per server
  ([docs/git-servers.md](docs/git-servers.md)).
- **Task trackers**: outside the core, as kits that provide a skill `tracker`
  (tracker-yougile, tracker-jira-server); LADO's own tasks are in Yougile
  ([docs/design/trackers.md](docs/design/trackers.md)).
- **Session isolation, M1**: a token per agent, the agents' hooks and `lado mcp` split
  into a client and a server half, the Agent API protocol written down, LADO's folder
  closed to other users (0.50.0).

## Under way: session isolation

Each session isolated from the others and from the machine, as the first step to running
agents in a cloud. Plan: [session-isolation-plan.md](docs/research/session-isolation-plan.md);
epics and tasks: [session-isolation-dev-plan.md](docs/research/session-isolation-dev-plan.md);
in plain Russian: [plan-plain.ru.md](docs/research/session-isolation/plan-plain.ru.md).

- **M0**, experiments run alongside: 5 of 15 done; the rest gate M3 and later.
- **M1**, Agent API groundwork: done (0.50.0).
- **M2a**: the agents' requests go through `lado server`, which then always runs. Next.
- **M2b**: an agent no longer gets LADO's folder, the tmux socket or other sessions'
  secrets.
- **M3**: conversations continue after a restart, work snapshots, a proxy that watches
  the network, a separate user for the agents in the Docker image.
- **M4**: sessions in a separate container (the runner); a container per session on a
  Linux server.
- **M4b**: the proxy enforces an allowlist; keys and git tokens never enter the sandbox.
- **M5a** LADO on an own server (cloud), **M5b** gVisor on a local machine, then **M6** a
  hosted service.

## Ideas for later

- **Conversations survive a restart** sooner: `lado stop` and `lado start` (so `lado
  update`) start agents in new conversations; each CLI's own resume could continue them.
  Planned in M3; the local part does not need the runner.
- **ACP runtime**: drive agents over the Agent Client Protocol behind the same interface
  as tmux, with LADO answering permission requests and the UI showing its events. Waits
  for ACP v2 to leave draft. What the research of 2026-10-03 found: over ACP no real
  terminal attaches to a live session, the CLI's own dialogs are lost, a conversation can
  move between ACP and the TUI only one after the other, and Claude over ACP wants an API
  key rather than a subscription. So the UI was built on tmux, its data on LADO's events.
- **Desktop app** bundling the UI and the runtime, macOS first.
- **Cloud workers** beyond the isolation track: the panel apart from its runners
  ([cloud-workers-plan.md](docs/research/cloud-workers-plan.md)).
- **Sessions over several repositories** of a project, and a project tied to its tracker
  ([docs/design/projects.md](docs/design/projects.md), Not now).
- **Kits by name** from a public index, not only by address.
- **Agent CLIs used directly only when LADO is too broken to fix itself**: the measure of
  dogfooding.
