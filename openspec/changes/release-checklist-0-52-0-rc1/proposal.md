Task: LAD-432

## Why

LADO 0.52.0 is a minor release (the agents' server mode on by default, a CLI change), so it
goes through the release candidate 0.52.0rc1 (docs/release.md, section 1). Before the RC's
commit its checklist, `docs/releases/0.52.0.md`, gets the rest of its section `## 0.52.0rc1`
(section 2, step 0, and 4.7): the server mode's epic started the file with the checks of the
update from 0.51.0, but the map of every CHANGELOG item to what covers it is missing, and one
sentence of its first paragraph is no longer true. CHANGELOG.md's `## 0.52.0 (unreleased)`,
which is also the GitHub release's notes, grew by many pull requests on one day and breaks
rule 7 of its items (one change, one item) and rule 1 (groups) in a few places. Two smaller
documents went stale on the way: `.lado/sdlc.md` points at a BACKLOG entry that no longer
exists, and today's reviews found five small items that no pull request has written into
BACKLOG.md yet.

Facts the change rests on (checked on `3e771783`, origin/main):

- The first paragraph of `docs/releases/0.52.0.md` says "The image's files (`docker/`) did
  not change since 0.51.0". `git diff v0.51.0 origin/main -- docker/`: `docker/Dockerfile`
  (uv 0.13.9 → 0.13.15 and mise 2026.11.9 → 2026.12.5 by Dependabot, `fd861add`; Node 22 →
  26, LAD-417, `ae9e8ddb`), `docker/mise.toml`, `docker/profile.sh` (Node 26). Not changed:
  `docker/compose.yaml`, `docker/install.sh`, `docker/install.ps1`. So 4.5 still runs without
  its installers, but on a rebuilt image, and 4.6 (the image's update from 0.51.0, the first
  RC of a cycle) is now also the move of a user's container from Node 22 to Node 26.
- The schema is 47 at `v0.51.0` and on main: 4.2 and 4.4 hold without a migration's backup
  (the paragraph already says so).
- `## 0.52.0 (unreleased)` holds 4 items under Improved, 28 under Fixed, 1 under Docker image,
  1 under Upgrade. Against docs/release.md's rules:
  - "No false "LADO server could not be reached"" and "No false "LADO server could not be
    reached" when a session starts" are one change (rule 7).
  - "`lado ui --host` and `--port` move the server while agents work" (Fixed) fixes the
    Improved item "`lado ui --host` and `--port` move a running server", which is new in
    0.52.0: one item (rule 7).
  - "`lado ls` and `lado stop` find a session on the tmux socket it was started on" (LAD-383)
    and "`lado update`, `lado attach` and `lado start` find a session on its own tmux socket
    too" (LAD-408, its follow-up) are one feature (rule 7).
  - "LADO uses several times less CPU at rest" and "The supervisor's list of models answers at
    once" are speed-ups of what worked, not fixes of what was broken: Improved (rule 1).
- Two pull requests are still open: LAD-418 (#482, jsdom of the web tests: no CHANGELOG item
  by rule 6) and LAD-394 (#478, a false error of `lado log … | head` in the error journal;
  waits for the human's check on the Mac). Whatever of them is merged before this pull
  request's own merge is in the section and in the checklist's map.
- `.lado/sdlc.md`, Review traps: "known flakes in BACKLOG.md, P1 "`make check` fails on
  timeouts"". BACKLOG.md has no P1 entry; the flakes of a loaded machine are the P2 group
  "Tests time out when the machine is loaded".
- BACKLOG.md already holds the flake of
  `test_a_spawn_held_by_git_holds_up_no_call_or_hook_of_another_session` and holds the flake of
  `test_the_loop_types_a_swallowed_message_again` twice ("… typed again once more under load",
  LAD-431; "… typed again a third time", LAD-429): one test, one symptom (`assert 3 == 2`).
- Not in BACKLOG.md, found in today's reviews:
  - `loop.LOCK_WAIT` and `self_update.LOCK_WAIT`, 0.1 s polled at a tenth of it: a check of
    the lock (`loop.running()` of `lado ls`, `self_update.refusal()`) that a loaded machine
    stretches past 0.1 s can make a second session loop exit, or `self_update.not_started`
    leave the update's result unwritten; the shape LAD-425 fixed for the server. Never seen
    failing (LAD-425's review, F4).
  - The database's wait of 10 s written as a number, not `state.BUSY_TIMEOUT`:
    `src/lado/server/feed.py:100`, `src/lado/uninstall.py:218`,
    `src/lado/self_update.py:289,874,875` (LAD-429's review, F5).
  - Codex's journal is read in two places: `CodexProvider.turn_open`
    (`src/lado/providers/codex.py`, backwards to the last turn event) and
    `tests/real_clis.py`'s `codex_turn_closed` (the whole file, the same rule written again).
  - LADO is tested with Claude Code 2.1.295 (`providers/claude.py` `TESTED_VERSION`,
    `scripts/smoke_ci.py`, `docker/Dockerfile` `CLAUDE_VERSION`); the fix of the kit's tools
    on Claude Code 2.1.346 and later (LAD-402) was seen on 2.1.346 only by hand, CI's smoke
    runs 2.1.295.

## What Changes

### `docs/releases/0.52.0.md`

- The first paragraph: in place of "The image's files (`docker/`) did not change since
  0.51.0, so 4.5 runs without its installers.": the image is rebuilt on new base layers
  (Node 26, uv 0.13.15, mise 2026.12.5) while `compose.yaml`, `docker/install.sh` and
  `docker/install.ps1` did not change, so 4.5 runs without its installers; 4.6 (the image's
  update from 0.51.0) holds and now also moves the container from Node 22 to Node 26. The
  sentence "The release task completes the RC's section below …" goes: this change does it.
- The section `## 0.52.0rc1` keeps its two groups as they are and gets, after them:
  - `### What the tests cannot see` with the hand checks the human approved (see Questions
    in the run's design; recommended both):
    - `- [ ] **A Claude Code agent of 2.1.346 or later uses its kit's MCP tools in its first
      turn.**` On the Mac with the human's current Claude Code (`claude --version` at
      2.1.346 or later): a session with a kit that has an MCP server of its own; ask the
      supervisor in its first message to call one of that server's tools. Expected: the call
      is made in that turn, with no search for the tool first; CI's smoke runs only 2.1.295.
    - in the image's update (4.6 on the Mac), one `- [ ]` item: `**After the image's update
      from 0.51.0 the agents run on Node 26.**` `docker compose exec lado node --version`
      prints `v26.…`; a session's agent starts and answers; the Upgrade item's advice
      (`npm rebuild`) is what docs/install.md says.
  - `### What covers the CHANGELOG's items`, as 0.51.0's: "Each item of `## 0.52.0
    (unreleased)` at the RC's commit, with what covers it.", then the items numbered in the
    section's order under their groups (Improved, Fixed, Docker image, Upgrade), each with
    its short title, the check above that tries it (by its title in quotes) or "no check by
    hand", and the tests that cover it with their layer (unit, integration in which modes,
    the browser, the smoke, live, the image). The tests are the ones the item's archived
    change names (`openspec/changes/archive/*/tasks.md`, found by the task key of the commit
    that added the item, `git log -S`), each file checked to exist. What nothing covers is
    said: e.g. a real proxy (`HTTP_PROXY`), Safari and Firefox (the browser tests run
    Chromium only). A closing paragraph, as 0.51.0's: the changes of tests, CI, the image's
    dependencies and the internal documents have no item and no check here; CI on the RC's
    commit runs them.

### `CHANGELOG.md`, `## 0.52.0 (unreleased)`

Past sections stay as they are. In this one:

- The two "No false "LADO server could not be reached"" items become one, under Fixed, in
  the place of the first:

  ```
  - **No false "LADO server could not be reached".** A server that answered a hook late, or
    was just starting, no longer gives it, nor does a session's start; only events waiting
    over a minute do. So `lado server` starts 0.2 to 1.2 s later and holds about 27 MB more.
  ```
- The Improved item on `lado ui --host` takes in its Fixed one, which goes:

  ```
  - **`lado ui --host` and `--port` move a running server.** It restarts on the address you
    give, even while agents work, instead of asking for `lado server stop` first; "Open LADO
    on another device" shows `lado ui --host 0.0.0.0`.
  ```
- The two tmux socket items become one, under Fixed, in the place of the first:

  ```
  - **LADO finds a session on the tmux socket it was started on.** From a shell with another
    LADO_TMUX_SOCKET, `lado ls` shows it running `(tmux socket lado-dev)`, and `lado stop`,
    `lado attach`, `lado update` and `lado start` act on it there instead of missing it.
  ```
- "LADO uses several times less CPU at rest" and "The supervisor's list of models answers at
  once" move, word for word, to the end of Improved.
- After main is brought in for the last time, the whole section is read again by rules 1-7
  (an item merged meanwhile, such as LAD-394's, may duplicate one or sit in the wrong group).

### `.lado/sdlc.md`

- Review traps, the timeout trap: "(known flakes in BACKLOG.md, P1 "`make check` fails on
  timeouts")" becomes "(known flakes in BACKLOG.md, the P2 group "Tests time out when the
  machine is loaded")". Nothing else in the file changes.

### `BACKLOG.md`

- The two entries of `test_the_loop_types_a_swallowed_message_again` become one `###` entry
  of the group "Tests time out when the machine is loaded" (P2, Size S): both sightings
  (LAD-431's build with two test runs at once, LAD-429's load run and review, inprocess and
  server mode), the human's refusal of a tracker task (LAD-429), one Wanted (find whether the
  loop types again before the delivery is confirmed or the test reads late; then wait on the
  delivery's own sign, or assert `attempts >= 2` with the reason), both Found lines.
- New entries, each with `Size:`, `Why here:` and `Found: 2026-12-21, <branch> (<step>)`:
  - P3: "The session loop and `lado update` try their lock for only 0.1 s" (XS–S; the facts
    above; Wanted: as LAD-425 did for the server, a wait that outlasts the slowest check of
    the lock, one constant per lock, with a test that holds the lock for longer than 0.1 s;
    Found: hotfix/lad-425-server-lock-wait, review).
  - P3: "Five connections to lado.db write their 10 s wait as a number" (XS; the five places;
    Wanted: `state.BUSY_TIMEOUT`; Found: hotfix/lad-429-stop-loop-wait, review).
  - P3: "Codex's journal is read by two pieces of code" (S; Wanted after the RC: the test
    helper asks `CodexProvider.turn_open` instead of reading the journal again, so a change of
    Codex's journal is followed in one place; Found: hotfix/lad-431-codex-turn-close, review).
  - P2: "Raise the Claude Code version LADO is tested with" (S; Why here: after the 0.52.0 RC,
    as the image and dependencies do not move during an RC; Wanted: the current Claude Code
    in `TESTED_VERSION`, `scripts/smoke_ci.py` and the image's `CLAUDE_VERSION` together, with
    a live run on it; Found: hotfix/lad-402-kit-mcp-tools-up-front, review).
  The branch names are those of the merged pull requests (#475, #476, #479, #471).

Patch-level by itself: documents only, no code, API, schema, MCP, CLI or UI change, no new
CHANGELOG item (it edits items of 0.52.0's section). It does not change the release's version.

## Scope

- `docs/releases/0.52.0.md`, `CHANGELOG.md`'s 0.52.0 section, `.lado/sdlc.md`'s one trap,
  `BACKLOG.md`.

## Out of scope

- The RC's commit, tag, `live.yml` run and hand checks: the human's release steps
  (docs/release.md, section 2); this change only prepares the documents.
- `tests/test_rc_check.py`'s real-file test for `0.52.0rc1`: 0.49.0-0.51.0 were not added
  either, and the task is documents only; the developer runs the same check once by hand
  (tasks 1.3).
- Tracker tasks for the flakes of `test_provider_logins` and the Codex smoke on macOS (the
  pre-RC review's item 6): not in this task; the supervisor proposes them to the human.
- Fixing any BACKLOG entry written here: each is a later task or a later pull request.
- The live tests' red cells (LAD-427) and the other pre-RC items: their own tasks.
