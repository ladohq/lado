## Context

`runtime.check_author(path, project, remote)` (LAD-319) raises `runtime.NoAuthor` where
`commit_authors.in_effect` finds nobody, and `FolderProblem("git_refused")` where git cannot
read its config; only `check_new_session` calls it. `start_session`'s resume branch already
tells a resume by hand from LADO's own for the login: `wait_for_login or reason == AT_START`
skips `check_login`. LADO's messages to a resumed supervisor are queued in the same
`try` block, before the human's first message (`runs.resume`, then `prompt`).

## Decisions

- D1. One test of who resumes: `by_lado = wait_for_login or reason == AT_START`, computed
  once in the resume branch and used by the login check and the author check alike. Why:
  the two must never disagree about what counts as LADO's own resume; `--wait-for-login`
  stays the CLI's mark of it, so an older LADO's `lado update`, which passes that flag to the
  new `lado`, gets the warning, not a refusal.
- D2. The resume branch calls `check_author(repo, old.project)` after the folder and name
  checks (`old.repo != repo`) and before the provider, the same place it has in
  `check_new_session`. A resume by hand lets `NoAuthor` or `FolderProblem` through. LADO's
  own catches both and keeps the error as `unsigned`. Why: one function and one text for
  both paths, with no second copy of the rule; the refusal comes before anything is stored or
  launched, so the session stays stopped as it was.
- D3. With `unsigned` set, LADO's own resume appends one warning to `Started.warnings`:
  `<the error's text>; the session resumed, but its agents cannot commit: set the commit
  author in Settings → Git servers, or run: lado git-server author --name "Your Name" --email
  you@example.com, then stop and resume the session`. Its output already carries the warning
  everywhere it needs to go: `resume_at_start` reports `started.warnings` (docker logs),
  `lado start` prints them on stderr (`lado update`'s output and update.log), and
  `start_session` logs the model's warnings to loop.log, to which this one is added. The text
  ends in "then stop and resume the session" because running agents keep the author they
  started with (`commit_authors.RUNNING_KEEP`); this sharpens the text shown on the card of
  30.11.2026.
- D4. LADO's message to the supervisor is queued with `before_start=True` inside the `try`
  of `start_session` after `runs.resume` and before the human's prompt. Its summary is
  `nobody signs the agents' commits` and its body is the warning of D3 plus `Tell the human;
  until then no agent of this session can commit.` Why: a failed start undoes it as it undoes
  the runs' messages. The message works with every provider. In the Activity tab the human
  sees it under All, and the supervisor tells them in the chat.
- D5. The Resume window asks the session's place who signs it when the window opens: for a
  session of a project, `GET /api/project-launch?project=<id>&repo=<last part of repo>`;
  otherwise `GET /api/folders?path=<repo>`. It shows `AuthorMissing` under the fixed Where
  through the same `placeAuthor` / `unsignedAt` as New session, with the place
  `resume:<name>`. `folderReady` then requires `!resumeUnsigned` for a resume, and the
  footer's missing item is `set the commit author`. Why: the window reuses the API fields
  and the note of LAD-319; a project's author counts only through the project's own check, as
  `in_effect(path, project)` does in the core. A check that fails or answers late shows no
  note and leaves the button as it is today, and the core still refuses (a 400 shown as the
  window's general refusal).
- D6. The CLI needs no change: `lado`'s error path already prints a `NoAuthor`'s hint after
  its text (`cli.main`, the `refusals` of LAD-319). The AC-1 test pins it for a resume.

## Risks

- Tests that resume a session in a repository without an author now fail: they get an
  author (LADO's, or the repository's own config), never a skipped check.
- lad-321 (epic M1) touches `runtime.py`: pull main and check conflicts before the pull
  request.
