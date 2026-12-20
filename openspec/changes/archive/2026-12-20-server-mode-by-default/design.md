## Context

`server` becomes LADO's default Agent API mode (proposal). Every part of `server` mode is
built and checked; what is left is where the default is read, what the update and the
tools around it do once it flips, the tests and CI, the docs, and the checks a default
change needs (a live run, the manual checks, the way back). The design doc
`docs/superpowers/specs/2026-12-19-server-mode-by-default-design.md` holds the reasoning;
the plan `docs/superpowers/plans/2026-12-19-server-mode-by-default.md` the steps and tests.

## Decisions

### D1. LADO's launch decides; the client keeps "unset is inprocess"

One function gives the mode a launch of this process takes: `LADO_AGENT_API` as LADO's own
environment has it (in `lado server`, acting for a session, the record's, as
`agent_env.setting` reads it now), and `server` when unset. Every reader of "the mode of a
start" uses it: `providers.base.agent_api_env` and `tool_timeout`,
`runtime.recorded_environment`, `lado start`'s check that brings the server up,
`runtime.resume_command`'s comparison, `lado doctor`'s check. `agent_client.mode()` stays
as it is: an agent's own environment without the variable means a launch before this
change, which was `inprocess` (proposal, option A). Why not B (flip the client too): an
agent launched before the change whose package is replaced by hand would look for a
socket it has no address for. Why not C (the installers and the image set the variable): a
second source of truth, and a hand install stays on the old path.

### D2. Every launch writes its mode

`agent_api_env` returns `{LADO_AGENT_API: inprocess}` for `inprocess` instead of `{}`, so a
hook never depends on a fallback for an agent launched from now on. A refused value is
refused first, as now (nothing made).

### D3. The session's record

`recorded_environment` records the launch mode of D1, so a session started without the
variable records `server` and `passes_in_server` holds for it. A session recorded with no
mode (from a LADO before modes were recorded) still counts as `inprocess` at the update
(`self_update._resume`'s `or INPROCESS`): it ran so.

### D4. A rollback to a release before the default resumes `inprocess`

`self_update` gets one constant, the first version whose default is `server` (the first RC
of the release that carries this change, `0.52.0rc1`; compared as versions, as
`WAIT_FOR_LOGIN_SINCE` is). When the version installed is older, `_resume` gives each
session's `lado start` the updater's own `LADO_AGENT_API` when set, else `inprocess`;
`_server_first` then follows those modes, not the recorded ones. Otherwise each session
resumes in its recorded mode, as now. The plan's lines and the printed resume command
follow the same rule. Why: the way back must give back the old behaviour; 0.51.0's
`server` mode lacks 0.52.0's fixes (the human's decision).

### D5. The update from 0.51.0 needs no code of its own

0.51.0's updater runs that update and resumes each session with its own environment; the
new `lado start` records `server` (D3). 0.51.0 resumes the sessions before `lado ui`; the
first `lado start` brings the server up on the default address (`server_run.ensure`), then
`lado ui --host/--port` moves it where it ran (`lado ui` moves a running server since
0.52.0). The developer checks this order end to end by hand (tasks), and covers what can be
covered without 0.51.0's wheel by an integration test of a session started without the
variable and resumed. When the move fails while sessions run, the developer stops and
tells the supervisor: it is then a design question.

### D6. `lado doctor` in the default mode

With no server running, the check is `FAIL` only while sessions started in `server` mode
run (`server.run.sessions_needing`, the rule `lado server stop` uses), else `info`
`not running (a session's start starts it)`: with the default flipped, a machine with no
session has no server, and that is fine. The `FAIL` line drops `(LADO_AGENT_API=server)`.

### D7. The texts that named the variable

`lado server stop`'s refusal says `(started in server mode)` instead of
`(started with LADO_AGENT_API=server)`. The CLI's help of `--force` says "server mode"
already. A text that names `LADO_AGENT_API=server` to tell the user how to resume a
session (`resume_command`) keeps it, by D1's comparison: it then appears only when the
shell sets `inprocess`.

