## 1. The core's rule (red first)

- [x] 1.1 Red tests first, unit (`tests/test_runtime.py` or a new
  `tests/test_runtime_resume_author.py`), a stopped session in a repository with an emptied
  `git_config` and no author of its own:
  - `start_session(..., resume=True)` by hand raises `NoAuthor` (`kind` `no_author`, the
    text, the hint); the session stays stopped and nothing is queued (AC-1).
  - `wait_for_login=True` and `reason=AT_START` resume it; `Started.warnings` has the line of
    D3, loop.log has it, and the supervisor's queue has LADO's message `nobody signs the
    agents' commits` before the human's prompt (AC-3).
  - An unreadable git config: by hand `FolderProblem` `git_refused`; LADO's own warns (D2).
  - With LADO's author, the repository's own `user.name`/`user.email`, a saved git server of
    its remote, or (`project=`) the project's author: both kinds resume with no such warning
    and no message (AC-5).
  Check: the tests fail before 1.2.
- [x] 1.2 `start_session`'s resume branch: `by_lado` of D1 used for the login and the author
  checks; `check_author(repo, old.project)` placed as D2 says; LADO's own keeps the error;
  the warning of D3 is added and logged, and the message of D4 is queued after
  `runs.resume`. Check: 1.1 green.
- [x] 1.3 `resume_at_start` reports the warning line for the session (AC-3). Check: a unit
  test beside the existing `resume_at_start` tests in `tests/test_runtime.py`.
- [x] 1.4 `lado start` of such a stopped session exits 1 with the text and the hint on stderr
  (D6, AC-1). Check: `tests/test_cli.py`.
- [x] 1.5 Existing tests that resume a session where nobody signs: give them an author
  (LADO's or the repository's own), never skip the check. Check: `make test` green.

## 2. The API

- [x] 2.1 `POST /api/sessions/{name}/resume` with nobody signing: 400 with the text, the
  session stays stopped (AC-2). Check: the server's resume tests (`tests/test_server*.py`
  where `/resume` is tested).

## 3. Across processes

- [x] 3.1 Integration test in `tests/integration/test_session_start.py` with the fake agent
  and an emptied git config: `lado start <repo> --name <s> --no-attach --wait-for-login` of
  a stopped session exits 0 with the warning on stderr, and the fake supervisor gets LADO's
  message about the author; `lado start <repo>` by hand exits 1 and the session stays
  stopped (AC-1, AC-3). Check: `uv run pytest -m integration -n auto
  tests/integration/test_session_start.py`.

## 4. The window

- [x] 4.1 `web/src/Launch.tsx`: the Resume window's place check of D5 (`getFolder`, or
  `getProjectLaunch` for a project's session), the note under the fixed Where through
  `placeAuthor`, **Resume <name>** off and `set the commit author` in the footer while
  nobody signs. Build it to the mockup `task/lad-333/mockup-resume-author.html` (AC-4).
  Check: vitest in `web/src/Launch.test.tsx`: a folder's session with `commit_author` none
  shows the note and the button off; a project's session asks `project-launch`, and with its
  author shows no note; Check again finding an author shows `✓ Agents commit as …` and turns
  the button on.
- [x] 4.2 One UI e2e test in `tests/ui/test_launch.py` (or beside the LAD-319 e2e test): a
  stopped session where nobody signs; Resume shows the note and the button off; after LADO's
  author is set by the API, Check again shows `✓ Agents commit as …` and the button is on.
  Screenshots of both states in `build-report`. Check: `uv run pytest -m ui <file>`.
- [x] 4.3 The first-run guide (LAD-311): no `data-guide` element changes; confirm it in
  `build-report`. Check: read the guide's file.

## 5. Docs

- [x] 5.1 `docs/cli.md`: `lado start`'s opening paragraph ("a resume never is" → a resume by
  hand is refused too; LADO's own resume warns and tells the supervisor), and the paragraph
  on LADO's own resume (`--wait-for-login`, the container's start) names the author too.
  `docs/design/ui.md`: the Resume window has the note of a missing author; "The note of a
  missing author" replaces "A resume is never refused for its author (Resume shows no
  note)". `docs/design/modules.md` if it describes `runtime.check_author` as new-session
  only. Check: read them.
- [x] 5.2 CHANGELOG.md, `## 0.49.1 (unreleased)`, Fixed: **Resume no longer brings back a
  team that cannot commit.** Where nobody signs the agents' commits, Resume and `lado start`
  ask for the commit author first; a session LADO resumes by itself keeps running, and its
  supervisor is told. Check: read it.

## 6. Regression run

- [ ] 6.1 `make lint`, `make test`, `make web`, `uv run pytest -m integration -n auto
  tests/integration/test_session_start.py`, `uv run pytest -m ui <changed files>`,
  `openspec validate resume-needs-author --strict`, the trial archive; pull main and check
  conflicts in `runtime.py` and `self_update.py` (lad-321, LAD-332) before the pull request;
  the pull request's CI green, container tests included (AC-6).
