Task: LAD-324

## Why

Another user of the same machine can read LADO's database today. `LADO_HOME` (`~/.lado`) is
made with the user's umask, so it is usually `755`, and `lado.db` `644`: a second account
copied the database and read all its tables, the projects and the git servers' addresses
among them. What LADO already writes privately (secrets, tokens, `server-token`, logs) is
`700`/`600`; the folder itself and the files LADO makes in it by default are not.

Cause: `state.home()` makes the folder with `mkdir` and no mode, and the files LADO keeps in
it (`lado.db`, `server.json`, the lock files) are opened with the default mode, so both
follow the umask of whichever LADO process made them first. Nothing closes a folder an
older LADO made.

Options weighed for the files:

- A (taken): no change of any process's umask. The folder is made `700`, an open one LADO
  owns is closed at `lado start` and `lado server`, and LADO makes its own files in it
  (`lado.db` and with it its `-wal` and `-shm`, `server.json`, the lock files) with mode
  `600` from every LADO process. Long-term cost: one small helper for the lock files and an
  explicit mode at a handful of places; a new file kept under `LADO_HOME` later uses the
  helper. The agents, tmux and git in the human's repositories keep the user's umask by
  construction.
- B: the server's umask `077`, and every child process (tmux, which starts every agent;
  git in the human's repositories) started with the user's umask again. Covers every file
  the server makes, but not those of `lado start` or `lado mcp`, and needs the umask passed
  at about 37 places that start a process: one missed silently makes the agents' files or
  a new worktree's files `600`.
- C: the folder alone. Least code, and `700` already keeps another uid out of everything
  inside; but a database made `644` stays readable the day the folder is opened to another
  uid for passage (a separate uid for the agents is a coming stage of the isolation).

## What Changes

- A new `LADO_HOME` is made with mode `700`.
- `lado start` and `lado server` (and so `lado ui` and LADO's image, which start the
  server) close `LADO_HOME` to `700` when the current user owns it and its group or others
  have any permission; silently, with no line at the start. A folder of another owner is
  left as it is.
- LADO makes `lado.db`, `server.json` and its lock files in `LADO_HOME` with mode `600`;
  SQLite gives the database's `-wal` and `-shm` files the database's mode. Files that are
  there already keep their mode.
- `lado doctor` gets a line `LADO's folder`: `ok` when it is closed; a warning with
  `chmod 700 <path>` when the user's own folder is open; a warning with the owner, `sudo
  chown <user> <path> && chmod 700 <path>` and the way out by `LADO_HOME` when the folder is
  another user's and open.
- LADO's image closes `/home/lado` to `700` at every start (its entrypoint, as lado).
- docs/cli.md (`lado doctor`, `lado start`, `lado server`) and docs/design/modules.md
  (`state.py`) say so; a CHANGELOG.md line under Improved says how to read the folder from
  another account.
- A patch: a hardening users see and a diagnostic line, no new command, option, MCP tool or
  schema change; CHANGELOG.md gets `## 0.49.1 (unreleased)`.

## Scope

- `src/lado/state.py` (`home`, `close_home`, `open_lock`, the new `lado.db`),
  `src/lado/cli.py` (`cmd_start`), `src/lado/server/run.py` (`serve`, `take_lock`,
  `server.json`), the lock files of `src/lado/loop.py`, `src/lado/self_update.py`,
  `src/lado/git_servers.py`, `src/lado/telemetry.py` and `src/lado/providers/claude.py`
  (`claude-config.lock`), `src/lado/doctor.py`, `docker/entrypoint.sh`; their unit tests, one
  integration test, one container test; docs/cli.md, docs/design/modules.md, CHANGELOG.md.

## Out of scope

- A `LADO_HOME` the user set to a folder LADO does not own: `lado doctor` names it, LADO does
  not change it (the owner's choice; LADO might not even be able to).
- Files and folders already in `LADO_HOME` (an old `lado.db` at `644`, `artifacts/`,
  `cache/`): the folder at `700` keeps every other uid out of them; changing them is a wider
  change than asked.
- Other files LADO makes inside the folder (the git and kit caches, `update-check.json`,
  the guide's record, the agents' config folders): behind the closed folder, and the agents'
  folders must keep the agents' own modes.
- Any change of the umask of a LADO process, and so of the agents', tmux's or git's (option
  B): it would reach the agents and the human's repositories.
- A separate uid for the agents: a later stage of the isolation.
- A message at the start when the folder is closed: the folder should have been closed from
  the start (the human's decision of 2026-11-28).

## Acceptance criteria

- AC-1: With umask `022` and no `LADO_HOME`, the first `state.home()` makes it with mode
  `700`.
- AC-2: A `LADO_HOME` of the current user at `755` (or `750`) is `700` after `lado start` and
  after `lado server` starts, and neither prints a line about it.
- AC-3: A `LADO_HOME` of another owner, open to others, is left as it is by the start; `lado
  doctor` warns with its path, owner and the fixing command.
- AC-4: With umask `022`, a new `lado.db` (and its `-wal` and `-shm`), `server.json` and
  `server.lock` are `600`, and so is each lock file LADO makes in `LADO_HOME`.
- AC-5: An agent the server starts makes a file with the mode the user's umask gives
  (`644` under `022`): the umask of LADO's processes is unchanged.
- AC-6: `lado doctor` prints `[ok  ] LADO's folder: <path>, closed to other users` for a
  closed folder, and a warning with `chmod 700 <path>` for the user's own open one.
- AC-7: In LADO's image, `/home/lado` is `700` and `~/.lado/lado.db` `600` after the start,
  and `lado doctor` stays clean.
- AC-8: docs/cli.md and CHANGELOG.md say so; `make lint`, `make test`, `make
  test-container`, `openspec validate lado-folder-closed --strict` and the trial archive
  pass; `ci-ok` is green.

## Impact

- Users: another account on the machine can no longer list or read `~/.lado`; who read it so
  reads it as LADO's user (`sudo -u <user> …`). LADO itself, the agents and the human's
  repositories work as before. A rollback to an older LADO works with the closed folder.
- Specs: a new capability lado-folder; doctor and container get a requirement each.
