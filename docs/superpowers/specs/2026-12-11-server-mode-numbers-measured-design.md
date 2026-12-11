# server mode's numbers measured: design

Task: LAD-397. Change: `openspec/changes/server-mode-numbers-measured/`.

## What the user sees

In `server` mode (`LADO_AGENT_API=server`, opt-in):

- a session started while the server runs no longer shows "LADO server could not be
  reached from <agent>" in the feed a few seconds after its start;
- the waits, retries and holds of the protocol (how long a hook tries the server, how long
  a retype waits after the server's start, how long a long call runs) are the measured ones;
  most are expected to stay as they are, and each changed one is named in CHANGELOG.

The default mode is as before. Nothing else changes: no tool, command or setting.

## Root cause of the false notice

Kilo's agent-ready event (`tui.ready`) is a notification: its hook makes one attempt of
2 s. Without an answer in time the event waits in the launch's queue on disk, and the
server, reading the queue, adds `server_unreachable` without telling a server that was down
from one that was slow. At an agent's start Kilo starts `lado mcp` and its TUI at once, so
the agent's first tool list and `tui.ready` reach the server together, and the server's
first tool list of a process loads the MCP SDK (0.2 to 1.1 s in LADO's container) and
builds the agent's SDK server. Suspected, not yet measured: the build measures first.

## Options

| Option | What | Long-term cost | Taken |
|---|---|---|---|
| A | measure, remove the cause (the SDK loaded at the server's start), keep the 2 s and the notice | a server start slower by up to about 1 s, once | yes (the human, 2026-12-11) |
| B | raise the notification's attempt to 5 s | slow stays slow; every notification to a down server waits longer | no |
| C | the notice tells "unreachable" from "late" | a field of the protocol and the queue's format | no; a task of its own if needed |

Against the principles: A works for every provider (it is the server's start, not a CLI's
event); one source of truth (no new setting); no silent drop (the notice keeps its meaning
for a real outage). Against the coming changes: the server's lifetime around sessions and
the default flip both start the server before agents, where the load belongs.

## Decisions

In `openspec/changes/server-mode-numbers-measured/design.md`: D1 how measured (LADO's
records, median of 20 successful runs, three machines); D2 the rule that keeps or changes
each number; D3 the fix of the false notice; D4 the hook table rechecked by the smoke's
`hook_waits` on the installed CLIs and on the human's Claude Code; D5 a late turn's end
caused by hand; D6 the decision measurements accepted or proposed; D7 the test layers; D8
a patch with one `### Fixed` line.

## The manual check

In the pull request from its first push; run in order: the developer in LADO's container on
a real agent, the lead on Linux (`lado-check`, Kilo and OpenCode), the checklist fixed, the
human on macOS (Claude Code, with `hook_waits` for Claude Code's rows). Each run: the
measurements, the first events after a session's start with no false notice (3 times, with
the UI's page open on the Mac), the late turn's end, the default mode as before, `cat
errors.jsonl` whole. Its expectations rest on LADO's records (`lado ls`, `lado log`,
`lado.db`, `hooks.log`, `server.json`), never on a model's answer; it follows the project's
standing rules for zsh and bash, isolation (`LADO_HOME`, `LADO_TMUX_SOCKET`, a commit author
per trial repository), the server's kill by a marker and the cleanup of both machines'
temporary folders and tmux sockets.
