# LAD-331 hook-client-server-halves: review report

Pull request #379 `feature/lad-331-hook-client-server-halves` → `main`. Scale: full,
review breadth first. Head reviewed: `686cc8b0`. `lado hook` is split into two halves in
one process: the server half `agent_api.py` (`lado.db`, the token checked before any read
of state, the launch, the event, `hooks.handle`, `_mark_printed`, the MCP wait) and the
client half `hooks.main` with `agent_client.py`, which holds no LADO state and takes a
read-only agent's fingerprint before it returns. Two new hook arguments, `--read-only
<cwd> <repo>` and `--limit <s>`, carry what the client needs; the previous argv is still
accepted. What the agents and the user see is unchanged.

## Rounds

1. Local, breadth, `origin/main...6b0c7301` (spec, tests, silent failures, comments,
   types, general, architecture against AGENTS.md; no UI): F1, F2.
2. Local, precision, the delta `6b0c7301..0976c6b6`: F1 fixed, nothing new. External 1,
   Claude Code GitHub Action (comment 7278212126): all risky code read (`agent_api`,
   `agent_client`, `hooks`, `providers/base`, `cli`, `agent_token`, `fingerprint`): F3,
   F4, F5.
3. Local, precision, the delta `0976c6b6..686cc8b0`: F3 and F5 fixed, F6. External 2
   (comment 7278561807, request 12:31:22Z, answer 12:32:02Z): the delta read, no blocker,
   every decision on the findings accepted.

External rounds used: 2 of 2.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| F1 | No test failed when the client stopped taking the fingerprint: the server silently took it itself | important | fixed in `94adc44f`: `tests/test_hook_halves.py::test_a_hook_with_read_only_takes_the_fingerprint_in_the_client_before_the_server` and the argv check in `tests/integration/test_read_only.py`, both red on the mutation |
| F2 | `hook_done(..., exc)` called without the `suppress` of D3 | minor | declined: `hook_done` catches everything itself; the external reviewer agreed |
| F3 | An error of the fingerprint other than `FingerprintError` (a `UnicodeDecodeError` on a file name that is not UTF-8) lost the turn's start: no "working" status, no `confirm_sent`, the message stayed `sent` | important | fixed in `85d732bc`: `agent_client.snapshot` turns any error into a failed check; `test_an_unexpected_error_of_the_client_s_fingerprint_still_starts_the_turn` red without the fix |
| F4 | `hook_argv` fails when the session row is missing | minor | declined: hook configs are written only when an agent starts in an existing session |
| F5 | An unclear comment in `agent_api.hook_done` | minor | fixed in `85d732bc` |
| F6 | An unexpected fingerprint error reaches only `hooks.log` and `repo_check_failed`, not the error journal; the text lacks the file name | minor | declined: the lead sees it once per launch; the known cause is a BACKLOG.md entry (`c1fd1bf7`) |

Found on the way: `fingerprint.take` reads git's output in the locale's encoding, so a
file name that is not UTF-8 breaks a read-only agent's repository check; BACKLOG.md, P2
(`c1fd1bf7`).

## Checks

`make lint` green; `openspec validate hook-client-server-halves --strict` valid, the trial
archive with `validate --specs --strict` 97 passed; `test_hook_halves`,
`test_read_only_hooks`, `test_lazy_imports` 41 passed; integration `test_read_only` 3
passed; CI on `686cc8b0` green including `ci-ok`. By the developer, not rerun by the
reviewer: `make test` 6450 passed, 14 skipped; `make test-live-local` on `686cc8b0` green
for all four CLIs.

The manual check of AC-9 (task 6.4) passed on both machines: on macOS by the human with
Claude Code on `686cc8b0` (update under a live session, restart, the way back with `lado
stop`, no traceback; a read-only agent's change seen on the previous argv and on the new
one), and on Linux by the supervisor with Kilo on a build of `6b0c7301` (only F3's fix
came after it).

## Not checked

- The change touches `hooks.py` and `providers/base.py`; the live run is the developer's.
- The way back to an earlier release starts with `lado stop`: the earlier LADO refuses
  the new hook arguments (D10, accepted by the human).
