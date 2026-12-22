Task: LAD-433

## Why

Two documents of the release wait in open pull requests, and both must land before
0.52.0rc1: docs/release.md may not change between an RC and its final (section 6), and
the checklist of 0.52.0 is read on that RC.

- Pull request #432 (the human's, branch `docs/release-agent-checks`) adds docs/release.md
  4.8: how a coding agent on another machine runs an RC's checks from one line. It was
  written for 0.51.0rc1 and held back by the freeze ("merge after 0.51.0"); main has moved
  624 commits since its base, and 0.52.0 runs the agents through LADO's server by default.
- Pull request #433 corrected the checklist of 0.51.0, which is released; its findings
  belong in `docs/releases/0.52.0.md` now.

Facts the change rests on (checked on `238c7e16`, origin/main):

- #432 is two commits, `49ad8cf4` (4.8) and `a2291375` (4.6's `.env` gets `LADO_GIT_NAME`
  and `LADO_GIT_EMAIL`; 4.8's way back last), touching docs/release.md only; GitHub says
  it merges cleanly. Main's 4.5 `.env` already has the two git variables, 4.6's still
  lacks them, and `docker/compose.yaml` of `v0.51.0` passes both to the container (lines
  123-124): the update from 0.51.0 needs them to start a session, so the hunk still holds.
- Against main's section 4, the text of 4.8 is right but in three places:
  - It never names 4.4. 4.4's `rollback` works on the human's own LADO (`~/.lado-rc`), so
    the agent leaves it out; 4.4's second half, the user's own way back on a test home
    (once per RC that moved the schema), needs no LADO of the human's and goes last.
  - In 0.52.0 every session starts LADO's server (CHANGELOG 0.52.0, Improved: "LADO's
    server now runs whenever a session does"). A LADO of the check has its own server: its
    socket is per `LADO_HOME` (`server/agent_socket.py` `socket_path`, `api-<digest>.sock`)
    and its port the first free one (`server/run.py`), so it does not meet the human's.
    4.8 lists what of the human's LADO it never touches without its server and UI, and
    its cleanup without that server; a native LADO's log is `server.log` in its
    `LADO_HOME`, which the failure's evidence does not name.
  - 4.5 differs by system (all of it on the Mac, the pull and one session on Linux); 4.8
    says "4.5 and 4.6 for the image" without that.
- #433's findings, checked against the code:
  - The session loop runs as `providers.lado_command("loop", session)` (`loop.py:141`),
    that is `interpreter.run_module("lado.cli", …)`: `<python> -c "<loader>" lado.cli loop
    <session>`, so `ps -eo args` shows `… lado.cli loop <session>`, never `lado loop`.
    `docs/releases/0.52.0.md` writes `lado loop` as a process five times (lines 19, 24, 38,
    48, 54).
  - In the container the server writes to `docker compose logs lado`. `docs/releases/0.52.0.md`
    names `server.log` only in the CHANGELOG map's item 25 (its content, covered by unit
    tests, no check by hand); no check reads it in the container. Nothing to change.
  - The container's stop stops every session as `lado stop` does (`runtime.stop_for_container`),
    a waiting message `[dropped]`, and its start resumes them. `docs/releases/0.52.0.md` has
    no restart check; its Docker update item expects only `resumed session "<name>"`, both
    sessions running and no `server_unreachable`, never a waiting message delivered.
    Nothing to change.
  - docs/release.md has no `lado loop` process, `server.log` of the container or restart
    expectation (grep).

## What Changes

### docs/release.md (from #432, revised)

- #432's two commits are taken as they are (`git cherry-pick 49ad8cf4 a2291375`, their
  author kept) onto the pull request's branch.
