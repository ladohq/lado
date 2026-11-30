# LAD-319 new-session-needs-author: review report

Pull request #380 `hotfix/lad-319-new-session-needs-author` → `main`. Scale: hotfix,
review precision, local pass at breadth. Head reviewed: `c6af6e60`. A new session that
nobody would sign commits for (`commit_authors.in_effect` finds no author) is refused for
every way of starting, not only for a new folder: an existing repository, a recent place,
a project's repository and a clone by URL. The core refuses in `runtime.check_new_session`
with the one text of the note (`lado start`, `POST /api/sessions`), and New session shows
that note instead of "✓ Ready" with the start button off. Resuming a session is not
refused.

The local pass was broad although the change is a hotfix: the diff changes the core's
start logic and every path to it (CLI, API, the window).

## Rounds

1. Local, breadth (spec, tests, silent failures, comments, types, general, AGENTS.md's
   architecture), `origin/main (0ef27aa4)..c6af6e60`: no finding.

External 1, Claude Code GitHub Action (request 13:01:56Z, "Claude finished" 13:02:56Z):
every risky file read (`runtime.py`, `commit_authors.py`, `cli.py`, `server/launch.py`,
`server/clones.py`, `server/app.py`, `Launch.tsx`, `LaunchWhere.tsx`); tests, docs and
openspec not read externally (read locally). Four findings, answered on the pull request.

External rounds used: 1 of 1.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| E1 | The author note for a project's repository with a stopped session ignores resume, so the window is stricter than the server | — | refuted: starting there makes a new session with a free name, checked as a new session; resume goes through the Resume window |
| E2 | An author once found stays until the place changes, even if it is removed in Settings afterwards | minor | declined: rare, and the core still refuses loudly (400 with the text), as the new folder's signer does since LAD-312 |
| E3 | `project_launch` reads git config and the servers on every call | — | refuted: one `git config` per check, as `ProjectRepo.commit_author` already does |
| E4 | With an unreadable git config the window says "set the commit author" while the start says git cannot read its config | minor | declined: design decision D4, named in "Deliberately not done" |

## Checks

`make lint` green; `make test` 6445 passed, 14 skipped; the PR's integration files 11
passed; `tests/ui/test_launch.py` 52 passed; vitest `Launch.test.tsx` 254 passed;
`openspec validate --strict`, the specs and the trial archive green; CI on `c6af6e60`
27/27 including `ci-ok`.

## Not checked

- No live run (paid); `src/lado/runtime.py` changed (`check_new_session`).
- Resuming a session without an author is not checked (out of scope, a question for the
  human).
- `GIT_AUTHOR_*` in the agents' environment do not count as an author: a user who signs
  only with them is now refused (accepted by the design).

## Found on the way

Nothing.
