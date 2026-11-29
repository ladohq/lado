## Context

`artifacts.write` (`src/lado/artifacts.py`) is the one writer of an agent's artifact; the
MCP tool `write_artifact` (`src/lado/mcp_server.py`) calls it in the agent's own `lado mcp`
process, whose working folder is not the agent's. For `file` it builds `Path(me.cwd, file)`
(an absolute `file` stays as it is) and `_read_file` reads it: any path LADO's user can read
is taken.

An agent's folders, as LADO knows them:

- `agents.cwd`, the folder LADO started it in. A worker's is its worktree
  (`runtime.spawn_worker`); a worker of a flow run gets the run's worktree, shared with the
  run's other workers (`runs.spawn_worker`); the supervisor's is the session's repository,
  which holds the workers' worktrees under `.lado/worktrees/`.
- Its temporary folder, `$TMPDIR`: `<parent>/lado-<uid>/<session>/<agent>`, made at each
  launch by `providers.base.make_temp_dir` and recorded as the link `temp-dir` in the
  agent's state folder (`LADO_HOME/agent-state/<session>/<agent>`); `_made_temp_dir` reads
  that record back and takes it only when it names that agent's folder.

`LADO_HOME` is closed to other users (`700`), but the agents run as LADO's user and read it.

## Decisions

- D1. The allowed folders are `agents.cwd` and the recorded temporary folder, nothing else.
  The worktree is not a third entry: it is `agents.cwd` by construction for every worker,
  and a second source of the same folder could drift. The temporary folder comes from the
  record, not from the `TMPDIR` of the `lado mcp` process: the record is LADO's own, made by
  the launch, while the process's environment is the CLI's to change. An agent without a
  record (launched by a LADO older than the temporary folders) has its `cwd` only, and its
  refusal names that one folder. `providers.base` gets a public `recorded_temp_dir(agent)`
  over `_made_temp_dir(state_path(agent))`; `artifacts` imports it (`providers.base` is
  provider-neutral).
- D2. The check resolves before it reads. `Path(me.cwd, file).resolve()` (links followed,
  `..` folded; not strict, so a missing file still gets "no file" from `_read_file` once the
  path is inside) and each allowed folder resolved the same way (macOS's `/tmp` and
  `/var/folders` are links to `/private/...`), then `Path.is_relative_to`. The containment
  check comes before the existence check, so a refusal says nothing about whether a file
  outside exists. `_read_file` then reads the resolved path, not the given one.
- D3. `LADO_HOME` is never a source. A resolved path inside the resolved `state.home()` is
  refused even when an allowed folder contains it (the supervisor of a session started in
  the home folder; the unit tests, whose `LADO_HOME` lies in the repository's folder). It
  covers `lado.db`, the agents' config folders under `LADO_HOME/agents/` (the agent's own
  included: its environment, later its token) and the artifacts' store.
- D4. One message for every refusal, stating the rule (English, as all LADO's lines to
  agents): `<file> is outside your folders: write_artifact takes a file only from the
  folder LADO started you in (<cwd>) or your temporary folder (<temp>), never from LADO's
  own folder (<home>); copy a file from elsewhere, such as a skill's template, into your
  temporary folder first`. A path that resolved elsewhere (a link, `..`) is named as given
  with `(resolves to <real path>)` after it. Without a temporary folder the "or your
  temporary folder" part is left out and the hint says "into the folder LADO started you
  in". The hint is the rule for kit authors too, stated once more in docs/kits.md (Skills)
  and in the tool's description, where an author and an agent find it.
- D5. A skill's or kit's own folder is not an agent's folder: a file there (`${SKILL_DIR}`,
  `${KIT_DIR}`, e.g. a template) is refused like any other, with the hint to copy it into
  `$TMPDIR` first. Where such a folder lies depends on how the kit was installed: a kit
  from git in LADO's cache (`LADO_HOME/cache/<kit>/<tag>/`, inside `LADO_HOME`), a folder
  kit anywhere on disk, a built-in kit inside LADO's package; none of them holds LADO's
  secrets, only the kit's files and its git history. Allowing them would mean resolving
  the agent's kits and packs at every call, a second list of "the agent's folders" beside
  `agents.cwd` and the temporary folder, and an exception inside `LADO_HOME`; the copy costs
  a kit one command. Rule kept short (the human's decision, 2026-11-29).
- D6. The remaining race is accepted: a folder of the agent swapped for a link between the
  check and the read reaches outside. The agent can read such a file with its own tools as
  the same user anyway (proposal, Out of scope); closing it needs a separate user, not a
  descriptor walk here.
- D7. Test layers. Unit (`tests/test_artifacts.py`): the rule is pure path logic over
  temporary folders, every case "outside" seen red on main first. Integration (the fake
  agent): the path crosses processes (`lado mcp` runs in another folder), so one test that
  `LADO_HOME/lado.db` is refused through the real tool, red first. Live: `tests/live`
  already has each CLI attach `report.md` of its worktree, so `make test-live-local` on the
  pull request's head proves the four CLIs still reach a file of their folder; no new live
  or smoke test. No UI change, no UI test; nothing depends on LADO's image.
- D8. A patch (`0.49.1`, `### Fixed`): an existing tool's reach narrowed, no new tool,
  option or schema change.
- D9. A compatibility check, not a basis of the rule: the kits of the session this was
  designed in, at their installed versions, against D1 and D5. design-studio's designer
  and critic work in `mktemp -d`, which is under the agent's `$TMPDIR`, and save screenshots there by absolute path; epic's lead
  (`epic-files`) writes `plan`, `epic-brief` and `delivery-report` by the absolute path in
  the epic run's worktree, inside the supervisor's repository; sdlc writes its reports as
  `content`, and the UI tests' screenshots lie in `<temp dir>/lado-ui-shots/`, the agent's
  `$TMPDIR`; tracker-yougile writes no artifact from a file. None reads a skill's folder or
  `LADO_HOME`, so no kit changes.
