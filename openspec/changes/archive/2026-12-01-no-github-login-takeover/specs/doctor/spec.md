## MODIFIED Requirements

### Requirement: lado doctor names the GitHub login outside LADO

`lado doctor` SHALL print `[warn] GitHub login outside LADO: <names> set but not used:
github.com takes its token from Settings → Git servers` while a layer or a project's
secret sets a GitHub variable, never a value; `[info]` that `gh`'s own login is not used
while `gh` is logged in, adding `: add github.com in Settings → Git servers` while no
github.com server is saved (not when lado.db is of another schema, unread); no line otherwise. The exit status SHALL not change.

#### Scenario: The outside folder and a project
- **WHEN** `/run/secrets/GH_TOKEN` is set and project `shop` has the secret `GH_TOKEN`
- **THEN** doctor prints `[warn] GitHub login outside LADO: GH_TOKEN in /run/secrets,
  GH_TOKEN of project shop set but not used: github.com takes its token from Settings → Git
  servers`

#### Scenario: gh logged in
- **WHEN** `gh auth status` says it is logged in to github.com and github.com is saved
- **THEN** doctor prints `[info] GitHub login outside LADO: the GitHub CLI's own login is
  not used by agents`

#### Scenario: gh logged in, github.com not saved
- **WHEN** `gh auth status` says it is logged in to github.com and no github.com server is
  saved
- **THEN** doctor prints `[info] GitHub login outside LADO: the GitHub CLI's own login is
  not used by agents: add github.com in Settings → Git servers`

#### Scenario: None
- **WHEN** no GitHub variable is set and `gh` is not logged in
- **THEN** doctor prints no `GitHub login outside LADO` line

## REMOVED Requirements

### Requirement: lado doctor names the takeover of the GitHub login

**Reason**: The takeover of the GitHub login is removed (#9605): there is nothing to name.
**Migration**: None; the `GitHub login outside LADO` lines stay.
