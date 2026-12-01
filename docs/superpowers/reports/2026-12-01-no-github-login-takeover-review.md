# LAD-340 no-github-login-takeover: review report

Pull request #391 `fix/lad-340-no-github-login-takeover` → `main`. Scale: tweak with a
schema migration, so the first round was broad. Head reviewed: `ecdd0417`. LADO used to copy
the human's GitHub token (the shell's `GH_TOKEN`, `secrets/GH_TOKEN` or `gh`'s login) into
every new `LADO_HOME` as the github.com git server, trial folders included. By the human's
decision the takeover is removed altogether: no start and no launch of agents saves a
GitHub login found outside LADO, schema 45 drops the `github_takeover` table, `lado doctor`
loses its `GitHub login:` lines and its `gh` line hints to add github.com in Settings → Git
servers. A github.com saved by an earlier takeover stays as any saved server.

## Rounds

1. `0470eb52..4bc8c59a`, local broad pass (spec, tests, silent failures, comments and
   documents, schema invariants, general; types skipped, no new types) and external
   Claude Code GitHub Action (comment 7308687224, "Claude finished" 10:47 UTC): no
   blockers; F1, F2 local, F3 external.
2. `4bc8c59a..bdee3c15`, precision pass over the fixes; no external round, by the human's
   decision.
3. `bdee3c15..ecdd0417`, the merge of `main` (`4bcf5f2e`, LAD-343's OpenCode smoke fix)
   only; the merge commit has no edits of its own (`git show --cc` empty), CI checked.

External rounds used: 1 of 1.

## Findings

- F1 (minor, fixed in `bdee3c15`): `docs/design/modules.md` named `save_locked` public; it
  is the private `_save_locked`.
- F2 (minor, fixed in `bdee3c15`): CHANGELOG 0.50.0 had no `### Upgrade` item for an
  upgrade straight from before 0.48.0, whose item promised the takeover; added, linking
  docs/install.md.
- F3 (minor, fixed in `bdee3c15`, external): doctor hinted "add github.com" when lado.db
  had another schema, although github.com may be saved; now `_github_missing()` gives no
  hint then, with a test seen red first; design D4, the doctor spec, docs/cli.md and
  modules.md updated.

Refuted: none. Declined: none. Found on the way: nothing.

Metrics: 3 local rounds (1 broad, 1 precision, 1 merge check), 1 external, 0 substitute;
3 findings confirmed (2 local, 1 external), 0 refuted; 0 findings in code changed by the
developer's clean-up.

## Spec coverage

Every requirement and scenario of the delta has code and a test: the takeover removed in
`cli.py`, `server/run.py` and `runtime.agent_layers` (integration
`test_a_fresh_lado_home_saves_no_github_login`,
`test_the_github_clis_login_is_never_saved_nor_given`; unit
`test_a_launch_saves_no_github_login_it_finds`, the server start resuming only); schema 45
(`test_a_new_lado_db_has_no_takeover_record`, the upgrade from 44,
`test_update_process.py::test_a_github_com_taken_over_before_stays_…`); doctor
(`test_gh_s_own_login_without_github_com_…`,
`test_a_lado_db_of_another_schema_gets_no_hint_to_add_github_com`); the container delta
(`test_image.py`). All tasks checked; nothing out of scope done; `hooks.py`,
`mcp_server.py`, `mcp_stdio.py` (epic LAD-321) untouched.

## Checks at `ecdd0417`

- `make lint`: exit 0
- `make test`: 6486 passed, 14 skipped
- integration `test_github_entry.py` + `test_update_process.py`: 19 passed
- `openspec validate --specs --strict` and the trial archive: 99 passed, 0 failed
- CI run 46647304365: 27/27 pass, `ci-ok` and the OpenCode smoke included; the earlier red
  OpenCode smoke was caused on `main` and fixed by LAD-343

## Not checked, residual risk

- Live tests (`make test-live`) were not run (paid). `runtime.py` changed only by removing
  the takeover's call in `agent_layers`; low risk.
- The external reviewer did not read the documents, openspec, the integration and
  container tests or `test_doctor.py`; only the local pass covered them.
- Container, UI and the full integration suite ran in CI only.
- A new install, and an upgrade straight from before 0.48.0, add github.com by hand in
  Settings → Git servers (accepted by the human; CHANGELOG Upgrade, docs/install.md).
- The external reviewer is the same model family; its "nothing found" weighs accordingly.
