## MODIFIED Requirements

### Requirement: LADO's git calls never crash for a missing git

Every place LADO runs git itself SHALL turn "git cannot be run" into its usual error
with the `no_git` text: `lado.git_workspace`'s operations (a `LadoError`), `gitcache._git` (a
`GitError`, so `lado kits add`, `update`, `outdated` and the Kits page refuse with it).
`providers/gitpaths` SHALL read it as "outside git", as it reads any git failure.

#### Scenario: Installing a kit without git
- **WHEN** `lado kits add <url>` runs with no git on PATH
- **THEN** it exits 1 with `lado: git is not installed or not on PATH (...)`, no traceback
