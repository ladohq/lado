Task: LAD-333

## Why

Symptom: since LAD-319 a new session does not start where nobody signs its agents' commits
(`lado.commit_authors.in_effect`, source `none`), but a stopped session there resumes
without a word: the Resume window shows no note, `POST /api/sessions/{name}/resume` and
`lado start` of a stopped session resume it, and its agents cannot commit. The human learns
it only when the first commit fails.

Cause: LAD-319 put the question "who signs the commits here" into
`runtime.check_new_session`, which only a new session passes; `start_session`'s resume
branch does not call `runtime.check_author`, on purpose (change new-session-needs-author,
Out of scope): a resume LADO makes by itself, at the container's start or after `lado
update`, must not stop on a check the human cannot answer then. The question for the human
was left open; the living spec commit-authors says "A resume is not refused for its commit
author".

Decision of the human (30.11.2026, option b, and the card of 30.11.2026): a resume the human
asks for (the Resume window, `POST /api/sessions/{name}/resume`, `lado start` of a stopped
session) is refused with the same text and hint as a new session, and the Resume window
shows the same note of a missing author with its button off; a resume LADO makes by itself
is not refused but warns loudly: a line in its output and a message from LADO to the
session's supervisor, who tells the human in the chat.

Options weighed:

- A (taken): one check, `runtime.check_author`, asked in the resume branch too; who resumes
  decides only what a missing author does: a refusal by hand, a warning and LADO's message
  for LADO's own resume (the same split the login check already makes). The Resume window
  asks the place's own check (`GET /api/folders`, `GET /api/project-launch`) as New session
  does and reuses `AuthorMissing`. Long-term cost: one branch in `start_session`, one
  message text, a few lines in the window; the rule keeps one home in the core.
- B: refuse every resume, LADO's own too. Cheapest, but a container that restarts or an
  update leaves every unsigned session stopped with a line in `docker logs` the human may
  never read (against "No silent drops" in spirit: the team just disappears).
- C: never refuse, warn everywhere. Keeps today's silent failure for the human who presses
  Resume, against the human's decision and against how a new session behaves.

## What Changes

- A resume by hand is refused where nobody signs its agents' commits: `lado start` of a
  stopped session exits 1 with `nobody signs the agents' commits: LADO has no commit author
  and git has no user.name or user.email` and the hint `Set the commit author in Settings →
  Git servers, or run: lado git-server author --name "Your Name" --email you@example.com`;
  `POST /api/sessions/{name}/resume` answers 400 with the text; the session stays stopped
  and nothing is queued or started.
- LADO's own resume (at the container's start, `runtime.AT_START`, and `lado update`'s
  `lado start --wait-for-login`) goes on: it adds a warning to its output (the container's
  `docker logs` line, `lado update`'s output and update.log, the session's loop.log) and
  queues a message from LADO to the supervisor that its agents cannot commit and what the
  human must do.
- The Resume window asks who signs at the session's place when it opens: where nobody does,
  the note of a missing author stands under Where, **Resume <name>** is off and the footer
  reads `To start: set the commit author.`; Check again and the window's return to the
  front ask again, and a found author shows `✓ Agents commit as <name> <<email>>.` and turns
  the button on (mockup `task/lad-333/mockup-resume-author.html`).
- docs/cli.md (`lado start`, LADO's own resume), docs/design/ui.md (the Resume window, the
  note of a missing author), the specs commit-authors and new-session-window; a
  CHANGELOG.md line under `## 0.49.1 (unreleased)`, Fixed.
- A patch: a fix of a defect users see; no MCP tool, no CLI option, no API field, no schema
  change.

## Scope

- `src/lado/runtime.py` (the resume branch of `start_session`; the warning and LADO's
  message), `web/src/Launch.tsx` (the Resume window's check and note); tests at the layers named in
  `tasks.md`; the documents above.

## Out of scope

- **`self_update.py`**: `lado update` already runs `lado start --wait-for-login` and passes
  its output on; nothing there changes. Reason: the flag already means "LADO resumes by
  itself" for the login check, and an older LADO's update calls the new `lado` with it.
- **A warning on the session's page** (a lasting notice in the UI after LADO's own resume):
  decided against by the human (card of 30.11.2026, option c). Reason: a new UI element to
  keep in step with the author for a rare case; the supervisor's message reaches the chat.
- **Workers a running session spawns** without an author: the rule is the start's and the
  resume's, as in LAD-319.
- **`GIT_AUTHOR_*` / `GIT_COMMITTER_*` of the agents' environment**: the check follows
  `in_effect`, as a new session's does since LAD-319.
- **New API fields**: the Resume window reuses `FolderInfo.commit_author` and
  `ProjectLaunch.commit_author` of LAD-319.

## Acceptance criteria

- AC-1: With no project, server, LADO or git author (the repository's own config included),
  `lado start <repo>` of a stopped session there exits 1 with the text and the hint, and the
  session stays stopped with nothing queued; with an author from any of these layers it
  resumes as before.
- AC-2: `POST /api/sessions/{name}/resume` of such a session answers 400 with the text, and
  the session stays stopped.
- AC-3: `lado start --wait-for-login` of such a session (as `lado update` runs it) exits 0,
  prints the warning on stderr, and the supervisor gets LADO's message about the author;
  `runtime.resume_at_start` resumes it and reports the warning in its line for the session.
- AC-4: The Resume window of such a session (a folder's and a project's) shows the note of a
  missing author under Where, **Resume <name>** off and `To start: set the commit author.`;
  after an author is set elsewhere, Check again (or the window's return to the front) shows
  `✓ Agents commit as <name> <<email>>.` and the button is on.
- AC-5: With an author, neither a resume by hand nor LADO's own shows a note, a warning or
  LADO's message about the author.
- AC-6: `make lint`, `make test`, the changed integration and UI test files with their
  markers, `make web`, `openspec validate resume-needs-author --strict`, the trial archive;
  the pull request's CI green.

## Impact

- Users: Resume no longer brings back a team that cannot commit without saying so; a
  session LADO resumes by itself keeps running and its supervisor tells the human what to
  set.
- No API, CLI option or schema change.
- Specs: commit-authors, new-session-window.
