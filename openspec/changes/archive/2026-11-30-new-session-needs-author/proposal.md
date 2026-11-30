Task: LAD-319

## Why

Symptom (found in the manual check of 0.49.0rc1, 26.11.2026): when neither LADO nor git
knows a commit author, New session for a new folder shows the note `Agents need a name and
email to sign their commits, and none is set yet.` and keeps its start button off. Opened on
a folder that is already a repository (a recent place, a typed path), it shows `✓ Ready ·
branch main` and **Start in <folder>** is on: the session starts, its agents cannot commit,
and the human is not told. `lado start <repo>`, `lado start --project`, `lado start
<git-url>` and `POST /api/sessions` start it the same way.

Cause: LAD-312 put the question "who signs the commits here" (`lado.commit_authors.in_effect`,
source `none`) only where LADO makes a repository's first commit itself: a fresh start, a
plain folder's set-up, a project's repository made from scratch (`scratch.check`,
`setup.make`, `launch._author`). A start in a repository that is there makes no commit of
LADO's, so nothing asks; the folder check (`GET /api/folders`), the Project way
(`GET /api/project-launch`) and the clone's target check (`GET /api/clone-target`) carry no
author, and `runtime.check_new_session`, the one check of every new session, does not ask
either.

Decision of the human (30.11.2026): one rule for every way of starting a new session: when
nobody signs the agents' commits there, show the same note and do not start; it starts once
an author is set in Settings → Git servers, in the project, on the repository's git server,
or in git (the repository's own config too).

Options weighed:

- A (taken): the core refuses a new session where nobody signs, in `runtime.check_new_session`
  (which `start_session`, a fresh start, a set-up and `lado start <git-url>` already call
  before they make anything); the window's place checks carry the author in effect, and the
  window shows the note of a missing author for a repository, a project's repository and a
  clone as it does for a new folder. Long-term cost: one more check in one function, three
  API fields of one existing model (`CommitAuthor`), the note reused; the rule then has one
  home in the core and the UI only shows it.
- B: the UI alone shows the note and keeps the button off; the core starts as now. Cheaper,
  but `lado start` and the API keep the silent failure, and the window and the core judge
  differently (against "No silent drops" and "One source of truth").
- C: keep starting, with a warning (`⚠ agents cannot commit`) in the window and in `lado
  start`'s output. It informs but lets a team start that cannot deliver its work; the human
  chose to refuse.

## What Changes

- A new session (`lado start <folder>`, `lado start --project <id> --repo <name>`, `lado start
  <git-url>`, `lado start --new`, `POST /api/sessions` of every `where` kind) is refused when
  nobody signs its agents' commits (`in_effect` source `none`): the text `nobody signs the
  agents' commits: LADO has no commit author and git has no user.name or user.email` and the
  hint `Set the commit author in Settings → Git servers, or run: lado git-server author --name
  "Your Name" --email you@example.com`, the same pair a fresh start gives today; nothing is
  made, cloned or started. `lado start <git-url>` judges the clone-to-be with the URL as its
  remote, so the URL's git server's author counts, before the clone.
- The New session window shows the note of a missing author (`AuthorMissing`) for a folder
  that is a repository, a project's repository (Project… and a recent one) and Clone from URL,
  in place of `✓ Ready`, with the start button off and the footer's `set the commit author`;
  Check again, and the window's coming back to the front, ask the place's own check again;
  once somebody signs, `✓ Ready · branch X` comes back with `✓ Agents commit as <name>
  <<email>>.` (mockup `task/lad-319/mockup-existing-place-author.html`).
- The API: `FolderInfo`, `ProjectLaunch` and `CloneTarget` get `commit_author`
  (`CommitAuthor`: the author and its source) for a place that is or will be a repository.
- docs/design/ui.md (New session window, the note of a missing author), docs/cli.md
  (`lado start`), the specs commit-authors, new-session-window, session-folder and
  session-clone; a CHANGELOG.md line under `## 0.49.1 (unreleased)`, Fixed.
- A patch: a fix of a defect users see; no MCP tool, no CLI option, no schema change (the
  API's new fields are read-only additions).

## Scope

- `src/lado/commit_authors.py` (`in_effect` takes a clone's URL), `src/lado/runtime.py`
  (`check_new_session` asks), `src/lado/scratch.py` (its text and hint shared, not copied),
  `src/lado/cli.py` (`_check_new` passes the URL), `src/lado/server/launch.py`,
  `src/lado/server/clones.py`, `src/lado/server/models.py`, `web/openapi.json`,
  `web/src/api.gen.ts`, `web/src/Launch.tsx`, `web/src/LaunchWhere.tsx`,
  `web/src/AuthorMissing.tsx`; tests at the layers named in `tasks.md`; the documents above.

## Out of scope

- **Resuming a stopped session** (Resume, `POST /api/sessions/{name}/resume`, `lado start` of a
  stopped session, LADO's own resumes at its start and after `lado update`): not refused and
  shows no note; the task leaves it to the human, asked at `design_ok` (design, "Questions for
  the human"). Reason: a resume LADO makes by itself must not stop on a check the human cannot
  answer then.
- **Workers a running session spawns**: they start in a session already started; a session
  started before this change keeps going. Reason: the rule is the start's.
- **`GIT_AUTHOR_*` / `GIT_COMMITTER_*` of the agents' environment**, which could sign where
  `in_effect` sees nobody: the check follows `in_effect`, as a fresh start does since LAD-312,
  and the launch keeps warning of them. Reason: one rule with the fresh start; a human who
  signs only by those variables is rare and sets an author once.
- **Author fields in the window**: the note leads to Settings, as for a new folder (LAD-312).
- **A project's Add repository → Clone**: it makes no session; its start goes by the Project
  way, which this change covers.
- **`lado doctor`**: it already warns `no LADO commit author and no user.name or user.email:
  agents cannot commit`.

## Acceptance criteria

- AC-1: With no project, server, LADO or git author (the repository's own config included),
  `lado start <repo>` exits 1 with the text and the hint above and starts nothing; with an
  author from any of these layers it starts as before.
- AC-2: `POST /api/sessions` with `where: {kind: "folder"}` (and `kind: "project"`) in such a
  repository answers 400 with that text, and no session is stored.
- AC-3: `lado start <git-url>` with nobody signing refuses before the clone, nothing cloned;
  when only the URL's saved git server has an author, it clones and starts.
- AC-4: `GET /api/folders` for a repository, `GET /api/project-launch` for the chosen
  repository and `GET /api/clone-target` give `commit_author` with source `none` when nobody
  signs and with the author and its source otherwise.
- AC-5: The New session window on a recent folder that is a repository, on a project's
  repository and on Clone from URL shows the note of a missing author instead of `✓ Ready`,
  the start button off and `To start: set the commit author`; after an author is set
  elsewhere, Check again (or the window's coming back to the front) shows `✓ Ready · branch X`
  and `✓ Agents commit as <name> <<email>>.`, and the button is on.
- AC-6: A resume of a stopped session is not refused for the author (until the human decides
  otherwise at `design_ok`).
- AC-7: `make lint`, `make test`, the changed integration and UI test files with their
  markers, `make web`, `openspec validate new-session-needs-author --strict`, the trial
  archive; the pull request's CI green.

## Impact

- Users: a team no longer starts where it cannot commit; the window and `lado start` say why
  and where to set the author. A human with an author anywhere sees no change.
- API: three read-only fields. No schema migration.
- Specs: commit-authors, new-session-window, session-folder, session-clone.
