# The hook in two halves: design

Task: LAD-331. Change: `openspec/changes/hook-client-server-halves/` (its proposal, the
delta of the new capability `agent-hook-halves`, and `design.md` with decisions D1–D14).
This document puts them together for a reader new to the work.

## 1. The problem

`lado hook` is one function, `hooks.main`, that owns both sides of an agent's hook: it
reads what the CLI sends on stdin, checks the agent token, reads and writes `lado.db`,
takes a read-only agent's git fingerprint and prints the answer. LADO's Agent API moves the
state behind one server, and the hook becomes its client. What belongs to the agent's side
(stdin, the fingerprint of the agent's worktree, the print) must then run without LADO's
state; what belongs to the server (the token, the launch, the event, the statuses) must run
without the agent's worktree.

Root cause: the hook was written as one process with both sides, and the fingerprint is
taken in the middle of the state update, from the agent's row (`cwd`) and the session's row
(`repo`).

## 2. What is built

```
CLI ──stdin──> lado hook <event> --session S --agent A --instance I [--read-only CWD REPO [--limit N]]
                 │
                 │  client half: hooks.main + agent_client (no lado.state / runtime / tmux)
                 │    payload = stdin
                 │    snapshot = take_snapshot(CWD, REPO, N, began)   only with --read-only
                 │    answer = agent_client.hook_event(token, HookCall(...))
                 │    print(answer.output); agent_client.hook_done(token, call, answer, None)
                 │
                 └─ in the same process ─> server half: agent_api
                      lado.db there? token (agent_token.refusal)? this launch?
                      parse_event → hooks.handle(…, snapshot) → Answer | None
                      hook_done: mark printed, or log a client failure
```

The four steps of a hook as they run today keep their order but one: a read-only agent's
fingerprint now comes before the server half, so at a turn's start the agent shows `busy`
after the fingerprint instead of before it (usually under 0.2 s; the human accepted it).

## 3. Options weighed

| Option | Long-term cost |
|---|---|
| A (taken): the client gets `cwd` and `repo` in its arguments and takes the fingerprint before it calls the server | two small modules, two arguments on a read-only agent's turn hooks; the transport later replaces two function bodies |
| B: the client asks the server for `cwd` and `repo` first | a round trip more inside the CLI's hook limit, at every turn's start and end, for values that never change in a launch |
| C: the server keeps the fingerprint | the server needs the agent's worktree, which an isolated agent's server will not reach; the problem moves to the transport step |

Held against the principles (AGENTS.md):

- **Neutral core.** The rule is one: the arguments follow the provider's own `events` and
  `hook_limit`; all four CLIs pass argv unchanged (Claude Code's and Codex's hook commands,
  the OpenCode family's plugin options).
- **One source of truth.** The token's variable name, the reserves and the deadline rule
  live once, in `agent_client`, and `agent_token` and `hooks` name them from there.
- **No silent drops.** A fingerprint that fails in the client reaches the server as its
  reason and is told as before. The previous LADO refuses the new arguments loudly; the way
  back stops the session first.
- **Only what is used.** `--limit` comes only with `--read-only`; no other hook changes; the
  event class is not read yet.

## 4. Decisions in short

The full list is `design.md`. The ones a reviewer meets first:

- The baseline file stays with the server half (D4): its states follow the server's parse
  and answer, and its comparison ends in state writes. Only the git work moved.
- The print is confirmed by a second call, `hook_done` (D3, D12): the server marks the
  handed-over messages printed after the print, as today, and a failed print or a client
  failure leaves them to be typed in.
- The previous argv works (D6): no `--read-only` means the server takes the fingerprint
  itself, from the agent's row.
- `hook_argv` keeps its signature and finds the provider by `agent.provider` (D7).
- The class is not read (D9); the fingerprint is still taken before the client returns.
- The way back stops the session first (D10).

## 5. Tests

| Requirement | Layer | Test |
|---|---|---|
| The client loads no state | unit | `tests/test_lazy_imports.py`, red first |
| The server checks the token before any state | unit | `tests/test_hook_halves.py` (spy on `state.get_agent`) |
| A printed answer is confirmed after the print | unit | `tests/test_hook_halves.py`; `tests/test_runtime.py` and `tests/test_error_journal.py` unchanged |
| A read-only agent's turn hooks carry the arguments | unit, plugins | `tests/test_hook_halves.py` per provider; `tests/test_providers.py`, `tests/test_codex.py` unchanged; `make test-js` |
| The client takes the fingerprint | unit, integration | `tests/test_hook_halves.py`; `tests/integration/test_read_only.py` on the new argv |
| The previous argv keeps working | integration | new test in `tests/integration/test_read_only.py`, fake agent on the previous argv |
| Everything else unchanged | unit, integration | the whole suite; protecting files: `test_read_only_hooks.py`, `test_providers.py`, `test_runtime.py`, `test_liveness.py`, `test_error_journal.py`, `test_recommendation.py`; integration `test_agents`, `test_read_only`, `test_mid_turn_messages`, `test_human_messages`, `test_session_loop`, `test_agent_liveness` |
| Real CLIs | live | `make test-live-local`, the four CLIs, on the pull request's head |

The hook's time is measured on main and on the branch (D13); more than 50 ms slower per
event stops the build for a question.

## 6. The manual check

The pull request carries the checklist from its first push. It runs on the human's macOS
with an agent of their choice, and on the Linux host by the supervisor with Kilo, both
natively, by the same list; an agent on another machine can follow it.

Setup:

- A separate clone of the repository, `git switch <the pull request's branch>` there; the
  human's working copy is never switched.
- `env | grep -E 'LADO_|OPENROUTER|ANTHROPIC|CLAUDE_CODE'`, then `unset` what earlier checks
  left.
- A trial `LADO_HOME` (`export LADO_HOME=$(mktemp -d)`) and a trial repository: the real
  `~/.lado/lado.db`, tokens and keys are never attached or printed.
- The starting version: the last release on PyPI (`uv tool install --force lado==0.49.0`, or
  the newest one `pip index versions lado` names).
- The branch's build: `make dist` in the clone, then `uv tool install --force
  dist/lado-*.whl`. Its `lado --version` is the release's; tell it by the install's
  `direct_url.json` (a `file://…/dist/lado-…whl` URL) or by `--read-only` in a read-only
  agent's hook config.
- A session with a read-only role: a kit of one role with `read_only: true` (`kit.yaml`
  and `agents/reviewer.md`, their text in the pull request's checklist), installed by
  `lado kits add <folder>` and taken with the default kit, `lado start <repo> --kit
  default --kit quiet` (with `quiet` alone the session has no `worker` role, and a
  normal worker starts as a reviewer), so the check depends on no other kit or tracker;
  the sdlc kit's `reviewer` or the epic kit's `plan-critic` where those are set up. Every
  `lado start` below takes the same kits. On Linux with Kilo the steps name no CLI of
  their own.

Steps:

1. **Update in place.** Start the session on the release, spawn the read-only worker and a
   normal one, install the build without stopping the session. The agents keep working: a
   status reaches idle, a message is delivered, a worker reports. The read-only worker's
   hooks still have the previous argv (no `--read-only`), and a commit it makes is told to
   the supervisor (the server half's own fingerprint). Each agent launched by the release
   may write one more `no agent token` line at `lado stop` (its marker folder goes before
   its last hook).
2. **Restart.** Restart `lado ui` (its server writes the launches' configs), then `lado
   stop` and `lado start`. The read-only agent's turn hooks now carry `--read-only <cwd>
   <repo>` and, on Claude Code and Codex, `--limit`: Claude Code in the agent's
   `settings.json` under `LADO_HOME/agents/<session>/<agent>/`, Codex in its `config.toml`
   `[hooks]`, Kilo and OpenCode in the plugin options of their config there. Other agents'
   hooks are as before. The agents work, a worker reports, and a read-only turn shows no
   false "changed the repository".
3. **Way back.** `lado stop` first (the previous LADO refuses the new arguments), then `uv
   tool install --force lado==<the starting version>`, then `lado start`: the configs carry
   the previous argv again and the agents work. No schema change, nothing to restore.

`lado update` installs from PyPI only and stays an open check until the release candidate.
