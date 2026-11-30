## ADDED Requirements

### Requirement: Kilo and OpenCode reach their temporary folder without asking

LADO SHALL allow a Kilo or OpenCode agent its own temporary folder as an outside folder, in
every permission mode and for a read-only agent, so the CLI asks no outside-folder question
for it; the mode's rules for edits and commands SHALL apply there as in the working folder,
and every other outside folder SHALL be asked about as before.

#### Scenario: A file copied into the temporary folder
- **WHEN** a Kilo worker of a session started without `--permission-mode` writes
  `$TMPDIR/report.md` and attaches it with `write_artifact`
- **THEN** the CLI asks no question, the worker never stands `waiting`, and the artifact is
  written

#### Scenario: Every mode
- **WHEN** a Kilo or OpenCode agent is launched in any of its permission modes, or with a
  read-only role
- **THEN** its config allows its temporary folder beside `LADO_HOME` and its read folders,
  and the mode's other rules are as before

#### Scenario: Another outside folder
- **WHEN** a Kilo agent in the default mode writes into a folder outside its working folder,
  its temporary folder and `LADO_HOME`
- **THEN** the CLI asks the human, as before
