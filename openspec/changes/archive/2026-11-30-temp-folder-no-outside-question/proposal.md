Task: LAD-328

## Why

Kilo and OpenCode ask the human "Access external directory <path>" whenever their agent
writes into its own temporary folder (`$TMPDIR`, the folder LADO made for it, LAD-247): the
agent stands `waiting` until the human answers. Since LAD-325 the refusal of
`write_artifact` tells an agent to copy a file from elsewhere into that folder first, so on
these two CLIs every such copy waits for the human. Claude Code and Codex do not ask.

Cause: both CLIs ask before any tool reaches a folder outside the one they were started in
(their rule `external_directory`, "ask" by default). LADO's config for them
(`OpenCodeFamily.permission`, `src/lado/providers/opencode_family.py`) allows only
`LADO_HOME` and the folders the agent reads without asking (`AgentSpec.read`); the agent's
temporary folder came later (LAD-247) and was not added. The folder is already in the
provider's hands as `AgentSpec.temp_dir`.

Options weighed:

- A (taken): add the agent's temporary folder to the allowed outside folders, in every
  permission mode. The folder then behaves as the working folder does: the outside-folder
  question goes, and the mode's own rules stay (Kilo's and OpenCode's `default` still ask
  before an edit, a read-only agent still has no edit tools, `plan` still changes nothing).
  Long-term cost: one line in the one place both CLIs build their rules; the folder comes
  from `AgentSpec.temp_dir`, the one source LADO already has.
- B: also allow edits and commands in the temporary folder where the mode asks before them.
  OpenCode's rules can allow edits by path but not commands by the folder they touch, so the
  mode would ask about some actions there and not others: a surprise in a mode the human
  chose to be asked in, and a second set of rules to keep.
- C: tell agents not to copy files. The copy is what LAD-325 needs; no fix.

## What Changes

- Kilo and OpenCode agents reach their own temporary folder without the outside-folder
  question, in every permission mode; other outside folders are asked about as before.
- docs/design/agents.md (the agent's temporary folder) and docs/design/modules.md (the
  `AgentSpec` line that names `external_directory`) say so; CHANGELOG.md gets a line under
  `### Fixed` of `## 0.49.1 (unreleased)`.
- A patch: a fix, no new tool, option or schema change.

## Scope

- `src/lado/providers/opencode_family.py` (`permission`), `tests/test_providers.py`;
  docs/design/agents.md, docs/design/modules.md, CHANGELOG.md; the spec capability
  agent-variables.

## Out of scope

- Claude Code and Codex: they do not ask about their temporary folder; nothing to change.
- Allowing edits and commands in the temporary folder beyond what the mode allows in the
  working folder (option B): the mode the human chose stays the same everywhere.
- The temporary folders of other agents, `/tmp` itself and every other outside folder:
  they stay asked about; only the agent's own folder is its own.
- The folder's real path when `$TMPDIR` passes through a link (macOS's `/var` →
  `/private/var`): OpenCode checks the path as the tool gives it, not resolved (1.18.35,
  read in the binary), and the agent uses `$TMPDIR` as LADO gives it; a second rule for the
  resolved path would serve no path the agent writes.
- Running agents of a live session: they get the rule once the session is restarted, as
  with any update.

## Acceptance criteria

- AC-1: The config LADO gives a Kilo and an OpenCode agent allows its temporary folder as an
  outside folder (`<temp>/**: allow`), beside `LADO_HOME` and the read folders, in every
  permission mode (none, `default`, `acceptEdits`, `bypassPermissions`, `plan`) and for a
  read-only agent; the unit test is red on main first.
- AC-2: The modes' other rules are unchanged: Kilo's `default` still has `edit: ask`,
  OpenCode's `default` `edit: ask` and `bash: ask`, a read-only agent `edit: deny`.
- AC-3: An agent launched with no temporary folder (`AgentSpec.temp_dir` None) gets the
  rules as before.
- AC-4: By hand on Linux (`ssh lado-check`), a Kilo agent on OpenRouter in the session's
  default mode creates a file in `$TMPDIR` and attaches it with `write_artifact` with no
  permission question; a file in another outside folder is still asked about.
- AC-5: docs/design/agents.md, docs/design/modules.md and CHANGELOG.md say so; `openspec
  validate temp-folder-no-outside-question --strict` and the trial archive pass; `make
  lint`, `make test` and `ci-ok` are green.

## Impact

- Users: Kilo and OpenCode agents no longer stop on "Access external directory" for their
  own temporary folder; nothing else changes.
- Specs: agent-variables gets one requirement.
