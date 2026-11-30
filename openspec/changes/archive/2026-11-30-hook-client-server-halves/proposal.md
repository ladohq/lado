Task: LAD-331

## Why

`lado hook` does everything in one function (`hooks.main`): it reads the CLI's event,
checks the agent token and the launch, parses the event, takes a read-only agent's git
fingerprint, updates `lado.db` and prints the answer. The coming Agent API moves LADO's
state behind one server: the hook then becomes a thin client that reaches the server, and
whatever must happen on the agent's side (reading stdin, the fingerprint of the agent's
repository, printing) has to stay with the client. Today nothing marks that line, so the
server cannot be put behind a transport without rewriting the hook.

Cause: the hook was written as one process that owns both sides, and the fingerprint is
taken in the middle of the state update (`hooks._turn_start`, `hooks._turn_end`), from the
agent's row in `lado.db` (its `cwd`, the session's `repo`).

Options weighed:

- A (taken): split the hook in two halves inside the same process. A client half
  (`hooks.main`, `agent_client.py`) reads stdin, takes a read-only agent's fingerprint
  before it calls the server, prints the answer and confirms the print; a server half
  (`agent_api.py`) checks the token and the launch, parses the event and runs `handle`.
  The client learns what the fingerprint needs from new hook arguments that LADO writes
  into the CLI's hook config. Long-term cost: two small modules and one function call
  between them; the transport later replaces the body of two client functions and nothing
  else.
- B: a client that asks the server for the agent's `cwd` and the session's `repo` before
  it takes the fingerprint. One more round trip at every turn's start and end, inside the
  CLI's hook limit, and the client depends on the server for something that never changes
  during a launch.
- C: keep the fingerprint on the server side. Then the server needs the agent's worktree,
  which an isolated agent's server will not reach; it moves the problem to the transport
  step.

## What Changes

- A new module `agent_api.py`, the server half: `hook_event(token, call)` does what
  `hooks.main` does after reading stdin (the `lado.db` check, `agent_token.refusal`
  before any read of state, the launch fence, `parse_event`, `hooks.handle`, the error log
  and journal) and returns the answer; `hook_done(token, call, answer, failure)` marks the
  printed answer (`_mark_printed`, moved here) or, on a failure of the client, logs it and
  leaves the handed-over messages to be typed in (`state.output_not_taken`), as the one
  `try` of `hooks.main` does today. `hooks.handle` and what it calls (`_wait_for_mcp`
  among them) stay in `hooks.py` as the server half's logic (design D1).
- A new module `agent_client.py`, the client's side of the seam, which imports no LADO
  state (`lado.state`, `lado.runtime`, `lado.tmux`): the call's data (`HookCall`,
  `Answer`), the fingerprint for the client (`take_snapshot`, with the deadline and
  budget rules and their reserves, moved from `hooks.py`), and `hook_event` / `hook_done`,
  whose only implementation is the call of `agent_api` in the same process.
- `hooks.main` becomes the client: read stdin, take the snapshot when its arguments ask
  for one, call the server, print, confirm. `handle` takes the snapshot the client gave
  and takes the fingerprint itself only when there is none (a hook of the previous
  argv).
- `lado hook` takes two optional arguments, `--read-only <cwd> <repo>` and `--limit
  <seconds>`. `providers.base.hook_argv` writes them for a read-only agent on the native
  events of its turn's start and end (neutral `PROMPT_SUBMIT`, `TURN_END`), `--limit` only
  when the CLI limits that hook. Every other hook's argv is unchanged. The four CLIs get
  them through their hook configs and the plugins' options, unchanged.
- docs/design/agents.md (hooks: the two halves, who takes the fingerprint, where the
  token is checked, the arguments, the way back) and docs/design/modules.md (the two new
  modules, `hooks.py`).
- A patch: no schema change, no new tool, option or command a user runs; nothing a user
  sees. No CHANGELOG line.

## Scope

- `src/lado/agent_api.py` (new), `src/lado/agent_client.py` (new), `src/lado/hooks.py`,
  `src/lado/agent_token.py` (`VARIABLE` from the client module), `src/lado/cli.py` (the
  two arguments), `src/lado/providers/base.py` (`hook_argv`); `claude.py`, `codex.py`,
  `opencode_family.py` keep calling `hook_argv`/`hook_command` as they do.
