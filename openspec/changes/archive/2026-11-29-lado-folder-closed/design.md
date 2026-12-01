## Context

`state.home()` (`src/lado/state.py`) makes `LADO_HOME` with `mkdir(parents=True,
exist_ok=True)`, so its mode is the umask's (`755` under `022`). SQLite makes `lado.db`
with `0644 & ~umask` and gives `-wal` and `-shm` the database's mode (checked: a database
file made `600` before the first connect gets `600` journal files). `server.json` is
written by `write_text`; the lock files are `open(path, "a")`. The secrets, tokens, the
server token, the logs and the error journal are `600` already, each by its own
`os.open(..., 0o600)` or `mkstemp`.

The server starts tmux (and with it every agent) and runs git in the human's repositories
(worktrees, clones): a umask of the server would be inherited by all of them.

## Decisions

- D1. The folder: `state.home()` makes a missing `LADO_HOME` by `mkdir(parents=True,
  exist_ok=True, mode=0o700)`; the mode applies to the last part only, the parents as
  before. Why: one place makes the folder for every process.
- D2. Closing an open folder: a new `state.close_home()` stats `LADO_HOME` (following a
  link, as every use of it does), and when `st_uid == os.getuid()` and `st_mode & 0o077`
  it calls `chmod(0o700)`; an `OSError` goes to `telemetry.record("home:close", error)` and
  is swallowed. It is called first thing in `cli.cmd_start` (inside the once-only block, so
  a clone's second call does not repeat it) and in `server.run.serve` before `take_lock`.
  Not in `state.home()`: `lado doctor` and the agents' helpers must not change modes, and
  doctor must still see an open folder. Why: the brief names these two starts; `lado ui`
  and the image run `lado server`.
- D3. No umask change anywhere (proposal, option A). Why: tmux and git inherit it; the
  threshold "the umask does not reach the agents" holds by construction, with no live run.
- D4. Lock files: a new `state.open_lock(path, mode="a")` returns
  `os.fdopen(os.open(path, os.O_RDWR | os.O_CREAT | os.O_APPEND, 0o600), mode)` (`O_RDWR`
  so that `"a+"` reads too). It replaces `open(path, "a"/"a+")` for `server.lock`
  (`server/run.take_lock`), `loop/<session>.lock` (`loop.take_lock`), `update.lock`
  (`self_update`), `git-servers.lock` (`git_servers`), `claude-config.lock`
  (`providers/claude.py`, LADO's own lock, nothing of the agent's environment) and
  `telemetry/send.lock` (both places in `telemetry.py`). An existing file keeps its mode
  (`os.open` applies the mode only on creation). Why: one helper, the lock files named in
  the brief, no second list beyond the call sites.
- D5. `lado.db`: in `state._open`, outside `home_not_made`, when `home() / "lado.db"` is not
  there, `os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)` and close before
  `sqlite3.connect`; a `FileExistsError` (another process made it first) is ignored. An
  empty file is a valid new SQLite database. Why: SQLite has no mode parameter; the
  journal files follow the database (Context).
- D6. `server.json`: its temporary file is written through `os.open(..., O_WRONLY | O_CREAT
  | O_TRUNC, 0o600)` with an `fchmod(0o600)` (a `.tmp` left by an older LADO), then renamed
  as now. Why: the same as `server.log` beside it.
- D7. `lado doctor`'s check (`doctor.check_home`): `os.stat(state.home_path())`, owner and
  account names by `pwd.getpwuid` (the uid number on `KeyError`), the texts of the doctor
  spec as module constants, paths by `shlex.quote`. A missing folder (doctor before any
  other `lado` command, `LADO_NO_UPDATE_CHECK=1`) is `OK` with `not made yet: LADO makes it
  closed to others` (found in the build: `run_checks` does not always make it first); any
  other stat that fails is `WARN` with
  `cannot be checked (<strerror>)`. Placed after `check_database()`. Why: doctor reads only
  (spec doctor).
- D8. The image: in `docker/entrypoint.sh`'s last phase, before the git identity, `chmod 700
  /home/lado || echo "lado: warning: could not close /home/lado to other users" >&2`. As
  lado, not root: phase 3 runs at every start, also where the container may not become
  root, and `/home/lado` is lado's after phase 2's `chown`. Why: every start, so an old
  home volume is closed too. Built as `chmod 700 "$HOME"` (`/home/lado` in the image, phase
  2 sets it): `tests/test_docker.py` runs this phase on the host with a home of its own,
  where a fixed `/home/lado` is missing or the machine's own (found by CI).
- D9. Versions: a patch, `## 0.49.1 (unreleased)` added on top of CHANGELOG.md (main has no
  unreleased heading), Improved. Why: a hardening and a diagnostic line, no new command,
  option, MCP tool or migration.
- D10. Tests, each at the lowest layer that catches it:
  - unit `tests/test_state.py`: a new home is `700` under umask `022`; `close_home` closes
    `755` and `750` silently (capsys empty); another owner's folder left (owner faked by
    patching `os.getuid` to another value, as a test cannot chown); a failing `chmod` is
    journaled, not raised; a new `lado.db` and its `-wal`/`-shm` are `600` under `022`; an
    old `lado.db` at `644` stays `644`; `open_lock` makes `600` and keeps an existing
    file's mode.
  - unit `tests/test_cli.py`: `lado start` closes a `755` home and prints nothing about it.
  - unit `tests/test_server.py`: `serve` closes the
    home before the lock, and `server.json` and `server.lock` are `600` under `022`
    (uvicorn's run patched out, as the existing serve tests do).
  - unit `tests/test_doctor.py`: the three lines (closed, own open, another owner's open,
    with `pwd` faked), and that doctor leaves the mode.
  - unit, per lock site: each call site's lock file is `600` (one parametrized test where
    the sites can be reached cheaply; otherwise a test that no `open(...lock..., "a")`
    remains under `src/lado/` would be a grep, not taken).
  - integration `tests/integration/test_server_process.py`: an agent of a session the real
    server started (fake agent, `sh touch made`) makes a `644` file under umask `022`
    (AC-5); green before and after (a guard, not a red-first test).
  - container `tests/container/test_image.py`: `stat -c %a` of `/home/lado`,
    `/home/lado/.lado` and `/home/lado/.lado/lado.db` after the start: `700`, `700`, `600`.
  Each negative unit test is seen red on main's code first.

## Risks

- A user who read `~/.lado` from another account (a backup job, a second login) loses
  that: CHANGELOG says how to read it as LADO's user.
- `chmod` on a file system without Unix modes (some network mounts) may do nothing or
  fail: the start goes on (D2) and doctor names the folder.
- A rollback to an older LADO: it uses the closed folder as it is; new files it makes
  follow the umask again, behind the `700` folder.