### D8. Tests

- Unit tests: `tests/conftest.py` sets `LADO_AGENT_API=inprocess` for every unit test
  instead of clearing it, since the unit layer starts no process (a start in `server` mode
  would start a real server). Each unit test of the default deletes the variable itself.
- Integration tests: `--agent-api` defaults to `server`; `make test-integration` without
  `AGENT_API` runs `server`; the `inprocess` run sets `LADO_AGENT_API=inprocess` in each
  test's environment (before, it left it unset). Pinned tests keep their marks.
- CI keeps both dimensions; only the comment that calls `inprocess` the default changes.
- The UI, smoke, container and live tests set no mode and so run on the default; a test
  that set `LADO_AGENT_API=server` only to get server mode may keep it.
- The negative tests are seen red on main first: the default's launch environment, the
  record of a start without the variable, the update to a release before the default,
  doctor with no session; the command and its red output go into the pull request.

### D9. The spec's words

The spec agent-api called `inprocess` "the default mode". The delta rewrites every
requirement that says so to "`inprocess` mode". The scenarios keep their names
(`openspec validate` refuses a MODIFIED block that drops a scenario's name), so a scenario
named "The default mode" now describes `inprocess` mode; its text says so.

### D10. Docs and CHANGELOG

docs/install.md (each platform: the server runs in the background while a session runs,
and why; the way back), docs/cli.md (`lado start`, `lado update`'s modes and the rollback
rule, `lado doctor`, `lado server`, the UI server's own mode after an update: the
updater's environment, so `server` unless it sets `inprocess`), docs/design/agent-api.md
("by default the two halves still run in one process" and the like), docs/design/agents.md
(the mode's switch), docs/design/modules.md (the modules touched). CHANGELOG.md: the line
the human chose, first under 0.52.0's `### Improved`, wrapped to at most three lines:
"**LADO's server now runs whenever a session does.** Agents' hooks and tools go through
`lado server`, which starts by itself in the background: one stuck session no longer slows
the others, and agents of new Claude Code versions start sooner.
`LADO_AGENT_API=inprocess` brings the old way back for now." (a word may go to fit the
three lines, the meaning kept); the 0.52.0 lines that start "With
`LADO_AGENT_API=server`" lose that clause, their meaning kept.

### D11. The checks of a default change

- A live run of the four CLIs on the default (`make test-live-local`, about $0.25; the
  balance checked first; Claude Code on the human's subscription once).
- The time of a hook and of a simple tool call (median of 20): the branch's default against
  main with `LADO_AGENT_API=server`, the same path, within 10 %; over it, stop and ask the
  human. The default-against-default difference is reported from the numbers in
  docs/design/agent-api.md.
- The manual checklist in the pull request from the start, in order: the lead on the Linux
  check host (Kilo, OpenCode), its fixes, the human's Mac (Claude Code), the Docker image.
  Each time: a fresh install (a session without variables runs `server`, the server up,
  `lado log` busy → answer → idle), the update with running sessions from 0.51.0 to the
  branch's build (D5), the way back (`LADO_AGENT_API=inprocess`, and `lado update 0.51.0`
  resuming `inprocess`, D4), `hooks.log`, `server.log`, `errors.jsonl` read whole.

### D12. The release

Not in this pull request: no version bump, no date, no tag (the project's rule). After the
merge the human starts the release of 0.52.0 by docs/release.md, an RC first; it carries
every fix since 0.51.0 and this change, and its checklist's update starts from 0.51.0.
LAD-318 closes with this merge: its cause is gone in `server` mode since 0.51.0.

## Risks

- The update from 0.51.0 moves the UI server after the sessions started it (D5). Checked by
  hand on Linux and on the Mac, with the UI on its own port.
- A unit test that relied on "unset is inprocess" is now pinned by the conftest (D8); a
  unit test that meant the default must delete the variable itself.
