## ADDED Requirements

### Requirement: A new session starts only where somebody signs its commits

A new session SHALL be refused, before anything is made, cloned or started, with the
session-scratch capability's text and hint of a missing author when nobody signs its agents'
commits by "The commit author follows one order": `lado start` of a folder, a project's
repository, a git URL or `--new`, and `POST /api/sessions` of every `where` kind. A clone not
made yet SHALL be judged with its URL as its remote.

#### Scenario: A repository nobody signs
- **WHEN** neither LADO nor git knows an author, `~/workspace/webapp` is a repository whose
  own config has no `user.name`, and the human runs `lado start ~/workspace/webapp`
- **THEN** it exits 1 with `nobody signs the agents' commits: LADO has no commit author and
  git has no user.name or user.email` and the hint naming Settings → Git servers and `lado
  git-server author --name "Your Name" --email you@example.com`, and no session is stored

#### Scenario: An author from any layer
- **WHEN** the same repository gets an author by LADO's author, by its own `git config
  user.name`/`user.email`, by a saved git server of its remote, or, for a session of the
  project `shop`, by the project's author
- **THEN** the session starts as before

#### Scenario: The API refuses as the CLI does
- **WHEN** nobody signs at the repository and `POST /api/sessions` gets `where: {kind:
  "folder", path}` or `where: {kind: "project", project, repo}`
- **THEN** it answers 400 with the same text, and no session is stored

#### Scenario: A clone whose server has the author
- **WHEN** neither LADO nor git knows an author, the saved git server `https://git.test:8443`
  has the author `Ivan Petrov <ivan.petrov@corp.ru>`, and the human runs `lado start
  https://git.test:8443/team/api.git`
- **THEN** the clone is made and the session starts

### Requirement: A resume is not refused for its commit author

A resume of a stopped session SHALL NOT be refused because nobody signs its agents' commits.

#### Scenario: A resume is not refused
- **WHEN** nobody signs at the folder of the stopped session `webapp` and the human resumes it
- **THEN** it resumes as before
