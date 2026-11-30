## 1. The core's rule (red first)

- [x] 1.1 Red tests first: in `tests/test_runtime.py` (or the start tests beside it), a new
  session in a repository with an emptied `git_config` and no author of its own is refused
  with `kind` `no_author`, the text and the hint, and no session is stored; it starts with
  LADO's author, the repository's own `user.name`/`user.email`, a saved git server of its
  remote with an author, and (`project=`) the project's author (AC-1). A stopped session there
  resumes (AC-6). Check: the tests fail before 1.2–1.3.
- [x] 1.2 `commit_authors.in_effect(path, project_id=None, remote=None)`: `remote` counts as one
  more remote URL of the repository (D2). Check: `tests/test_commit_authors.py`, a folder that
  does not exist with a `remote` on a saved server with an author gives that author, source
  `server`.
- [x] 1.3 The refusal of D3: the text and hint of `scratch.NO_AUTHOR` / `AUTHOR_HINT` moved to
  where `runtime` raises them without a cycle, `scratch`, `setup` and `doctor` take them from
  there; `runtime.check_new_session(..., remote=None)` asks `in_effect` after the name checks
  and before the provider's (D1); an unreadable git config refused as `scratch.author` does.
  Check: 1.1 green; the existing tests of `scratch`, `setup`, `doctor` green.
- [x] 1.4 `cli._check_new` passes the clone's URL as `remote`; `lado start` prints the
  refusal's hint (AC-1, AC-3). Check: `tests/test_cli.py`: `lado start <repo>` with nobody
  exits 1 with the text and hint; `tests/test_clone.py` (or the CLI's clone tests): `lado start
  <url>` with nobody refuses and clones nothing, with the URL's saved server's author it
  clones.

## 2. The API

- [x] 2.1 `POST /api/sessions` (`kind` folder and project) with nobody: 400 with the text, no
  session (AC-2). Check: `tests/test_server_launch.py` / `tests/test_server_project_launch.py`.
- [x] 2.2 `FolderInfo.commit_author`, `ProjectLaunch.commit_author`, `CloneTarget.commit_author`
  (`CommitAuthor`, D4) from one helper in `server/launch.py`; `make web-types` and both
  generated files committed (AC-4). Check: unit tests in `tests/test_server_launch.py`,
  `tests/test_server_project_launch.py`, `tests/test_server_clones.py`: source `none` with
  nobody, the author and source with LADO's or the repository's own; `make web` green.

## 3. The window

- [x] 3.1 `LaunchWhere.tsx` `FolderNotes`, the Project way in `Launch.tsx` and Clone into: the
  note of D5 in place of `✓ Ready`, the start off, the footer's `set the commit author`;
  `AuthorMissing.check` asks the place's own check; `signer` cleared when the place changes
  (AC-5). Build to the mockup `task/lad-319/mockup-existing-place-author.html`. Check: vitest in
  `web/src/Launch.test.tsx` / `LaunchWhere.test.tsx` / `LaunchProject.test.tsx`: the note and
  the off button for each of the three places, found after Check again, another place after a
  found author.
- [x] 3.2 One UI e2e test in `tests/ui/test_launch.py` (or `test_commit_author_pages.py`): a
  recent repository with nobody shows the note, the start off and the footer item; after LADO's
  author is set by the API, Check again shows `✓ Ready` and the start is on. Screenshots of the
  three places and the found state in `build-report`. Check: `uv run pytest -m ui
  tests/ui/<file>`.
- [x] 3.3 The first-run guide (LAD-311): no `data-guide` element changes; confirm in
  `build-report` that no hint needs a change. Check: read the guide's file.

## 4. Docs

- [x] 4.1 `docs/design/ui.md`: New session window — a folder's line (`✓ Ready` only when
  somebody signs; the note otherwise), the Project way and Clone from URL; "The note of a
  missing author" lists the new places and says Check again asks the place's own check.
  `docs/cli.md`: `lado start` refuses a new session nobody signs, with the hint; a clone judged
  by its URL. Check: read them.
- [x] 4.2 CHANGELOG.md, `## 0.49.1 (unreleased)`, Fixed: **New session no longer starts a team
  that cannot commit.** In a repository, a project's repository or a clone where nobody signs
  commits, the window and `lado start` now ask for the commit author first, as for a new
  folder. Check: read it.

## 5. Regression run

- [ ] 5.1 `make lint`, `make test`, `make web`, `uv run pytest -m ui <changed files>`,
  `openspec validate new-session-needs-author --strict`, the trial archive; any test that
  starts a session in a repository without an author fixed by giving it one (not by skipping
  the check); the pull request's CI green, container tests included (AC-7).
