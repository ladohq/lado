## 1. Red first

- [x] 1.1 Unit tests in `tests/test_providers.py`, written before the code and seen red on
  main: `_kilo_launch` and `_opencode_launch` give the spec a `temp_dir` (a folder under
  `tmp_path`); `test_kilo_launch_writes_config_and_env`,
  `test_opencode_launch_writes_config_and_env` and `test_opencode_permission_modes` expect
  `{f"{lado_home}/**": "allow", f"{temp}/**": "allow"}` in `external_directory`;
  `test_kilo_permission_modes` checks the same for each mode; a read-only agent of each CLI
  keeps the allow beside `edit: deny`; a spec without `temp_dir` gets `LADO_HOME` alone
  (AC-1, AC-2, AC-3). Check: `uv run pytest -n0 tests/test_providers.py`, red, recorded in
  the build report.

## 2. The rule

- [x] 2.1 `OpenCodeFamily.permission` adds `spec.temp_dir` to the allowed outside folders
  when it is set, the path as given (no `resolve()`), with a comment saying why (the
  outside-folder question, LAD-328) and that both CLIs match the path as the tool gives it.
  Check: 1.1 green; `make test`.

## 3. Documents

- [x] 3.1 docs/design/agents.md, the temporary folder's paragraph: Kilo and OpenCode get the
  folder as an allowed outside folder; docs/design/modules.md, the `AgentSpec` line: `read`
  and the temporary folder are Kilo's and OpenCode's `external_directory`. Check: read
  against the code.
- [x] 3.2 CHANGELOG.md, `## 0.49.1 (unreleased)`, `### Fixed`: a bold title and at most
  three lines in the user's words, e.g. "**Kilo and OpenCode no longer ask before writing to
  the agent's temporary folder.** An agent's `$TMPDIR` is its own, as its working folder
  is; other folders outside it are still asked about." Check: docs/release.md's rules.
- [x] 3.3 `openspec validate temp-folder-no-outside-question --strict` and the trial archive
  in a copy (`.lado/sdlc.md`, Checks) pass.

## 4. Checks and proof

- [ ] 4.1 `make lint`, `make test`; CI's `ci-ok` green.
- [ ] 4.2 The pull request carries the human's manual checklist from its first push (AC-4,
  the design artifact's "Manual check").
