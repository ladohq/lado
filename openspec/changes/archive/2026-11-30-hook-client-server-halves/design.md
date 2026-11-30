## Context

`hooks.main(event, session, agent, instance)` (`lado hook <event> --session S --agent A
--instance I`, `providers.base.hook_argv`) runs, in one `try`:

1. stdin; the `lado.db` check (gone after `lado stop`: exit 0);
2. `agent_token.refusal("hook", os.environ, ...)` before any read of state;
3. the launch fence (`current.instance != instance`: exit 0);
4. `provider.parse_event`, `deadline(provider, event, began)`, `handle(...)`;
5. `print(output)`, then `_mark_printed` when the CLI takes the output once printed;
6. on an exception: `hooks.log`, `telemetry.record(f"hook:{where}")`,
   `state.output_not_taken(since=started)`.

A read-only agent's fingerprint is taken inside `handle`: at `PROMPT_SUBMIT` after the
status is `busy` (`_turn_start`), at `TURN_END` after the reply and unread checks and before
the queue is handed over (`_turn_end`), by `_fingerprint`, from the agent's `cwd` and the
session's `repo` in `lado.db`, within `deadline` (the provider's `hook_limit` from the
hook's start, less `STARTUP_RESERVE` and `QUEUE_RESERVE`). The baseline file
(`hooks.BASELINE`, the agent's config folder) keeps the turn's open, continued or closed
fingerprint.

The native events that take a fingerprint map statically onto `PROMPT_SUBMIT` and
`TURN_END` in every provider's `events` (Claude Code `UserPromptSubmit`, `Stop`,
`StopFailure`; Codex `UserPromptSubmit`, `Stop`, `Interrupt`; Kilo and OpenCode
`chat.message`, `session.idle`): `parse_event` gives those natives no other neutral event.

## Decisions

- D1. Modules. `agent_client.py` imports the standard library and `lado.fingerprint` (git
  only) and nothing of LADO's state; it holds `TOKEN_VARIABLE` (`"LADO_AGENT_TOKEN"`,
  which `agent_token.VARIABLE` now names, one source), the dataclasses `HookCall` and
  `Answer`, `STARTUP_RESERVE`, `QUEUE_RESERVE`, `deadline(limit, began)`, `budget(by)`,
  `take_snapshot(cwd, repo, limit, began)`, and the two calls `hook_event(token, call)`
  and `hook_done(token, call, answer, failure)`, each a lazy `from lado import agent_api`
  and the same call there. `agent_api.py` holds the server half: `hook_event`,
  `hook_done` and `_mark_printed`, moved from `hooks.py`. `hooks.py` keeps `handle`,
  `_idle`, `_wait_for_mcp`, the turn's start and end, the baseline, the reminders and
  `_log`, all of them the server half's logic, which `agent_api` calls; `_wait_for_mcp`
  stays there although the brief named it among what moves, because `handle` calls it and
  `tests/test_runtime.py` sets `hooks.MCP_READY_TIMEOUT` (the suite stays unchanged). And
  `main` as the client's entry (the name `lado.cli` and the tests call). `hooks` imports
  `STARTUP_RESERVE`, `QUEUE_RESERVE` and `budget` from `agent_client`, so
  `hooks.STARTUP_RESERVE` and `hooks.budget` stay the same objects; `hooks.deadline(provider,
  native, started)` stays for the server's own fingerprint and is
  `agent_client.deadline(provider.hook_limit(native), started)`.
