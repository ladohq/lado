## Context

LAD-312 made `lado.commit_authors.in_effect(path, project_id)` the one answer to "who signs a
commit here" (project → git server of a remote → LADO → git's own config, the repository's
included; source `none` for nobody). Only the places where LADO makes a first commit ask it:
`scratch.check` / `scratch.author_problem`, `setup.make`, and the window's `launch._author`
for `ScratchTarget.author` and `SetupInfo.author`. `runtime.check_new_session` is the one
check of every new session ("A new session is checked whole before its folder is made",
capability session-scratch): `start_session` calls it for a new session, and a fresh start,
a set-up and `lado start <git-url>` call it before they make anything.

## Decisions

- D1. The core's rule lives in `runtime.check_new_session`: after the folder's, the name's,
  the title's and the taken name's checks and before the provider's, it asks `in_effect(path,
  project, remote)` and, for source `none`, raises the refusal of D3. Why: every new session
  passes there, before anything is made, cloned or started; the resume branch of
  `start_session` does not call it, which keeps resumes out (proposal, Out of scope).
- D2. `in_effect` gets an optional `remote: str | None`, a URL counted as one more remote of
  the repository (before the clone exists). `check_new_session` takes it and passes it on;
  `cli._check_new` gives the clone's URL, `server.clones.target_info` too. Why: a clone's
  author may come only from its URL's saved git server; without the URL the check would
  refuse a clone that will be signed.
- D3. The refusal is a `runtime.LadoError` subclass with `kind` `no_author` and a `hint`,
  carrying the text and hint that are today `scratch.NO_AUTHOR` and `scratch.AUTHOR_HINT`.
  The pair moves to where `runtime` can raise it without an import cycle
  (`commit_authors` or `runtime`), and `scratch`, `setup` and `doctor` take it from there:
  one text, never two copies. `lado start` prints it with its hint as it prints other hinted
  refusals; `POST /api/sessions` gives 400 with the text. A git config git cannot read is
  refused as `scratch.author` refuses it (`git cannot read its config: <git's line>`). Why:
  one text for the same fact, in the CLI and the window alike.
- D4. The window's place checks carry the author in effect as the existing model
  `CommitAuthor` (`author`, `source`), as `ProjectRepo.commit_author` already does:
  `FolderInfo.commit_author` for a folder that will do (`ok`; null otherwise),
  `ProjectLaunch.commit_author` for the chosen repository (null without one),
  `CloneTarget.commit_author` for a target a clone or Use this clone may start in (with the
  URL as in D2; null otherwise). Each comes from `in_effect` through one helper beside
  `launch.commit_author` (a git that does not run or cannot read: source `none` there, and
  the start's refusal says why). Why: one model for "who signs" across the API; the window
  needs the author's name for `✓ Agents commit as …`, which a problem's text lacks.
  `ScratchTarget.author` and `SetupInfo.author` stay as they are (no reason to churn them).
- D5. The window: source `none` shows `AuthorMissing` in `FolderNotes` in place of the `✓
  Ready` part of the place line (the line keeps `Branch X` and a stopped session's part), under
  the Project way's repository, and under Clone into; the start is off and the footer adds
  `set the commit author` (as for a set-up). `AuthorMissing.check` becomes the place's own
  check: the folder's `GET /api/folders`, the project's `GET /api/project-launch`, the clone's
  `GET /api/clone-target`, each answering the `commit_author` of D4; a new folder and a
  set-up keep `outsideAuthor`. Found: the note gives way to `✓ Ready · branch X` and
  `KnownAuthor`. The window's `signer` is cleared when the place changes, so an author found
  for one place never turns on another's start. Why: the author of a repository may come from
  its own git config or its server, which `outsideAuthor` (LADO's or git's global) cannot see.
- D6. Resume is untouched: the Resume window and the resume API do not show or ask. A
  stopped session's place shown in New session still gets the note for a new session there.
  Why: the task keeps resume for the human's decision at `design_ok`.
- D7. Tests by layer: the core rule and D2 as unit tests (`tests/test_commit_authors.py`,
  the runtime's start tests, `tests/test_cli.py` for `lado start` and the clone), the API
  fields as unit tests of the server (`tests/test_server*.py`), the window's logic as vitest
  (`web/src/Launch*.test.tsx`), and one UI e2e test for the note and the off button on a
  recent repository with nobody, turning Ready after an author is set. An integration test is
  not needed: the rule crosses no process (no tmux, hook or MCP); the refusal comes before
  any of them. Every test with nobody signing uses `git_config` emptied and a repository
  without its own author, as LAD-313's tests do. Why: the lowest layer that can catch each bug
  (AGENTS.md, Testing).
- D8. A patch (0.49.1): a fix; three read-only API fields and no MCP tool, CLI option or
  schema change. Why: AGENTS.md's versions rule, as LAD-313.
