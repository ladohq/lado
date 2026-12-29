## 0. Baseline

- [x] 0.1 On `main`'s code, before any change: `record.py` with the folders in its snapshot
  and the Codex and fake-Codex cases of D10 (platform, `LADO_CONTAINER`, `PATH` pinned);
  the records written and committed alone; `main`'s three integration runs of the day
  noted (the longest shard each). Check: the records in the commit, the Claude Code and
  fake records changed only by their folders; the run ids and times in the build report.

## 1. The base (D3, D5-D8)

- [x] 1.1 `lado/toml_text.py` (moved from `codex.py`); `Toml`, `mode`, `Bundle.folders`,
  `clear` of a file. Check: unit tests of a mode on a new and an existing file, an empty
  folder, a file cleared.
- [x] 1.2 The listed places of the interpreter (`lado=`, `put_lado`, argv whole elements
  only) and Claude Code's and the fakes' lists. Check: a kit's `${LADO}` kept, a listed
  place without it refused with nothing written, a notice kept; the Claude Code and fake
  records equal.
- [x] 1.3 `Provider.write_launch`, `materialize` through it; the F3 refusal in `prepare`.
  Check: the refusal test (named, `launch_command` not called).
- [x] 1.4 `agent_env_names`, `GitFolders`, `AgentSpec.git` filled by `runtime._launch_command`.
  Check: `make test` green, no assertion changed.

## 2. Codex (D2, D4, D5)

- [x] 2.1 `CodexBundle` and `CodexProvider.render`; the git helpers on `spec.git`;
  `_on_server` split; `launch_command` removed. Check: the purity test with `codex`.
- [x] 2.2 `CodexProvider.write_launch` (catalogue, interpreter and hooks' hashes, write,
  sandbox probe). Check: the record test with every Codex case; the catalogue only at
  `write_launch`; a hook's hash over the written command; a Codex bundle at a test place
  refused.
- [x] 2.3 `tests/test_codex.py`, `tests/test_providers.py` through
  `agent_helpers.provider_launch` (calling `write_launch`); `real_clis.with_model`; F1's
  test on `render`'s signature; `test_the_providers_that_render_are_named` with `codex`.
  Check: `make test` green, each renamed call listed in the build report.

## 3. The fake Codex (D9)

- [x] 3.1 `FakeCodexProvider.render`, its `launch_command` removed. Check: its record and
  purity tests; the integration files using `fake-codex` with `-m integration`.

## 4. Docs and the pull request (D11, D12)

- [x] 4.1 `docs/design/agents.md`, `docs/design/modules.md` (and AGENTS.md's module line for
  `toml_text.py`). Check: `tests/test_agents_md.py`.
- [x] 4.2 The pull request with the manual check for two runners (Linux first). Check: CI
  green, smoke for Codex included; three runs for the shard's median.
- [ ] 4.3 The Linux run, the checklist fixed, the Mac run; the launch time on both; the
  size. Check: the reports and numbers in the build report.
