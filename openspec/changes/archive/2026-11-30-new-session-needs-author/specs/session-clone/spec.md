## ADDED Requirements

### Requirement: lado start refuses a clone nobody would sign before the clone

`lado start <git-url>` SHALL refuse, with nothing cloned, when nobody would sign the new
session's commits in the clone (capability commit-authors), judged with the URL as the
clone's remote, so that a saved git server of the URL with an author counts.

#### Scenario: Nobody to sign before the clone
- **WHEN** neither LADO nor git knows an author, no saved git server of the URL has one, and
  `lado start https://github.com/acme/site.git` runs
- **THEN** it exits 1 with the missing author's text and hint, and nothing is cloned

#### Scenario: The URL's server signs
- **WHEN** neither LADO nor git knows an author and the saved git server of the URL has one
- **THEN** the clone is made and the session starts