- Tests: `tests/test_lazy_imports.py` (the client imports no state), a new
  `tests/test_hook_halves.py` (the arguments, the snapshot, the two calls),
  `tests/integration/fake_provider.py` (writes the hooks by `base.hook_argv`, and the
  previous argv on request), `tests/integration/test_read_only.py` (the previous argv).
- docs/design/agents.md, docs/design/modules.md, AGENTS.md's Layout (two module lines).

## Out of scope

- Any transport: a socket, a server process, an on-disk queue. The halves run in one
  process; that is the next stages' work.
- Acting on the event class (`event_class`): a notification answered at once, a hook that
  returns before the server is done. Nothing acts on the class until the server is out of
  process; this change does not read it (design D9).
- The `lado mcp` front as a client of the server: a separate change.
- The table of the classes per CLI: a separate change.
- Moving the read-only baseline file (`hooks.BASELINE`) to the client: its states follow
  the server's parse of the event and its answer, and its comparison ends in state writes
  (`repo_changed`, `repo_check_failed`); it stays with `handle` (design D4, the human's
  choice).
- A way back in place under running read-only agents: the previous LADO refuses the new
  arguments (argparse), and a release cannot change that. The way back stops the session
  first (design D10, docs/design/agents.md).
- Tolerating unknown hook arguments in this version for later downgrades: it would drop
  arguments silently, and nothing needs it yet.
- A CHANGELOG line: nothing a user sees changes.

## Acceptance criteria

- AC-1: `import lado.agent_client` loads none of `lado.state`, `lado.runtime`,
  `lado.tmux` (unit test in the style of `tests/test_lazy_imports.py`, seen red first).
- AC-2: `base.hook_argv` writes `--read-only <agent cwd> <session repo>` for a read-only
  agent on each native event whose neutral event is `PROMPT_SUBMIT` or `TURN_END`, with
  `--limit <seconds>` when the provider's `hook_limit` of that event is not None; for any
  other agent or event the argv is the previous one, byte for byte. This holds for Claude
  Code, Codex, Kilo and OpenCode (unit; `make test-js` for the plugins).
- AC-3: A hook with `--read-only` takes the fingerprint in the client, of the arguments'
  `cwd` and `repo`, within the deadline of `--limit` from the hook's start, before it calls
  the server; the server takes none. A failure (git error, timeout, no time left) reaches
  the server as its reason and is `repo_check_failed` with the same text as before (unit).
- AC-4: A hook of a read-only agent without the new arguments (an agent launched by the
  previous version) works as before: the server half takes the fingerprint itself, and a
  commit in its turn reaches its lead (integration, fake agent).
- AC-5: A read-only agent launched with the new arguments has its turn's commit and file
  reported to its lead, a normal agent's are not (integration, the existing test on the
  new argv).
- AC-6: A wrong token, an earlier launch, a missing `lado.db`, an unparsed event and an
  exception in `handle` behave as before: nothing is changed, the same lines go to
  `hooks.log` and the error journal (`hook:<neutral or native event>`), the hook exits 0;
  a print that fails leaves the handed-over messages to be typed in; a printed answer is
  marked printed only after the print (the whole suite unchanged, plus unit tests of the
  two calls).
- AC-7: The hook's new path is not slower than the previous one by more than 50 ms per
  event (measured, recorded in the build report).
- AC-8: docs/design/agents.md and docs/design/modules.md say so; `openspec validate
  hook-client-server-halves --strict` passes; `make lint`, `make test`, the integration
  tests, `make test-js` and `ci-ok` are green; `make test-live-local` passes for the four
  CLIs on the pull request's head.
- AC-9: The manual check of the pull request passes on the human's macOS and on the Linux
  host with Kilo: an update in place under a running session, `lado stop` and `lado
  start` (the new arguments in a read-only agent's hook config), the way back to the
  previous release with the session stopped first.

## Impact

- Users: nothing changes. A read-only agent's "busy" status comes after its turn-start
  fingerprint instead of before it (usually under 0.2 s, at most the fingerprint's 2 s
  budget); the human accepted it.
- Agents launched before the update keep their hooks' argv and work until their next
  launch; `lado stop` and `lado start` write the new argv.
- The way back to the previous release: stop the session first (`lado stop`), then
  install, then `lado start`.
- Kits: nothing changes; the rule is the same for every agent, role, kit and provider.
- Specs: a new capability `agent-hook-halves`.
