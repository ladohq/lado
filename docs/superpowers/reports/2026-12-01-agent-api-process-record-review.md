# LAD-341 agent-api-process-record: review report

Pull request #389 `fix/lad-341-agent-api-record` → `main`. Scale: tweak, review precision.
Head reviewed: `140f4d2e`. Documents only: a new record `docs/design/agent-api.md` of the
Agent API's process model (the mandatory `lado server` and how it starts, where the socket
lives, the session loop moving into the server, `lado server stop` with running sessions,
the prototype's findings), each decision with its options, reason, status and source, and
links to it from `docs/design/agents.md` and `docs/design/modules.md`. No code changed.

## Rounds

1. Local, precision, `origin/main...1387dfa0`: three important findings and one minor
   (F1-F4) → build. `make lint` green; `make test`: 6502 passed, 14 skipped; openspec
   strict: valid.
2. Local, precision, delta `1387dfa0..140f4d2e`: F1-F4 resolved, no new finding. The new
   references to code checked (`providers/base.agent_env`, `agent_env.without_launch`, the
   launch's `TMPDIR` in `runtime.py`); the document equals the text in the change's
   `design.md`; the pull request's description matches the diff.

External 1, Claude Code GitHub Action (request 07:30:22Z, "Claude finished" 07:31:22Z):
8 findings, 5 confirmed (all minor, declined), 3 refuted. It read `docs/design/agent-api.md`
and the diff of `agents.md` and `modules.md`; the openspec files were checked locally.

External rounds used: 1 of 1.

## Findings

| ID | Finding | Level | Outcome |
|---|---|---|---|
| F1 | Row 2 (the hook's client starts the server) contradicted row 9 (the client needs no `LADO_HOME`): without it the client would start the server of `~/.lado` | important | fixed in `140f4d2e`: the client starts a server only with its own `LADO_HOME`, without one none |
| F2 | The socket's path came from the `TMPDIR` of whoever started the server: it could change between restarts and land in an agent's folder, against row 6 | important | fixed in `140f4d2e`: row 3 states the rules (stable across restarts, never in an agent's folder); the parent folder's source is now open until M2a, two options |
| F3 | `agents.md` and `modules.md` said both halves move into `lado server` | important | fixed in `140f4d2e`: only the server half moves |
| F4 | Sources named no commit of the code | minor | fixed in `140f4d2e` (`4626451a`) |
| E1 | The protocol's spec named in the present tense, though it does not exist yet | minor | declined: the sentence says the protocol is not here; the next step makes the path real |
| E2 | Row 5's "removed in M2a" reads as removal at the switch | — | refuted: the cell already says "one minor release after the default flips" |
| E3 | Row 3 mixes decided and open | minor | declined: the open part is in bold in Status |
| E4 | The prototype's unit test cannot be checked from the repository | minor | declined: the source is the prototype through #388, as for all its facts |
| E5 | Who starts a crashed host server when all agents run in containers | minor | declined: containers are a later stage; an open point there |
| E6 | The session lock of row 4 may block tool-call threads of row 11 | — | refuted: tool calls do not take `loop.take_lock` (`loop.py:84`) |
| E7 | Row 10's lean to option (b) not marked as unmeasured | — | refuted: the row says "(not measured in the prototype)" |
| E8 | A line break in `modules.md` at `agent_api.py` | minor | declined: style only |

Metrics: 2 local rounds, 1 external, 0 substitute; 9 findings confirmed (4 local, 5
external), 3 refuted; 0 findings in code changed by the developer's clean-up.

## Checks at `140f4d2e`

- `make lint`: exit 0
- `make test`: 6502 passed, 14 skipped
- `openspec validate agent-api-process-record --strict`: valid
- CI: `ci-ok` pass

## Not checked, residual risk

- No manual check and no live run: documents only.
- No test checks the links of `docs/design/*.md` (`tests/test_agents_md.py` reads only
  AGENTS.md); the reviewer opened each by hand.
- Row 10's option (b) is not measured, as the row says.
- The socket's parent folder, decided in the approved design, is open until M2a after F2.
- The external reviewer is the same model family; its findings weigh accordingly.
