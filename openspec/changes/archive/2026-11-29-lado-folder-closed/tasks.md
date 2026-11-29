## 1. The folder

- [x] 1.1 `state.home()` makes a missing `LADO_HOME` with mode `700` (D1, AC-1). Check: a
  test in `tests/test_state.py` under umask `022`, seen red on main first.
- [x] 1.2 `state.close_home()` (D2): closes the user's open folder silently, leaves another
  owner's and a closed one, journals a failing `chmod`. Check: tests in `tests/test_state.py`
  (`755`, `750`, another owner by a patched `os.getuid`, a `chmod` that raises), the
  negative ones seen red first.
- [x] 1.3 `cli.cmd_start` and `server.run.serve` call it first (D2, AC-2). Check: a test in
  `tests/test_cli.py` (`lado start` on a `755` home: `700`, no line about it) and one in
  `tests/test_server.py` (`serve` with uvicorn's run patched out), seen red first.

## 2. LADO's files

- [x] 2.1 `state._open` makes a new `lado.db` `600` before the connect (D5). Check: a test in
  `tests/test_state.py`: under `022` `lado.db`, `-wal`, `-shm` are `600`; an old one at `644`
  stays `644`; seen red first.
- [x] 2.2 `state.open_lock` and the seven lock sites (D4). Check: `open_lock` makes `600` and
  keeps an existing mode; each site's lock file is `600` under `022` (a parametrized test
  where a site is cheap to reach); the existing lock tests green.
- [x] 2.3 `server.json` `600` (D6, AC-4). Check: a test in `tests/test_server.py` with
  `server.lock` beside it, seen red first.
- [x] 2.4 No umask changed (D3, AC-5). Check: an integration test in
  `tests/integration/test_server_process.py`: the fake agent of a session the real server
  started runs `sh touch made`, the file is `644` under umask `022`; run with
  `-m integration`.

## 3. lado doctor

- [x] 3.1 `doctor.check_home` after the `lado.db` line (D7, AC-3, AC-6). Check: tests in
  `tests/test_doctor.py` for the three lines and the hint texts (another owner by faked
  `os.stat`/`pwd`), and that doctor leaves a `755` folder `755`; seen red first.

## 4. The image

- [x] 4.1 `docker/entrypoint.sh` closes `/home/lado` in its last phase (D8). Check: a test in
  `tests/container/test_image.py`: `stat -c %a` gives `700` for `/home/lado` and
  `/home/lado/.lado`, `600` for `lado.db`, and `test_lado_doctor_is_clean_in_the_container`
  sees `[ok  ] LADO's folder:` (AC-7); `make docker && make test-container` green.

## 5. Docs

- [x] 5.1 docs/cli.md: the `LADO's folder` line of `lado doctor`; `lado start` and `lado
  server` close an open `LADO_HOME` of the user's. docs/design/modules.md: `state.py`'s
  `close_home` and `open_lock`. Check: read them; no epic step or `docs/epics/` link.
- [x] 5.2 CHANGELOG.md: `## 0.49.1 (unreleased)` on top, `### Improved` (D9): "**LADO's
  folder is closed to other users of the machine.** `~/.lado` (or `LADO_HOME`) now has mode
  700: a new one is made so, and `lado start` and `lado server` close an open one you own;
  new `lado.db` and server files are 600. To read it from another account, run the command
  as LADO's user, e.g. `sudo -u <user> ls ~<user>/.lado`; `lado doctor` names a folder it
  cannot close." Check: at most three lines by docs/release.md's rule (shorten the words,
  keep the meaning).

## 6. The pull request

- [x] 6.1 The description carries the human's manual check from the start, for an agent on
  another machine, two paths: native macOS and Docker. First `env | grep -E
  'LADO_|OPENROUTER|ANTHROPIC|CLAUDE_CODE'` and `unset` of what earlier checks left. Native:
  `uv tool install --force git+https://github.com/ladohq/lado@<branch>`, `lado stop --all`,
  `chmod 755 ~/.lado`, `lado start <a repo>`: `stat -f %Lp ~/.lado` gives `700`; a session
  starts, the agent answers, an artifact is written and opens in the UI; `lado doctor` has
  `[ok  ] LADO's folder` and no warning about it; `sudo -u nobody ls ~/.lado` is refused
  (Permission denied). The way back: `uv tool install --force lado==0.49.0`, `lado start`:
  LADO works with the closed folder. Docker: the image built from the branch (`make
  docker`) on the existing home volume, `docker exec lado stat -c %a /home/lado
  /home/lado/.lado`: `700 700`; the same session check; `docker exec -u nobody lado ls
  /home/lado` refused. Check: the description has both paths.

## 7. Regression run

- [x] 7.1 `make lint`, `make test`, `uv run pytest -m integration -n auto
  tests/integration/test_server_process.py`, `openspec validate lado-folder-closed
  --strict`, the trial archive, then the pull request's CI with `ci-ok` green (the
  container tests run there). Check: each command's exit status and count in the build
  report.
