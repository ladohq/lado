# LAD-342 agent-api-protocol: review report

Pull request #390 `feature/lad-342-agent-api-protocol` → `main`. Scale: full, review
breadth first. Head reviewed: `6d2568af`. Documents only: a new capability `agent-api`
(24 requirements) for the Agent API's protocol between a hook's or MCP front's client and
`lado server` (version and handshake, the launch token and what it allows, hook events and
their two classes, the on-disk queue, message delivery, tool calls across a server restart,
long operations, deadlines on both sides, the hook's age instead of timestamps, errors);
`docs/design/agent-api.md` decisions 6 and 11 and `docs/design/agents.md`'s hook table point
at the spec. No code changed.

## Rounds

1. Local, breadth, `origin/main...24911d4d` (lenses: spec, comments and descriptions,
   silent failures, general, architecture against AGENTS.md; tests and types skipped:
   documents only): F1-F4 → build.
2. Local, precision, delta `24911d4d..41950da6`: F1-F4 resolved. Then external 1, Claude
   Code GitHub Action (answer 10:15:58Z; `proposal.md`, `tasks.md`, `docs/superpowers/*`
   not read externally): E1-E19 → build.
3. Local, precision, delta `41950da6..6d2568af`: every fix checked, no new finding; the
   count of 24 requirements agrees in `proposal.md`, the design doc and the PR description.
   Then external 2 (answer 10:33:53Z; the deltas of `spec.md`, `design.md`, `proposal.md`
   and the design doc read): G1-G7, none important.

External rounds used: 2 of 2.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| F1 | A version refusal marked the current launch "refused" without checking its token | important | fixed in `41950da6`: marked only with a valid token; scenario "An unknown version without a valid token" |
| F2 | After an outage without a server restart the agent stayed "busy" for good | important | fixed in `41950da6`: the queue is applied before each live request of the launch; scenario "An outage without a restart" |
| F3 | `GET /health` without a token against "a token on every route" | minor | fixed in `41950da6` |
| F4 | The client's deadline was derived from the CLI's `hook_limit` | minor | fixed in `41950da6`: `Lado-Wait` |
| E1 | The "key gone" mark fired on a forged key id | important | fixed in `6d2568af`: only when the key is gone on the server's side; scenario "A forged token" |
| E2 | Where the identity comes from with an unknown version | — | refuted: the token carries `[session, agent, instance]` with its own version |
| E3 | Answer and operation ids not bound to the launch | minor | fixed in `6d2568af`: key (launch, id), another launch's id is 404 |
| E4 | Queue records without a token; mounting into a container | minor | declined: the record's open decision 10; the threat model is the next step |
| E5 | 409 before 401 for an agent before tokens; versions without a token over TCP | minor | declined: the order is explicit; versions are no secret |
| E6 | A body without a declared length (chunked) | minor | declined: the number and the limit's test belong to the build |
| E7 | A repeated id while the first is still handled | minor | fixed in `6d2568af`: waits for the first's answer or 503; scenario |
| E8 | A tool call cut by a server crash mid-execution ran again | important | fixed in `6d2568af`: requirement 24, the id recorded "started" before the effect, error "restarted during <tool>; check … before calling it again" |
| E9 | A stored end-of-turn answer typed twice | — | refuted: `runtime.HOOK_OUTPUT_WAIT` (hook limit + 15 s) far exceeds the 10 s of retries |
| E10 | The outage's length not computable "from ages"; a queued event dated by read time | important | fixed in `6d2568af`: from `written` and `age` on the client's clock, the event is late; scenario with a clock −40 s |
| E11 | A notification queued on a 4xx refusal too | minor | fixed in `6d2568af`: only when the server is unreachable; scenario "A refused notification" |
| E12 | The session-start budget: 10 s against "25 s or more"; scenario `Lado-Wait: 8` | minor | fixed in `6d2568af`: the ceiling for retries only; scenario `8.5` |
| E13 | Confirmation by identical text | minor | declined: behaviour older than the change (`state.confirm_sent`) |
| E14 | The hold is lifted by any request | minor | declined: the first retry at 15 s exceeds the 10 s ceiling |
| E15 | Wall-clock collision or rollback in a record's name | minor | declined: a launch's hooks run one after another |
| E16 | The queue folder per agent, not per launch | minor | fixed in `6d2568af`: `api-queue/<instance>/` |
| E17 | `Lado-Age` on every request against D1 | minor | fixed in `6d2568af` |
| E18 | A record older than 24 h loses its replay guard | minor | declined: the queue is read at start and on clean-ups |
| E19 | Links to `openspec/specs/agent-api/spec.md` dangle before the archive | — | refuted: the integrator archives at the merge |
| G1 | A notification on a 5xx other than 503 goes neither to the queue nor to "refused" | minor | declined: another 5xx is the server's error, logged by the server; the build names the class |
| G2 | A "started" record does not tell a crashed server from a slow one | — | refuted: the server knows its requests in flight |
| G3 | The "restarted during" error for read-only tools too | minor | declined: only the front's automatic retry of the same id gets it |
| G4 | The hook event's effects and its id not said to commit together | minor | declined: "handled exactly once" already sets the outcome |
| G5 | The outage's start "by the first record" may not be the earliest | — | refuted: a launch's hooks are sequential |
| G6 | The "key gone" rule reads the launch from an unchecked token | minor | declined: safe, only the mark changes |
| G7 | `Lado-Wait` on retries | minor | declined: D14 already says the request's timeout is the budget left |

Metrics: 3 local rounds, 2 external, 0 substitute; local 4 confirmed (2 important, 2
minor), 0 refuted; external 21 confirmed (3 important, 18 minor), 5 refuted; 0 findings in
code changed by the developer's clean-up (no code).

## Checks at `6d2568af`

- `openspec validate agent-api-protocol --strict`: valid
- Trial archive + `openspec validate --specs --strict`: 99 passed, 0 failed
- `make lint`: exit 0
- `make test` (developer): 6502 passed, 14 skipped
- CI: `ci-ok` pass (run 46626065728)

## Not checked, residual risk

- No manual check and no live run: documents only; integration, UI, smoke and live tests
  not run locally (CI ran them; the smoke skipped by the skip list).
- The protocol's numbers (10 s, 2 s, 60 s, 24 h, the queue's limits) are first estimates;
  the build measures them.
- The hook table's "not checked" rows of each CLI are to be checked before the server mode
  becomes the default, as the spec requires.
- Open, outside this change (`design.md`, Open items): key rotation, moving `hooks.main`,
  Q-2, the socket in a container, the socket's parent folder.
- The external reviewer is the same model family; its findings weigh accordingly.
