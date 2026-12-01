## MODIFIED Requirements

### Requirement: The UI's folder check gives the kind and the hint

`GET /api/folders` SHALL answer 200 for every case of the folder check with `ok: false`,
`problem` (the text), `problem_kind` and `hint` (`{text, command}` or null), and
`problem_kind: null`, `hint: null` for a folder that will do. `FolderInfo.has_commits`
SHALL be removed. A folder that will do SHALL carry `commit_author`, the author its agents'
commits would carry and its source (capability commit-authors), source `none` for nobody.

#### Scenario: Starting with no git is a refusal, not a server error
- **WHEN** `POST /api/sessions` is sent while the server finds no git
- **THEN** it answers 400 with the `no_git` text, never 500

#### Scenario: A folder that will do
- **WHEN** the folder is a repository with a commit and somebody signs its commits
- **THEN** `ok` is true, `problem_kind` and `hint` are null, and the window shows
  `✓ Ready · branch X` under Where

#### Scenario: A folder that will do and nobody signs
- **WHEN** the folder is a repository with a commit and nobody signs its commits
- **THEN** `ok` is true and `commit_author` has source `none`, and the window shows the note
  of a missing author instead of `✓ Ready` (capability new-session-window)
