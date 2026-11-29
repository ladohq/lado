## 1. Red first

- [ ] 1.1 Unit tests in `tests/test_artifacts.py`, written before the code and seen red on
  main (a file outside accepted): an absolute path outside the agent's folders; `..` out of
  the worktree; a link in the worktree that leads outside; a file of a skill's folder (a folder outside
  the agent's, and one under `LADO_HOME/cache/`; AC-6); a file of `LADO_HOME` inside the
  supervisor's folder (the fixture's `LADO_HOME` lies in its repository's folder). Change
  `test_a_relative_file_is_read_from_the_folder_the_agent_was_started_in`: its absolute
  read of `elsewhere/report.md` becomes a refusal (AC-3). Check: `uv run pytest -n0
  tests/test_artifacts.py`, red, recorded in the build report.
- [ ] 1.2 An integration test in `tests/integration/test_agents.py`, beside
  `test_a_worker_keeps_a_file_of_its_worktree_as_an_artifact_and_attaches_it`: the fake
  worker's `artifact_write db <LADO_HOME>/lado.db` is refused and its error text says
  "outside your folders" and names LADO's folder (AC-7); the fake agent's `artifact_write`
  reports the tool's error text when the result is an error (extend `fake_agent.py` if it
  does not). Check: `uv run pytest -m integration -n0 <node id>`, red on main.

## 2. The rule

- [ ] 2.1 `providers.base.recorded_temp_dir(agent)` over `_made_temp_dir` (D1). Check: a
  unit test in `tests/test_temp_dirs.py`:
  after `make_temp_dir` it returns the folder, without a record `None`.
- [ ] 2.2 `artifacts.write` resolves the path, checks it against `agents.cwd`, the recorded
  temporary folder and `LADO_HOME` before `_read_file`, and reads the resolved path (D2,
  D3, D4). Check: 1.1 and 1.2 green; the positive unit cases green: a relative and an
  absolute path inside, a file of the temporary folder (after `make_temp_dir` for the
  agent), a file of a run's worktree written by another worker of the run (AC-1, AC-2);
  the message's text as in D4, with `(resolves to …)` for a link and for `..` (AC-4), and
  with the copying hint, and without the temporary folder for an agent with no record.
- [ ] 2.3 `write_artifact`'s description in `mcp_server.py` states the rule and the copying hint (AC-8).
  Check: a unit test that the tool's description has "only from the folder LADO started
  you in", "never from LADO's own folder" and "copy"; the MCP front's cache key follows the server's code, so
  nothing else changes.

## 3. Documents

- [ ] 3.0 docs/kits.md, Skills: the rule for kit authors (D4, D5): a skill attaches a file
  from the agent's worktree or `$TMPDIR`; a file of the skill's or kit's own folder (a
  template) is copied into `$TMPDIR` first; `content` for text. Check: read against the spec.
- [ ] 3.1 docs/design/artifacts.md: `write_artifact`'s `file` (MCP tools) states the rule,
  and the sentence "the path is only how the bytes get in" no longer stands alone;
  docs/design/modules.md: `artifacts.py` names the check. Check: read against the code.
- [ ] 3.2 CHANGELOG.md, `## 0.49.1 (unreleased)`, `### Fixed`: a bold title and at most
  three lines in the user's words, e.g. "**An agent attaches files only from its own
  folders.** `write_artifact` takes a file from the agent's working folder or its temporary
  folder, never from LADO's folder or elsewhere; other paths are refused with that rule."
  Check: docs/release.md's rules for items.
- [ ] 3.3 `openspec validate artifact-files-own-folders --strict` and the trial archive in a
  copy (`.lado/sdlc.md`, Checks) pass.

## 4. Checks and proof

- [ ] 4.1 `make lint`, `make test`, `uv run pytest -m integration -n auto
  tests/integration/test_agents.py`; CI's `ci-ok` green.
- [ ] 4.2 `make test-live-local` for the four CLIs on the pull request's head (about
  $0.11; stop and ask above $1 of debugging): the existing live test attaches `report.md`
  of each worker's worktree.
- [ ] 4.3 The pull request carries the human's manual checklist from its first push
  (design artifact, "Manual check").
