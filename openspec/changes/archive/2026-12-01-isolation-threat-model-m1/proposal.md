Task: LAD-345

## Why

M1's gate (`docs/research/session-isolation-plan.md`, section 7) needs the threat model of
section 4 approved by the human with M0's first results in. Section 4 is still the working
version written before M0: threats T1-T11 and the columns M2b, M4, M4b, M5a, M5b. Since then
the experiments E9, E10, E14 and E15 ran, the Agent API's throwaway prototype (draft pull
request #388) and its protocol spec (`openspec/specs/agent-api`, with the process record
`docs/design/agent-api.md`) found new paths, and two threats were closed on the way
(`LADO_HOME` `700`, the GitHub login's takeover removed, both in 0.50.0).

Root cause of the gap: the plan left the threat model "a working version, approved at M1's
gate" (section "How M0 and M1 run"), and nothing brought the findings of M0, the prototype
and the protocol's review into it; they live in M0's reports, a session artifact of the
prototype, the protocol's design and its pull request's review.

Options:

1. **Update section 4 in place** (chosen; the development plan's M1-9 names it): the table
   gets the column M3 and the new rows, each with the milestone that closes it or "never"
   with the reason; notes under the table hold the details, so the cells stay short.
   Long-term cost: each later milestone keeps its column true, as the plan's header asks.
2. A separate threat-model document beside the plan. Cost: a second place for the same
   table, against one source of truth; the plan's milestones and section 6 refer to the
   rows by their ids.
3. Rows only for the new threats, the old ones left as written. Cost: the M3 column and
   E9's "Linux host only" change the old rows too; a table half old would contradict the
   plan's own Q2.

Held against the coming stages and the design principles: the table decides nothing a
later stage decides (the record's decision 10, M3-5's uid layout and queue folder, Q-4, Q5,
M4b's open item on T10 are named, with where they are decided); it is neutral to the agent
CLIs (no row depends on one CLI; T10 names Claude Code's files as an example, as before);
one source of truth: the facts are cited from M0's reports, the record and the spec, not
restated with other numbers.

## What Changes

Documents only; no code, test, API, CLI or schema change; no CHANGELOG line (users see
nothing); a patch, not a minor.

- **`docs/research/session-isolation-plan.md`, section 4** rewritten with the text of
  `design.md`, "The section": the sources and the attackers (a local process outside LADO
  added); the columns defined, M3 added between M2b and M4, "Today" the release with M1's
  fixes; rows T1-T11 with M3 and M0's results (E9's "Linux host only" in M4); new rows
  T12 (the setuid helper of M3-5b), T13 (the Agent API's TCP port), T14 (root at the entry
  of an agent's container), T15 (the on-disk queue without a token), T16 (the "refused"
  mark, what is left after the protocol's review), T17 (LADO's command lines in `ps`);
  five notes; a table "Closed on the way" with T18 (`lado.db` across uids, M1-10) and T19
  (the GitHub login's takeover, #391); "What M0 changed in the table"; the open items
  referred to.
- **The same file, the M1 row of section 7**: its content names `LADO_HOME` closed, its
  status says what is in at the gate.
- **The same file, "Names in this file"**: T1-T19.

## Scope

In: section 4, the M1 row and the names line of `docs/research/session-isolation-plan.md`.

Out of scope:

- **Code.** A threat that needs code now stops the build with a question to the human.
- **Deciding Q-1 to Q-11, Q1-Q5**, and the record's open items (Q-2, the socket in an
  agent's container, the socket's parent folder): referred to only; the brief of the task
  leaves them to their stages.
- **The stages after M1**: only their columns; their tasks in
  `docs/research/session-isolation-dev-plan.md` are not changed (M3-5 gets the queue's
  folder and the agents' uid layout as open items through the table, not through an edit of
  its task).
- **The plan's header, section 5 and the Russian retelling** (`session-isolation/plan-plain.ru.md`):
  M0's statuses are already there; the retelling is updated with the plan's next review.
- **A CHANGELOG line**: users see nothing.

## Acceptance

- AC-1: every row of the main table has a value in every column (Today, M2b, M3, M4, M4b,
  M5a, M5b, Never closed); a new row names the column that closes it or "never" with a
  reason.
- AC-2: each item of the task's scope is a row or a named entry of section 4 with its
  source: E9, E10, E14, E15; the M3 column; the setuid helper (M3-5b); the prototype's TCP
  port and the root at the container's entry; the protocol's D9 with what is left after
  the review's closed findings, the queue entries without a token and the container's
  queue mount, the versions answered without a token over TCP; `LADO_HOME` `700` (M1-10)
  and the GitHub login's takeover (#391) as closed.
- AC-3: the table contradicts neither `docs/design/agent-api.md` nor
  `openspec/specs/agent-api/spec.md` (the transports, the token's refusals, the queue, the
  "refused" mark, decision 10 open).
- AC-4: the section names no step of the epic and links nothing under `docs/epics/`; every
  relative link resolves.
- AC-5: `make lint` and `make test` green; CI `ci-ok` green.

## Impact

`docs/research/session-isolation-plan.md` only. The human approves the threat model with
this change at M1's gate.
