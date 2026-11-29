Task: LAD-325

## Why

An agent can make an artifact out of any file LADO's user can read. `write_artifact(file=…)`
takes an absolute path, or a relative one with `..`, and `artifacts.write`
(`src/lado/artifacts.py`) builds it as `Path(me.cwd, file)` and reads it with no check of
where it lies. `~/.lado/lado.db`, the agents' config folders under `LADO_HOME/agents/` (their
environment, and later their tokens) and other programs' keys can all be carried out of the
machine that way, as artifacts the UI shows and the human may share.

Cause: the artifacts' contract (docs/design/artifacts.md) took the path as "only how the
bytes get in", read by the agent's own `lado mcp` process, so nothing confined it.

Options weighed:

- A (taken): the server side confines the path. Before it reads the file, `artifacts.write`
  resolves the real path (links followed) and takes it only inside one of the agent's own
  folders (the folder LADO started it in, its temporary folder) and never inside
  `LADO_HOME`; anything else is a loud `ArtifactError` that states the rule. Long-term cost:
  one small check in the one writer; when the agent gets its own transport to the server,
  the same rule moves to the side that reads the file.
- B: the client reads the file and sends the bytes. The right end state, but it needs the
  agent's own transport to the server, which does not exist yet; until then client and
  server are one process.
- C: a deny list (`LADO_HOME` only). Least code, but every other file of the user (keys,
  other programs' configs) stays reachable, and a list of what is forbidden never ends.

## What Changes

- `write_artifact(file=…)` takes a file only from the agent's own folders: the folder LADO
  started it in (for a worker its worktree, shared with the other workers of its flow run;
  for the supervisor the session's repository) and its temporary folder (`$TMPDIR`, the
  folder LADO made for it). The path is resolved first, links included; a file that
  resolves outside them, or anywhere inside `LADO_HOME`, is refused with a message that
  names the path (and where a link led), the agent's folders and LADO's folder, and says
  to copy a file from elsewhere (a skill's template, say) into the temporary folder first.
  The rule is the same for every kit and agent: a skill's or kit's own folder
  (`${SKILL_DIR}`, `${KIT_DIR}`) is not one of the agent's folders.
- The description of `write_artifact` in `mcp_server.py` states the same rule.
- docs/kits.md (Skills) gives kit authors the rule: a skill attaches a file from the
  agent's worktree or `$TMPDIR`, and copies one from its own folder there first.
- docs/design/artifacts.md (the `write_artifact` contract) and docs/design/modules.md
  (`artifacts.py`) say so; CHANGELOG.md gets a line under `### Fixed` of `## 0.49.1
  (unreleased)`.
- A patch: a fix of an existing tool's reach, no new tool, option or schema change.

## Scope

- `src/lado/artifacts.py` (`write`, a new check beside `_read_file`),
  `src/lado/providers/base.py` (the recorded temporary folder made readable from outside),
  `src/lado/mcp_server.py` (`write_artifact`'s description); `tests/test_artifacts.py`, one
  integration test with the fake agent; docs/kits.md, docs/design/artifacts.md,
  docs/design/modules.md, CHANGELOG.md; a new spec capability `artifact-files`.

## Out of scope

- The client reading the file and sending its bytes (option B): it needs the agent's own
  transport to the server, a later stage of the isolation.
- The human's upload in the UI (`artifacts.upload`): it takes bytes, not a path; unchanged.
- A barrier against an agent that copies a file into its own folder first: the agent runs
  as LADO's user and can read the file with its own tools; only a separate user for the
  agents, a later stage, closes that. This change closes the direct path through LADO's
  tool, and the documents claim no more.
- Running agents of a live session: their `lado mcp` loaded the code at their start, so they
  get the rule once the session is restarted (`lado stop`, `lado start`), as with any
  update; `lado update` restarts the sessions itself.
- Skills' and kits' own folders as a source (`${SKILL_DIR}`, `${KIT_DIR}`): where they lie
  depends on how the kit was installed (in LADO's git cache inside `LADO_HOME`, a folder
  anywhere, or inside LADO's package), and allowing them would need a second, per-agent
  list of folders resolved at every call; the refusal's hint ("copy it into your temporary
  folder first") costs a kit one copy (design.md, D5).
- Changes to kits: the known kits were checked as a sample (design.md, D9) and none
  attaches a file from elsewhere, so none changes here.

## Acceptance criteria

- AC-1: `write_artifact` with a relative path inside the agent's folder, or an absolute
  path inside it, writes the artifact as before.
- AC-2: A worker's file in its worktree, and a file in its temporary folder, are taken; a
  worker of a flow run takes a file of the run's worktree.
- AC-3: A path outside the agent's folders (absolute, or relative with `..`) is refused with
  an `ArtifactError` that names the path, the agent's folders and LADO's folder; nothing is
  written.
- AC-4: A link inside the agent's folder that leads outside is refused, and the message
  names where it leads.
- AC-5: A file inside `LADO_HOME` is refused even when `LADO_HOME` lies inside the agent's
  folder.
- AC-6: A file of a skill's or kit's folder (outside the agent's folders, or in LADO's
  cache) is refused with the same message, whose hint says to copy it into the temporary
  folder first.
- AC-7: The fake agent's `write_artifact` of `LADO_HOME/lado.db` through `lado mcp` is
  refused with that message (integration).
- AC-8: `write_artifact`'s description and docs/kits.md state the rule; docs/design/artifacts.md,
  docs/design/modules.md and CHANGELOG.md say so; `openspec validate
  artifact-files-own-folders --strict` and the trial archive pass; `make lint`, `make test`,
  the integration tests and `ci-ok` are green; `make test-live-local` passes for the four
  CLIs on the pull request's head.

## Impact

- Users: an agent that attached a file from elsewhere (another checkout, the home folder,
  `LADO_HOME`, a skill's folder) now gets a refusal naming its folders and copies the file
  there first, or passes the text as `content`. Kit authors read the rule in docs/kits.md. Everything else about artifacts is as before.
- Specs: a new capability artifact-files.
