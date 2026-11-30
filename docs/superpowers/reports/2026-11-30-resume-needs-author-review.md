# LAD-333 resume-needs-author: review report

Pull request #382 `fix/lad-333-resume-needs-author` → `main`. Scale: tweak, review
precision, local pass at breadth. Head reviewed: `1d9c362e`, base `origin/main` `bf4d0bd1`.
A resume the human asks for (the Resume window, `POST /api/sessions/{name}/resume`,
`lado start` of a stopped session) is refused where nobody signs the agents' commits, with
the text and hint of a new session (LAD-319); LADO's own resume (the container's start,
`lado update`'s `lado start --wait-for-login`) goes on, warns in its output and loop.log
and queues LADO's message to the supervisor. One check, `runtime.check_author`, and one
mark of LADO's own resume, `by_lado`, serve the login and the author checks alike. The
Resume window shows the note of a missing author with its button off.

The local pass was broad although the change is a tweak: the diff changes the core's
`runtime.start_session`.

## Rounds

1. Local, breadth (spec, tests, silent failures, comments and docs, general, AGENTS.md's
   architecture; types skipped: no new types), `bf4d0bd1..1d9c362e`: one minor finding.

External 1, Claude Code GitHub Action (request 16:57:58Z, "Claude finished" 16:58:49Z):
read only the diff of `runtime.py` and `Launch.tsx` ("Risky code not fully read");
`runtime.py` as a whole and the tests were read locally. Three findings, all refuted.

External rounds used: 1 of 1.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| F1 | The Resume window of a project's session asks `GET /api/project-launch`; when the project or its repository is gone, the server falls back to another repository, so the window may show a note (or "✓ Agents commit as …") for another place | minor | declined: the core still refuses the resume when the repository is not found; a fix needs a new vitest; the human decides at the merge gate |
| E1 | `except (NoAuthor, FolderProblem)` is wider than `git_refused` | — | refuted: `check_author` raises only `NoAuthor` and `FolderProblem("git_refused")`, both named in D2; `test_an_unreadable_git_config_at_a_resume` pins the path |
| E2 | Whether LADO's message to the supervisor is undone on a failed start is unchecked | — | refuted: `state.fail_resume` removes LADO's undelivered messages, as it does the runs' messages |
| E3 | The joined text `"{why}; the session resumed…"` may read awkwardly | — | refuted: `NO_AUTHOR` ends without a full stop; the whole line is pinned in unit and integration tests |

No blocker, no important finding.

## Checks

`make lint` green; unit tests of the changed files (`test_runtime.py`,
`test_runtime_projects.py`, `test_cli.py`, `test_server_launch.py`) 760 passed;
`openspec validate resume-needs-author --strict` valid; CI on `1d9c362e` 27/27, `ci-ok`
green, container and smoke included. Not run locally (CI runs them): the full `make test`,
the integration and UI files, `make web`, the trial archive.

## Residual risk

- The external reviewer read only the diff of two files.
- Live tests were not run although `src/lado/runtime.py` changes.
- `lado update` → `lado start --wait-for-login` is covered by an integration test, not by
  a real update.

## Found on the way

None.