- Then 4.8 is revised to read so (the parts not named stay #432's words):

  ```markdown
  ### 4.8 Checks by an agent on another machine

  The checks of 4.1, 4.5, 4.6, 4.4's user's way back and of the RC's own section (4.7) that
  need no LADO of yours can be handed to a coding agent on another machine, with one line:
  "Check LADO X.Y.ZrcN on this machine by docs/release.md, 4.8". The agent works so:

  - **What it reads.** (unchanged)
  - **What it runs, in order.** 4.1 (`rc_check.py sandbox X.Y.ZrcN`: it checks the System
    panel and the session before it presses Enter, and keeps the list printed at the end);
    the RC's own section, its items for your own LADO done on a LADO made for the check on
    that machine (its "Before you start" says how, when the release has one); then 4.5, as
    much of it as 4.5 gives the machine's system, and 4.6 for the image; the ways back last
    of all, after every other check: the RC's own section's, and 4.4's user's way back when
    the RC moved the schema.
  - **What it leaves out.** 4.2, 4.3, 4.4's `rollback` and the items of the RC's section
    about a day of your own work: they are for your own LADO. Items the RC's section gives
    to the supervisor's Linux host.
  - **What it never touches.** A LADO of yours on that machine: its `~/.lado`, tmux's socket
    `lado`, its LADO server and UI, its container, `compose.yaml` and `.env`. Every LADO of
    the check has its own `LADO_HOME` and `LADO_TMUX_SOCKET` in every command, cleanup
    included, and so its own LADO server, which its first session starts; the image's LADO
    has its own folder and compose project. No `pkill -f`, no `docker system prune`, no
    removing images or volumes it did not make. It prints or copies no token, key or
    password.
  - **A check that fails.** It fixes nothing in LADO: it writes what it did, the document's
    expected line and what it got (the exact text, the command's output, the lines of the
    check's `errors.jsonl` and `server.log`, or of `docker compose logs lado`, that go with
    it), and goes on with the next check that does not depend on it. A step it cannot read
    one way: its reading, and on. No check the documents do not have.
  - **The report.** One Markdown file, `X.Y.ZrcN-report.md`, in the human's language: the
    machine (OS and version, architecture, Docker's version, the agent CLIs' versions); one
    row per check (its number or title, ok, fail or skipped, what it saw: the exact texts of
    a fail, a short note of an ok); anything odd no check names; what it cleaned up (each
    LADO of the check stopped by its own `lado stop --all` and `lado server stop`, each
    compose project by `docker compose down -v`) and what it left.
  ```

### docs/releases/0.52.0.md (#433's finding)

The five places that name the session loop's process say what `ps -eo args` shows:

- line 19: "a `lado loop` each" → "a `… lado.cli loop <session>` process each";
- line 24: "no `lado loop`" → "no `… lado.cli loop <session>` process";
- line 38: "a `lado loop` each" → "a `… lado.cli loop <session>` process each";
- line 48: "no `lado loop` process in the container" → "no `… lado.cli loop <session>`
  process in the container (`docker compose exec lado ps -eo args`)";
- line 54: "no `lado loop`" → "no `… lado.cli loop <session>` process".

Lines re-wrapped to the file's width; nothing else changes.

### The two pull requests

- #432 is closed once this change's pull request is open, with a comment that its two
  commits are carried, author kept, into that pull request (linked), revised to the
  current docs/release.md and 0.52.0's server mode.
- #433 is closed the same way: the 0.51.0 checklist stays as released, its loop finding is
  in `docs/releases/0.52.0.md`, and its other two (the container's log, the restart's
  `[dropped]`) need no change there, as 0.52.0's checklist does not expect otherwise.

Patch-level by itself: documents only, no code, API, schema, MCP, CLI or UI change; no
CHANGELOG item (the task says so; documents of the release users do not read as a change).

## Scope

- docs/release.md: 4.6's `.env` and section 4.8.
- docs/releases/0.52.0.md: the five loop lines.
- Closing #432 and #433 with their comments.

## Out of scope

- Correcting `docs/releases/0.51.0.md`: 0.51.0 is released and its checklist is history;
  #433's findings matter only for what is checked next.
- A restart check in 0.52.0's checklist: the release changed nothing of the container's
  stop, and an earlier version's check comes back only when a release touches it (4.7).
- Teaching `scripts/rc_check.py` the image's checks (4.5, 4.6) or 4.8: a separate task;
  this one is documents before the RC.
- Pushing to #432's branch `docs/release-agent-checks`: it is the human's; the pull
  request comes from this task's branch by the project's naming instead.
