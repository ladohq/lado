## ADDED Requirements

### Requirement: lado doctor checks that LADO's folder is closed

`lado doctor` SHALL have a check `LADO's folder`, after the `LADO` line and the `lado.db`
line when there is one, that reads `LADO_HOME`'s owner and mode and changes nothing: `OK`
with `<path>, closed to other users` when its group and others have no permission; when
they have some and the process's user owns it, `WARN` with `<path> is open to other users
(mode <mode>)` and the hint `close it: chmod 700 <path> (lado start does it too)`, the path
quoted for the shell.

#### Scenario: A closed folder
- **WHEN** `LADO_HOME` is the user's at mode `700`
- **THEN** the line is `[ok  ] LADO's folder: <path>, closed to other users`

#### Scenario: The user's open folder
- **WHEN** `LADO_HOME` is the user's at mode `755`
- **THEN** the line is `[warn]` with `is open to other users (mode 755)` and the hint
  `close it: chmod 700 <path> (lado start does it too)`, and doctor leaves the mode `755`

### Requirement: lado doctor makes no LADO folder

When `LADO_HOME` is not there, the `LADO's folder` check SHALL be `OK` with `<path>, not
made yet: LADO makes it closed to others`, and `lado doctor` SHALL NOT make it for the check.

#### Scenario: No folder yet
- **WHEN** `LADO_HOME` is not there and the human runs `lado doctor`
- **THEN** the line is `[ok  ] LADO's folder: <path>, not made yet: LADO makes it closed to
  others`

### Requirement: lado doctor names another user's open folder

When `LADO_HOME` is open to its group or others and another user owns it, the `LADO's
folder` check SHALL be `WARN` with `<path> belongs to <owner>, not to you: LADO leaves it as
it is, and other users may read it` and the hint `make it yours and close it: sudo chown
<user> <path> && chmod 700 <path>, or set LADO_HOME to a folder of your own`; `<owner>` and
`<user>` are account names, a uid number when the account has none, the path quoted for the
shell.

#### Scenario: Another user's open folder
- **WHEN** `LADO_HOME` belongs to `alice`, is `755`, and `bob` runs `lado doctor`
- **THEN** the line is `[warn]` naming `alice`, and the hint is `make it yours and close it:
  sudo chown bob <path> && chmod 700 <path>, or set LADO_HOME to a folder of your own`
