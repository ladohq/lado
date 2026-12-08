# artifact-files Specification

## Purpose
Where an agent's artifact may take its file from: the folders of the agent that
`write_artifact` reads a path in, and how a path outside them is refused.

## Requirements

### Requirement: An artifact's file comes from the agent's own folders

`write_artifact` with `file` SHALL resolve the path (relative to the folder LADO started
the agent in, links followed) before it reads it, and SHALL take it only when it lies inside
that folder or the agent's temporary folder. For a worker that folder is its worktree, for
a worker of a flow run the run's worktree, for the supervisor the session's repository.

#### Scenario: A relative path in the worktree
- **WHEN** worker w1 calls `write_artifact(name="report", file="out/report.md")` and the
  file is in its worktree
- **THEN** the artifact is written from that file, as before

#### Scenario: An absolute path inside
- **WHEN** w1 passes the absolute path of a file in its worktree
- **THEN** the artifact is written

#### Scenario: The temporary folder
- **WHEN** w1 passes a file of its `$TMPDIR`, the temporary folder LADO made for it
- **THEN** the artifact is written

#### Scenario: A run's shared worktree
- **WHEN** two workers of one flow run work in the run's worktree and one of them passes a
  file the other made there
- **THEN** the artifact is written

### Requirement: A file outside the agent's folders is refused with the rule

A path that resolves outside the agent's folders SHALL be refused before it is read, with an
error naming the path as given, where it resolves when that differs, the agent's folders and
LADO's folder, and saying that `write_artifact` takes files only from those folders; nothing
SHALL be written.

#### Scenario: An absolute path elsewhere
- **WHEN** w1 passes `/etc/hosts`
- **THEN** the call fails with "/etc/hosts is outside your folders: write_artifact takes a
  file only from the folder LADO started you in (<its worktree>) or your temporary folder
  (<its TMPDIR>), never from LADO's own folder (<LADO_HOME>); copy a file from elsewhere,
  such as a skill's template, into your temporary folder first"

#### Scenario: A way out by `..`
- **WHEN** w1 passes `../../secret.txt`, a file outside its worktree
- **THEN** the call fails with that message, the path followed by where it resolves

#### Scenario: A link that leads outside
- **WHEN** w1's worktree holds `notes.md`, a link to a file outside, and w1 passes
  `notes.md`
- **THEN** the call fails with that message, naming where the link leads

#### Scenario: A file of a skill's folder
- **WHEN** an agent passes a file of one of its skills' folders, which is neither its
  working folder nor its temporary folder
- **THEN** the call fails with that message, whatever kind of kit the skill comes from

### Requirement: LADO's folder is never an artifact's source

A path that resolves inside `LADO_HOME` SHALL be refused with the same error even when the
agent's folder contains `LADO_HOME`: LADO's database, the agents' config folders (the
agent's own included) and the artifacts' store are never read as an artifact's file.

#### Scenario: LADO's database
- **WHEN** an agent passes the absolute path of `LADO_HOME/lado.db`
- **THEN** the call fails with the error that names its folders and LADO's folder

#### Scenario: LADO's folder inside the supervisor's repository
- **WHEN** `LADO_HOME` lies inside the session's repository and the supervisor passes a file
  of `LADO_HOME`
- **THEN** the call fails with the same error

### Requirement: The tool and the kits guide state where files come from

The description of the MCP tool `write_artifact` SHALL say that `file` is taken only from
the folder LADO started the agent in or its temporary folder, never from LADO's own folder,
and that a file from elsewhere is copied into the temporary folder first. docs/kits.md SHALL
give kit authors the same rule where it describes skills.

#### Scenario: An agent reads the tool list
- **WHEN** an agent's CLI lists LADO's tools
- **THEN** `write_artifact`'s description states that rule

#### Scenario: A kit author reads the guide
- **WHEN** an author reads the Skills part of docs/kits.md
- **THEN** it says that a skill attaches a file from the agent's worktree or `$TMPDIR` and
  copies one from its own folder there first

### Requirement: In server mode the agent's side reads an artifact's file

In `server` mode the front of `lado mcp` SHALL resolve and check `write_artifact`'s `file`
by the same rule and with the same errors as the default mode, read it on the agent's
side and send its bytes with the call; `lado server` SHALL never open the file, and SHALL
check the resolved path by the same rule before it writes the artifact. The tool's
parameters SHALL be the same in both modes.

#### Scenario: A file of the worktree
- **WHEN** a `server`-mode worker calls `write_artifact(name="report",
  file="out/report.md")` and the file is in its worktree
- **THEN** the artifact is written with the file's bytes and media type, as in the default
  mode

#### Scenario: A file outside
- **WHEN** a `server`-mode worker passes `/etc/hosts`
- **THEN** the call fails with the default mode's error, and nothing of the file is sent
  to the server

#### Scenario: A file over the limit
- **WHEN** a `server`-mode worker passes a file of its worktree larger than an artifact
  may be
- **THEN** the call fails with the default mode's size error before the file is read