- D2. `HookCall` (frozen): `native`, `session`, `agent`, `instance`, `payload`, `began`
  (`time.monotonic()` at the hook's start), `started` (`time.time()`, for `since=`),
  `snapshot` (`None`, `{"fingerprint": <Fingerprint>}` or `{"failed": <reason>}`). `Answer`
  (frozen): `output` (the text to print), `provider` and `where` (the neutral event, for the
  journal of a failed print). `hook_event` returns `None` when there is nothing to print.
  `began` is a monotonic time and means something only in the same process: when the halves
  part, the server gets the time left instead; nothing outside the old-argv fingerprint (D6)
  reads it on the server side.
- D3. The client (`hooks.main(event, session, agent, instance, read_only=None,
  limit=None)`):

  ```
  began, started = time.monotonic(), time.time()
  token = os.environ.get(agent_client.TOKEN_VARIABLE)
  try:
      payload = sys.stdin.read()
      snapshot = agent_client.take_snapshot(*read_only, limit, began) if read_only else None
      call = HookCall(event, session, agent, instance, payload, began, started, snapshot)
      answer = agent_client.hook_event(token, call)
      if answer:
          print(answer.output, flush=True)
          agent_client.hook_done(token, call, answer, None)
  except Exception as exc:
      agent_client.hook_done(token, call_or_bare_call, answer_or_none, exc)
  return 0
  ```

  `hook_done` with a failure is called inside `contextlib.suppress(Exception)`; a failure
  before `call` exists uses a call with an empty payload and no snapshot. `hook_event`
  itself never raises: the server half catches its own errors as `hooks.main` does today.
- D4. The baseline stays with the server half (`hooks._turn_start`, `_turn_end`,
  `_write_baseline`, `_compare`): the `continued` state follows the server's answer, the
  turn's start or end follows its parse of the event, and the comparison ends in state
  writes (`runtime.repo_changed`, `runtime.repo_check_failed`). Only the git work moves:
  `_fingerprint(session, me, by, snapshot=None)` uses the client's snapshot when there is
  one (a `failed` one goes the same way as a `FingerprintError` today: the `hooks.log` line
  and `repo_check_failed` with the reason) and takes it itself only without one. The
  brief named the baseline among what moves; the human accepted this narrower cut on
  2026-11-30. `handle(provider, event, session, agent, deadline=None, snapshot=None)`
  passes it on.
- D5. `take_snapshot(cwd, repo, limit, began)`: `by = deadline(limit, began)`; with
  `budget(by) < fingerprint.MIN_BUDGET` it is `{"failed": "no time left in the hook"}`;
  else `fingerprint.take(cwd, repo, budget(by))`, a `FingerprintError` giving
  `{"failed": str(error)}`. The texts are those of `hooks._fingerprint` today. It runs
  before the server half, so a hook that the server then refuses (a wrong token, an
  earlier launch) has run git for nothing; git there is read-only
  (`--no-optional-locks`).
- D6. The previous argv. Without `--read-only` the snapshot is `None` and `handle` takes the
  fingerprint as today (D4), with `hooks.deadline(provider, native, began)`. With the new
  argv a read-only agent's turn hooks always bring a snapshot, so the server never takes
  one for them; a snapshot on a hook of a normal agent is ignored, as `handle` takes none.
- D7. The arguments. `lado hook` gets `--read-only CWD REPO` (`nargs=2`) and `--limit
  SECONDS` (`type=float`). `base.hook_argv(agent, event)` keeps its signature: for
  `agent.read_only` it looks its provider up by `agent.provider` (a lazy import of the
  registry, which `base` cannot import at its top) and, when
  `provider.events.get(event)` is `PROMPT_SUBMIT` or `TURN_END`, appends `--read-only
  agent.cwd <session repo>` (`state.get_session(agent.session).repo`) and, when
  `provider.hook_limit(event)` is not None, `--limit <f"{limit:g}">`. `hook_command` is
  `shlex.join` of it as before, so Codex's hook trust hash follows the command. The
  plugins pass argv arrays through (`opencode_plugin.js`, `opencode_tui_plugin.js`); paths
  with spaces need nothing more. The `cwd` and `repo` are written by LADO, never taken from
  the hook's environment or payload: a CLI may run a hook in another folder than the
  agent's.
- D8. Only what is used: `--limit` is written only with `--read-only`, as nothing else
  reads it; every other hook's argv is the previous one byte for byte. A normal agent's
  config therefore does not show the new build; the manual check looks at a read-only
  agent's hooks (the sdlc kit's reviewer, the epic kit's plan-critic) or at the install's
  `direct_url.json` (the human's choice, 2026-11-30).
- D9. The event class is not read. The client knows which hooks take a fingerprint from its
  arguments, written per event by `hook_argv` from the provider's `events`; nothing acts on
  `event_class` until the server leaves the process (a notification then answered at once).
  The fingerprint stays where the class rule wants it: a turn's start needs an answer, and
  the client takes it before it returns to the CLI. Claude Code's `StopFailure` and Codex's
  `Interrupt` are notifications and still take the turn end's fingerprint, as today.
- D10. The way back. The previous LADO's `lado hook` refuses unknown arguments (argparse:
  usage on stderr, exit 2), and Claude Code treats a hook's exit 2 as a block (a turn-start
  hook drops the prompt). So a read-only agent launched by this version must not run under
  the previous one: the way back is `lado stop`, then the install of the previous release,
  then `lado start`, which writes the previous argv. docs/design/agents.md and the manual
  checklist say so. This version does not learn to ignore unknown arguments: it would drop
  them silently, and nothing needs it yet.
- D11. Order at a turn's start. The client's fingerprint now comes before the server sets
  the agent `busy` and confirms the prompt: the status changes after the fingerprint (under
  0.2 s on a small repository, at most `fingerprint.BUDGET`). The repository is the same
  at both moments (the CLI waits for the hook), so the comparison is unchanged. At a turn's
  end the fingerprint moves before the reply and unread checks, which touch no file. The
  human accepted it on 2026-11-30.
- D12. Errors and the journal. `agent_api.hook_event` keeps today's `try` around steps 1–4
  and 6 of the Context: `SchemaError` to `hooks.log` only; any other exception to
  `hooks.log`, `telemetry.record(f"hook:{where}", exc, provider, session, agent)` and
  `state.output_not_taken(since=call.started)`; it returns `None` then. `hook_done(...,
  failure)` writes the same three for a client failure, `where` the answer's neutral event
  or the native one before any answer. `hook_done(..., None)` runs `_mark_printed` when the
  provider's `output_taken_when_printed`; it checks the token and the `lado.db` again (a
  call of the server half checks its caller), which costs one HMAC and no line in
  `hooks.log` (the no-token marker is there already).
- D13. Time. The new path adds two imports (`agent_client`, `agent_api`) and one more token
  check per answered hook; the fingerprint costs what it did. The build measures a hook's
  wall time, the median of 20 runs, on main and on the branch for a normal agent's `Stop`
  and a read-only agent's `UserPromptSubmit`, and records it; more than 50 ms slower is a
  stop and a question.
- D14. Tests at the lowest layer: the client's imports, `hook_argv`'s argv per provider, the
  snapshot's rules and the two calls are unit tests (`tests/test_lazy_imports.py`,
  `tests/test_hook_halves.py`); the previous argv and the new one across processes are
  integration tests with the fake agent, whose provider writes its hooks by
  `base.hook_argv` and, on a flag, the previous shape. `make test-js` covers the plugins'
  argv; the live run of the four CLIs runs the new argv for real.
