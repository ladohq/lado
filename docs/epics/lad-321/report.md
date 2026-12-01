# Readiness report: Session isolation, M1 — Agent API groundwork (LAD-321)

## Verdict

**Ready, no gaps.** All fourteen steps are done: S1–S8, S8b, S10, S11, S11b and S12 merged
into main, S9 a throwaway prototype whose draft pull request #388 was reviewed and closed.
The four items of the M1 gate are on main: the protocol spec, the process-model record, the
prototype's findings folded into both, and the threat model the human approved (#712). On
main's commit the checks are green, the epic's numbering is not in the product, and the
upgrade from 0.49.0 keeps the user's session, closes `~/.lado`, restarts the agent with a
token and goes back cleanly. `lado update` itself installs from PyPI only, so it is an open
check until the RC: moved into the release checklist `docs/releases/0.50.0.md`, which is not
a gap.

Checked: main at `56641ed2` (origin/main, PR #394, the last step), the branch strategy is
"every step into main" (no epic branch, so no merge was needed); the report is committed on
the run's branch on top of `00b2bd5d` (main merged into it).

## Results of all steps

| Step | Task, pull request, merge | Check | Evidence |
|---|---|---|---|
| S1 the smoke catches breakage | LAD-322, PR #370, 92155656 | every CLI's smoke calls `list_agents` and `send_message`; each fix seen red on a broken path; ≤ 60 s | CI 27/27; four deliberate breakages red; slowest 50.0 s (macOS) |
| S2 live runs on demand | LAD-323, PR #371, f3549937 | `make test-live-local` for one CLI or all, cost reported, no secret left | 4/4 green twice (≈ $0.115, $0.107); `no_secret_left` red on a leak; `live.yml` on main green (run 46255681879) |
| S3 `LADO_HOME` 700 (M1-10) | LAD-324, PR #372, 4b589a65 | unit (new 700, wide one closed, other owner reported), container `stat`, doctor line, CHANGELOG | negative cases red first; the human's manual check native macOS and Docker (#9040) |
| S4 artifacts only from the agent's folders (M1-4) | LAD-325, PR #373, 7359fa86 | unit (inside, outside, `..`, link out), integration refusal, spec, CHANGELOG, live run | live 4/4 ($0.122); manual check macOS/Codex (#9084) and Linux/Kilo (task/lad-325/linux-check) |
| S5 a token per agent (M1-1) | LAD-327, PR #374, 8eb0c012 | unit mint/verify, refusals red first, token never in argv or tmux; integration; update in place and back | live 4/4 ($0.118); manual check macOS/Claude Code (#9159) and Linux/Kilo (task/lad-327/linux-check) |
| S6a event classes as data (M1-2) | LAD-330, PR #376, 8493149f | unit: every event of every provider has a class, red with one untagged | 24 unit cases; no manual check, no live run (nothing reads the class; #668) |
| S6b the hook in two halves (M1-2) | LAD-331, PR #379, bf4d0bd1 | lazy-import test red first, old argv works (integration), `make test-js`, live run, update and back | live 4/4 twice ($0.077, $0.114); manual check macOS/Claude Code and Linux/Kilo (task/lad-331/linux-check) |
| S7 the `lado mcp` front as a proxy (M1-3) | LAD-332, PR #381, 5471b367 | lazy-import test red first, first `tools/list` +3 ms (limit 30), an old `lado mcp` keeps serving | live 4/4 (≈ $0.106); manual check macOS/Claude Code and Linux/Kilo, the same old PIDs serving |
| S8 the event-class table (M1-5) | LAD-334, PR #383, c0239116 | tables per CLI in docs/design/agents.md, a unit test parses them against the code | 24 cases; E1 red first; no manual check (#683) |
| S8b held test threads | LAD-335, PR #385, 2d930b34 | the leak reproduced red, then green; `make test` three times | tests only; review no findings |
| S9 the prototype (M1-6) | LAD-339, draft PR #388, closed unmerged | runs end to end on the human's Mac; findings | three runs exit 0 at 3e96830e; findings `lad-339-findings` on LAD-339 |
| S10 the process-model record (M1-8) | LAD-341, PR #389, 0470eb52 | `docs/design/agent-api.md` with its Decisions, S9's findings in | eleven rows; the human's answers #9558; merge_ok #696 |
| S11 the protocol spec (M1-7) | LAD-342, PR #390, 3ef0399a | `openspec/specs/agent-api/spec.md`, validate and trial archive green; #388 closed | 24 requirements; #9581, #698, #701; #388 closed 2026-12-01, its branch gone (`git ls-remote` finds none) |
| S11b `lado mcp` left after Kilo's exit | LAD-338, PR #393, 69cfe725 | cause named, unit and integration tests, live run, manual checks | live Claude Code 6 passed, Kilo 5 passed (≈ $0.042); 3 of 3 macOS and Linux |
| S12 the threat model (M1-9) | LAD-345, PR #394, 56641ed2 | section 4 of the isolation plan with M0's results, the setuid helper, the M3 column | T1–T19 over nine columns; approved by the human at merge_ok #712 after #711 |

### The M1 gate's four items on main

| Item | Where | Found |
|---|---|---|
| Protocol spec | `openspec/specs/agent-api/spec.md` | 24 requirements; `openspec validate --specs --strict` green |
| Process-model record | `docs/design/agent-api.md` | 42 lines, its Decisions table; linked from agents.md and modules.md |
| Prototype reviewed | PR #388 (closed, not merged), `lad-339-findings` | the findings folded into the record (S10) and the spec (S11); the draft carries "prototype, do not merge" in its title, not as a label (the label list is empty) |
| Threat model approved | `docs/research/session-isolation-plan.md`, "## 4. Threat model" | approved at #712 |

### The product's checks on what will be released (main, 56641ed2)

| Check | Result |
|---|---|
| `make lint` | green: `2138 files already formatted`, `All checks passed!`, exit 0 |
| `make test` | green: `6493 passed, 14 skipped, 1 warning in 95.42s`, exit 0 |
| `make test-js` | green: `# tests 39`, `# pass 39`, `# fail 0`, exit 0 |
| `openspec validate --specs --strict` | green: `Totals: 99 passed, 0 failed (99 items)`, exit 0 |
| CI on main's push of 56641ed2 (run 46711566365) | `success`, 27 of 27 jobs, none failed: integration, UI e2e, container (amd64, arm64), smoke |
| `live.yml` | last on main bf4d0bd1 (S6b's merge), green (run 46454618983); the steps after it ran their own live runs locally (S7, S11b); the RC runs it again (docs/release.md) |

Integration and UI tests were not run locally and `make web` not at all (no step changed
`web/`): the settings exclude them from a normal round, and CI's run on this very commit is
green.

### The epic's numbering

`git diff <merge>^1 <merge>` of each step's merge commit (92155656, f3549937, 4b589a65,
7359fa86, 8eb0c012, 8493149f, bf4d0bd1, 5471b367, c0239116, 2d930b34, 0470eb52, 3ef0399a,
69cfe725, 56641ed2), outside `docs/epics/`, for `S1`…`S12`, `S6a`, `S6b`, `S8b`, `S11b` as
words and `docs/epics/`: the only hits are the rule itself ("No step numbers of the epic,
nor `docs/epics/`…") in each step's `docs/superpowers/plans/…` file or archived openspec
change (`tasks.md`, `proposal.md`, `design.md`). None is a reference into the epic. A grep
of `src/lado/`, `docs/design/agent-api.md` and the six new specs finds none. Clean.

## Checked by hand

| Step | By whom, where | What |
|---|---|---|
| S1, S2 | nobody (tests only, open question 4 at plan_ok #642) | — |
| S3 | the human, native macOS and Docker | an open `~/.lado` closed, doctor, update under a live session, restart, rollback to 0.49.0 (#9040) |
| S4 | the human (macOS, Codex); the supervisor (Linux, Kilo) | an artifact from the worktree works, one from `~/.lado/lado.db` and a link out refused (#9084, task/lad-325/linux-check); design-studio not checked |
| S5 | the human (macOS, Claude Code); the supervisor (Linux, Kilo) | update in place under a session, restart with tokens, way back (#9159, task/lad-327/linux-check) |
| S6a, S8, S8b | nobody (nothing an agent or a user notices; the human asked at #668, #683) | — |
| S6b | the human (macOS, Claude Code); the supervisor (Linux, Kilo) | a read-only agent's change on both argv shapes, update in place, restart, way back (task/lad-331/linux-check) |
| S7 | the human (macOS, Claude Code); the supervisor (Linux, Kilo) | a tool call per CLI, the old `lado mcp` PIDs serving after the install |
| S9 | the human, their Mac (Docker Desktop 29.9.3) | the prototype's script, rounds 1, 2 (not counted), 2 repeated |
| S10, S11, S12 | the human read and approved (#696, #701, #712) | documents only |
| S11b | the human (macOS, Kilo 7.8.3, by an agent); the supervisor (Linux, Kilo 7.8.8) | 3 of 3 no `lado mcp` left, gone 0.04–0.18 s |

Never checked by hand: `lado update` itself (PyPI only; the RC); a refused token in a live
run (shown by tests only); Codex and OpenCode on macOS after S5–S7 (the live runs cover
them, the manual checks used Claude Code and Kilo); S3's image on Linux (the Mac only, plus
the container tests in CI); S4 with design-studio. Of these only `lado update` is in a
step's Check; it went to the release checklist.

## Upgrade from the previous version

Run here natively, by docs/install.md's PyPI path, in a folder of my own under `$TMPDIR`
(its own `HOME`, `LADO_HOME`, uv tool folders, `GH_CONFIG_DIR` and tmux socket
`lado-delivery-upg`; statistics and the update check off), removed by name afterwards.

1. `uv tool install lado==0.49.0` from PyPI → `lado 0.49.0`. A test repository with its own
   commit author, `~/.lado` made `755` first (an install before 0.50.0). `lado start <repo>
   --name upg --provider opencode` → `Started session "upg"`; the agent idle; lado.db schema
   44, mode 644.
2. The new build: a wheel of main 56641ed2 (`uv build --wheel`), installed over it with `uv
   tool install --force` with the session running (`direct_url.json` names the wheel).
   `lado ls` refuses: `… has schema version 44 and this LADO would upgrade it to 45 under the
   running sessions: "upg". … Stop them first (lado stop --all), then run this again; nothing
   was changed`. A hook of the running (0.49.0-launched) agent, with its old argv and no
   token, writes `no agent token: launched by an earlier LADO, accepted until its next
   launch`, then `lado.db has schema version 44 and this LADO knows 45: LADO was upgraded
   under a running session. Run lado stop --all, then lado start …`.
3. `lado stop --all` → `Stopped session "upg"`, `lado: upgraded lado.db from schema 44 to
   45; its backup is …/backups/lado.db.schema-44`.
4. `lado start <repo> --name upg` → `Resumed session "upg" …`; the agent idle in 30 s;
   `~/.lado` now `700`, `agent-api/` and `agent-api/keys/` `700`, one key file `600`; the
   agent's process has `LADO_AGENT_TOKEN=v1.…` in its environment, no token in any process's
   argv, none in tmux's environment, no hook refusal; `lado doctor`: `[ok  ] LADO's folder:
   …, closed to other users`.
5. The way back as docs/install.md's "Installed otherwise" says: `lado stop --all`, `lado
   server stop`, `uv tool install --force lado==0.49.0`, `backups/lado.db.schema-44` copied
   over lado.db. `lado start` → `Resumed session "upg"`, the agent idle on 0.49.0; `~/.lado`
   stays `700`, `agent-api/keys/` stays on disk unused.

What works: the session and its history across the upgrade and back, the folder closed, the
token, doctor, the way back. Nothing of the user's disappears; what changes is said: the
folder's mode by the CHANGELOG (0.50.0, Improved), the schema by the upgrade's line.
`lado.db` keeps its mode 644 inside the closed folder, by S3's design (files already there
keep theirs).

One observation, not of the epic: 0.50.0 moves the schema (44 → 45, LAD-340's PR #391,
outside the epic). So S5's, S6b's and S7's results "an in-place install under a running
session keeps the old agents working" hold for a build without a schema change only; on
0.50.0 such an install stops the old agents' status updates until `lado stop --all` and
`lado start`, with the cause and the way out in `hooks.log` and in every CLI command. This
is the product's rule for every schema change, and the documented paths (`lado update`, and
"stop, install, start" by hand) stop the sessions first. It is an item of the release
checklist, so the RC shows it as expected.

Not run here: `lado update` itself (it installs from PyPI only, and it refuses agents), and
the image's update (no Docker in this container; docs/release.md 4.6 runs it on every first
RC; S3's manual check ran the branch's image on an old volume and back).

## Missing

Against the brief's "done":

| "Done" item | Covered by |
|---|---|
| the protocol spec merged in `openspec/specs/agent-api/` | S11 (PR #390) |
| the process-model record merged in `docs/design/agent-api.md` | S10 (PR #389) |
| the prototype reviewed | S9 (findings), S10 and S11 folded them in, #388 closed |
| the threat model approved, with E9, E14, E15, E10, the setuid helper and the M3 column | S12 (PR #394, #712) |
| every launch carries a verifiable token | S5 and the upgrade above |
| `lado hook` and `lado mcp` split into a client and a server half, in one process | S6a, S6b, S7 (S8 the table) |
| the two security fixes shipped | S3, S4 (CHANGELOG 0.50.0) |
| every step merged with `ci-ok` green, its live run and manual check passed | the table above (live runs and manual checks where the step's Check names them) |

The readiness checklist:

| Topic | Covered by |
|---|---|
| Goal and "done" | the gate's four items above, every step's check |
| Users and how they use it | S3 and S4 (the human's checks), S10 and S11 for M2a's developers |
| Scope and what is out | the plan's Steps and Later; M2a and later, Q-1…Q-9 out |
| Data and migrations | no schema change by the epic (S5, #9106); the key files 600 under `agent-api/keys/` (the upgrade above) |
| Secrets and credentials | S5 (token never in argv nor tmux, checked above too), S4 (no artifact of `lado.db` or a token file), S3 (700), S2 (`no_secret_left`) |
| Update and rollback | S3, S5, S6b, S7 by hand; the upgrade and the way back above; `lado update` in the release checklist |
| Removal | everything new is under `LADO_HOME`, which `lado uninstall` removes |
| Platforms | four CLIs in the smoke and the live runs, Linux and macOS (CI, the manual checks), Docker (S3) |
| Observability | `hooks.log` and the error journal (S5; the lines above), the refusal's text (S4), doctor (S3; above) |
| Tests and what only a human can check | each step's Check; never checked by hand above |
| Documentation | docs/design/agents.md, modules.md, artifacts.md, kits.md, cli.md, the new agent-api.md and six new specs; CHANGELOG 0.50.0 (S3, S4, S11b) |

Nothing missing.

### Later (moved by the human or the plan, not missing)

- Kilo's and OpenCode's prompt on the agent's temporary folder — LAD-328, merged (PR #375).
- Flaky tests LAD-326, LAD-329 (fixed, PR #377, #378) and LAD-344 (Backlog).
- A read-only agent's check on a non-UTF-8 file name (BACKLOG P2, S6b's F6).
- A refused token shown only in `hooks.log`, the message typed again up to 4 times (S5) — the
  spec answers it, built in M2a.
- A scripted model endpoint beyond the smoke; the live run in CI on pull requests; two
  Claude Code smoke tests past 60 s (BACKLOG P2); the live run's cost read late.
- The MCP front's answer cache under `LADO_HOME` (M2a); unhandled thread exceptions as
  errors (S8b's option C); who brings the host's server back for container agents (M2b).
- The GitHub-login takeover of a trial home — LAD-340, merged (PR #391), T19 closed.
- `lado mcp` held by a client that never reads (S11b's F7, M2a); the spec's numbers, the
  hook table's "not checked" rows, G1, G4, `hooks.log` without `LADO_HOME` (M2a).
- A stale comment in `providers/codex.py` (600 s against 60 s).
- One uid or one per agent and the queue under `LADO_HOME` 700 (M3-5); the dev plan's stale
  quote of T3 (M3's design).
- M2a and later stages — the next epics.

## Open checks and where they went

Moved into the release checklist `docs/releases/0.50.0.md` (new: 0.50.0 had none yet),
section `0.50.0rc1`, in this commit:

| Open check | Its item there |
|---|---|
| `lado update` across S5's, S6b's and S7's builds (PyPI only): agents restart with a token, the folder closed, the old argv gone | "`lado update` from 0.49.0 restarts the agents with a token." |
| the way back by `lado update 0.49.0` (S5, S6b's D10, S7) | "`lado update 0.49.0` goes back and the agents work without a token." |
| an install in place under a running session with 0.50.0's schema move (the upgrade above) | "An update in place under a running session is refused loudly." |

## Questions for the human

None.

## Decisions

Recommendations taken, of the table's 13 rows: 10 as recommended ("yes"), 1 not taken (#8901
q4: the human asked for live tests as often as possible and a review of the smoke, instead of
live runs for M1-2 and M1-3 only), 2 not applicable (#8901 q3, settled by #8915 q1; the
human's own rule on manual checks).
Counter lines: every gate of every step approved as recommended, except S5's merge_ok #659
and S12's merge_ok #711, both rejections as recommended (an unreadable key file's refusal;
three cells of the threat model); S5's design_ok #658 and S10's step_ok #694 were approved
with the human's comment (the refusal's way out with a test; create LAD-340); S9's round 2
was not counted on the human's word (#9545); at S12's #9731 the human took the lead's
recommendation for T2/T16 over the analyst's.

The table, whole, as in `decisions.md`:

| Date | Where (step, gate) | Question | Options | Recommended (by whom) | Decided (by whom) | Taken? |
|---|---|---|---|---|---|---|
| 2026-11-28 | intake, #8901 q1 | The epic's key and tracker task | lad-321, LAD-321 is the epic; step tasks created one at a time on the human's "yes, create" | lad-321 (lead) | lad-321 (human) | yes |
| 2026-11-28 | intake, #8901 q2 | Branch strategy | each step into main; an epic branch | into main, every step releasable (lead) | into main (human) | yes |
| 2026-11-28 | intake, #8901 q3 | Steps in parallel | two at once (M1-1 and M1-4), then M1-10; one after another | two at once (lead) | the human asked whether parallel is worth it; settled in round 2, #8915 q1 | n/a |
| 2026-11-28 | intake, #8901 q4 | Live tests with real models | by hand on live.yml before the merge of M1-2 and M1-3 only | M1-2 and M1-3 only (lead) | live tests are a must and as often as possible; the Claude Code subscription may be used; other CLIs or models through OpenRouter, kept cheap; the smoke tests must be reviewed and improved so they really work and help (human) | no |
| 2026-11-28 | intake, #8901 q5 | Where the prototype M1-6 runs (needs Docker; LADO's container has none) | the human's Mac runs the worker's script; CI; Docker in LADO's container | the human's Mac (lead) | a separate Mac of the human; Linux and Windows can be found if needed (human) | yes |
| 2026-11-28 | intake, #8901 q6 | The prototype's draft PR in the public repository | draft PR "prototype, do not merge" on ladohq/lado, closed after its findings are in the spec | as in the plan (lead) | as recommended (human) | yes |
| 2026-11-28 | intake, #8901 (human's own) | Manual checks | — | — | a mandatory manual check as often as possible, done by the human on another machine with another agent; the lead prepares a detailed checklist for it each time one is needed (human) | n/a (the human's own) |
| 2026-11-28 | intake, #8915 q1 | Steps in parallel or one after another | two at once; strictly one after another | one after another: each step merged and checked by hand before the next; M1-1/M1-2/M1-3 share files (lead, revised) | one after another (human) | yes |
| 2026-11-28 | intake, #8915 q2 | The safety net first | two steps before any code change: (a) review and fix the smoke tests, (b) live tests often and cheap (Claude Code on the subscription from LADO's container, the other CLIs on a cheap OpenRouter model, a rule when to run them); order then net → M1-10 → M1-4 → M1-1 → M1-2 → M1-3 → M1-5 → M1-6 → M1-8 → M1-7 → M1-9 | in the epic, first (lead) | as recommended (human) | yes |
| 2026-11-28 | intake, #8915 q3 | OpenRouter spending ceiling | no limit; a ceiling; measure the cost of one run per CLI first | measure first, a ceiling such as $10 for the epic (lead) | $10 for the epic for now, to be raised or lowered when needed; the account holds a small sum (human) | yes |
| 2026-11-28 | intake, #8915 q4 | Live runs on the shared Claude subscription | every review round; once per step before the merge | once per step before the merge (lead) | as recommended (human) | yes |
| 2026-11-28 | intake, #8915 q5 | Manual checks | a checklist for every step that changes code (not M1-5, M1-7, M1-8, M1-9), before the merge, on a build of the PR's branch, written for an agent on the other machine; both native and Docker installs where the step touches them | as listed (lead) | as recommended (human) | yes |
| 2026-11-28 | plan, plan-review visits 1–3 | The critic's findings P1–P17 (S1 built on the smoke's existing scripted turns, S6 split into S6a/S6b, update checks by `uv tool install` and a restart with `lado update` an open check until the RC, budget rule, S9 thresholds) | fix each | fix each (critic) | fixed, approved at plan_ok #642 (human) | yes |

Epic: plan_ok #642 — approved as recommended (open questions 1, 3, 4 and `lado update` checked at the RC, as recommended)
S1: question #8928, gates #643, #644 — approved as recommended
S2: gate #645 (step_ok), question #8958, gates #647, #648 — approved as recommended; question #8969 (token file) — done by the human; live.yml on main after the merge green (run 46255681879)
S3: gate #649 (step_ok), question #8990 (option A: own files 600, no umask change; scale tweak), gates #650 (design_ok), #652 (merge_ok) — approved as recommended; question #9018 dismissed (moot); manual check by the human passed (#9040, native macOS and Docker)
S4: gate #654 (step_ok), questions #9053 (scale tweak, the supervisor the whole repository, a worker its worktree and TMPDIR, the refusal text, the rule after a session restart), #9058 (a skill's or kit's file refused with "copy it to your temporary folder"), gate #655 (design_ok) — approved as recommended; the human: the rule universal, not shaped by this session's kits (#9055); gate #656 (merge_ok) approved after the human's manual check on macOS with Codex (#9084, passed but the optional design-studio item) and the supervisor's own on Linux with Kilo (task/lad-325/linux-check, passed); question #9098 (a ticket for the flaky first-run guide UI test) and #9066 (the flaky GitHub login takeover test): recommended yes; the human: Linux checks from now on by the supervisor on the human's Linux host, access kept, cleaned after each check (#9076)
S5: gate #657 (step_ok) approved as recommended: the two-machine manual check, S5 as briefed, a Backlog task outside the epic for Kilo's and OpenCode's prompt on the agent's temporary folder; question #9106 answered: the full scale, key rotation and migration of old launches out (option B), so a patch with no CHANGELOG line, rotation goes to M2a's protocol (S11); gate #658 (design_ok) approved with the human's comment: the refusal for a key gone under running agents names the way out (restart the session) and gets a test of its own (D14); gate #659 (merge_ok) rejected as recommended: an unreadable key file gives the same refusal with the way out, not a traceback, with a test; F1–F3, E2, E3 stay; question #9124 (the review's external rounds used up) answered as recommended: fix X1 (a key file that is not UTF-8) and X2 (an empty key file) too, a delta pass with no external round; manual check passed on both machines (macOS by the human with Claude Code, #9159; Linux by the supervisor with Kilo, task/lad-327/linux-check), with the observation that a refused token makes the queue redeliver a message up to 4 times while the agent answers each, shown only in hooks.log (to Later); gate #660 (merge_ok) approved as recommended; the first-run guide's flaky phone test created as LAD-329 at S5's review (the yes of #9098, its integrator had ended)
S6a: gate #663 (design_ok) approved as recommended (after the human's question whether users see anything: no); question #9222 (reviewer F1: the prompt-submit event is "needs an answer", since a read-only agent's turn-start snapshot waits for it) answered option 1 as recommended; gate #668 (merge_ok) approved as recommended, after the human's question whether a manual check is needed (no: nothing calls the new code); E1–E3 declined, carried to S8
S6b: question #9260 (analyst: full scale; way back only through `lado stop`; new hook arguments only for a read-only agent; the baseline file stays on the server; `busy` after the snapshot) answered "all as recommended"; gate #671 (design_ok) approved as recommended, my two notes sent to the developer (a one-role read-only kit in the checklist; `hooks.main` in `hooks.py` named as a leftover); manual check passed on both machines (macOS by the human with Claude Code on 686cc8b0, the read-only agent's change seen on both argv shapes; Linux by the supervisor with Kilo, task/lad-331/linux-check; the checklist's session needed `--kit default --kit quiet`, fixed mid-check); gate #674 (merge_ok) approved as recommended
S7: gate #676 (step_ok) approved as recommended: S7 as briefed, with the checklist's full cleanup and the one-role read-only kit (S6b's review); task LAD-332; #9359 (compatibility with the previous `lado mcp`) answered as recommended: an integration test on the previous release's config (with a token, without one, with a wrong one) and the real old process in the manual check's first part, no test that installs a release from PyPI; gate #678 (design_ok) approved as recommended; gate #680 (merge_ok) approved after both manual checks (macOS by the human, Linux by the supervisor), merged in PR #381; S7 review: plan unchanged, S8 next without a gate (continue)
S8: started after S7's review with `continue` (the plan as approved at plan_ok); task LAD-334; #9426 answered as recommended: a unit test checks the table against the code; facts neither code nor docs hold are checked by a smoke run, the rest marked "not checked" with the reason, no live run; gate #682 (design_ok) approved as recommended; gate #683 (merge_ok) approved, no manual check (nothing reads the class; the human asked, as at S6a); S8 review: S8b proposed (a held test thread of the MCP front's tests fails another test, seen in S8's review run); gate #685 (step_ok) approved as recommended: S8b before S9, task LAD-335
S8b: gate #687 (design_ok) approved as recommended; the leak's source is a test of LAD-294 (older than the epic), S7 repeated its pattern; gate #690 (merge_ok) approved, no manual check (tests only); S8b review: option C to Later; S9 waits at step_ok with the question how its run ends without a merge
S9: gate #691 (step_ok) approved as recommended, option A: a developer worker builds the prototype outside the flow `task` (no design, review or integrator; a draft pull request never merged); the supervisor reviews it and leads up to three runs on the human's Mac; the tracker task closes with the findings, the draft PR closes in S11
S9: task LAD-339, a developer worker outside the flow `task` (#691), draft PR #388; round 1 on the human's Mac (#9524): TCP passed, the socket refused the agent's uid, the trial server took the human's GitHub login (the folder removed with it); round 2 failed on `docker commit -q` before any check: the human, #9542 (#9545): "no checks happened in fact — fix and repeat", the round not counted, and talk by messages instead of cards for the runs; round 2 repeated passed (three runs exit 0); round 3 unused; LAD-339 Done with the findings attached; S9 review: S9's findings carried into S10, S11, S12; the GitHub-login takeover of a temporary `LADO_HOME` a question for the human (a task outside the epic); S10 waits at step_ok
S10: gate #694 (step_ok) approved with the comment "задачу на GitHub — заводи": the GitHub-login takeover task created outside the epic as LAD-340 (relates to LAD-339); the prototype's worker ended with discard (its branch and draft PR #388 stay on GitHub); task LAD-341
S10 (continued): question #9558 (analyst: tweak; agents keep LADO's tools across a server restart, the mechanism in the protocol spec; `lado loop` removed with the old path) answered "all as recommended"; gate #695 (design_ok) approved as recommended (my note on row 10's wording sent to the developer); gate #696 (merge_ok) approved as recommended: the socket's parent folder left open to M2a (review F2), E1/E3/E4/E5/E8 declined; merged in PR #389 (0470eb52); S10 review: leftovers into S11 (row 6's mechanism, row 11's deadlines, row 3's socket entry), E5 to Later (M2b); S11 waits at step_ok
S11: gate #697 (step_ok) approved as recommended: S11 as briefed, with S10's leftovers (row 6's mechanism, row 11's deadlines, row 3's socket entry, a client without `LADO_HOME` starts no server, E1) and the size threshold (~25 requirements, else the human decides on two pull requests); task LAD-342
S11 (continued): question #9581 (analyst: full scale; one pull request, 23 requirements; the transport HTTP and JSON on the socket confirmed; while the server is down one feed note per agent, a tool call retried up to 10 s then a clear error; a message to an agent with refused hooks is not typed again, one feed note per launch) answered "all as recommended"; gate #698 (design_ok) approved as recommended; for S12: a forged token of the current launch can fail its message delivery (D9)
LAD-338 (a `lado mcp` process left after a Kilo smoke test on macOS, born in LAD-337): the human said yes (2026-12-01) to link it to the epic and settle it before the M1 gate by a task of one PR after S11, not in parallel with S11; linked relates to LAD-321
S11 (continued): gate #701 (merge_ok) approved as recommended (no manual check: documents only); review G1 (a notification on a 5xx other than 503) and G4 (a hook event's effects and its id committed together) declined as wording, carried to M2a's build
S11: done, PR #390 merged (3ef0399a); S11 review: S11b added for LAD-338 (the human's yes of 2026-12-01: before the M1 gate, after S11), before S12, since S7 is in the unreleased 0.49.1; S12 gains the spec's D9 and review E4, E5; G1, G4, the numbers and the "not checked" rows to Later (M2a); S11b waits at step_ok
S11b: gate #702 (step_ok) approved as recommended: S11b as briefed (LAD-338, the existing task), before S12
S11b (continued): question #9660 (analyst: the cause in LADO's code, the front waits after its input ends; hotfix; option A, the front ends at once and a call in progress is cut; the macOS probe now) answered as recommended; the human ran the probe on macOS through an agent (lad-338-mac-probe-prompt; report-401b39c0.md: macOS 27.0, Kilo 7.8.3, 3 of 3 runs EOF within 66–189 ms and no signal, so the cause confirmed); gate #707 (design_ok) approved as recommended (my notes for the build sent to the developer: the live run by `make test-live-local`, the second thread's order, exit under locks, no held test threads)
S11b (continued): manual checks passed on both machines: macOS by the human through an agent (lad-338-mac-check-prompt v1, report-4ba457cc.md: branch 54575e07, Kilo 7.8.3, 3 of 3 no `lado mcp` left, gone 0.04–0.18 s; main for comparison also clean, the flake not reproduced), Linux by the supervisor (task/lad-338/linux-check: Kilo 7.8.8, 3 of 3, 0.05–0.06 s; main up to 0.68 s); the live run by the developer (Claude Code 6 passed, Kilo 5 passed, ≈ $0.042); observations for the review: main's trial home got `errors.jsonl`, the branch's none; the branch's trial home got `git-servers` with an empty `GH_CONFIG_DIR` (to LAD-340)
S11b (continued): gate #708 (merge_ok) approved as recommended (the reviewer named AC-6 not done; both manual checks were done, the Linux one on 57f49cd2 before a tests-and-docs-only commit); review F7 (a timeout for a client that does not read) declined, F8 declined; question #9717 (developer: a task for the flaky `test_a_home_deleted_under_a_running_loop_is_not_made_again`, `lado.db-shm`) recommended yes, outside the epic
S11b: done, PR #393 merged (69cfe725); S11b review: main's next version is 0.50.0 since LAD-340 (PR #391), the plan's "in 0.49.1" renamed; S12's item "a temporary LADO_HOME takes the GitHub login" closed by LAD-340, recorded as a closed threat; LAD-344 and review F7 to Later; the integrator's comment in LAD-338 (no manual check) corrected by my comment; S12 waits at step_ok
S12: gate #709 (step_ok) approved as recommended: S12 as briefed, the GitHub-login item recorded as a threat closed by LAD-340; task LAD-345
S12: question #9731 (analyst: tweak scale; one 17×9 table, not split; residual risks T13 versions without a token over TCP and T12 the setuid helper accepted as "never" with reasons; T16/T2 an agent with a neighbour's token inside a session; one uid or different and the queue under `LADO_HOME` 700 left to M3-5) answered: all as recommended but 3c, T16/T2 inside a session "closed if M3-5 gives agents different uids, otherwise never" (my recommendation, disagreeing with the analyst's "never"); the queue item to Later for M3
S12: gate #710 (design_ok) approved as recommended (draft of section 4: T12–T17 each with a closing stage or "never", T18–T19 closed on the way, #9731's answer in T2 and T16; no contradiction with the spec: the queue under the agent's state folder)
S12: gate #711 (merge_ok) rejected as recommended (disagreeing with the reviewer): T16 Today "—" (no refused mark in 0.50.0), note 4 in the future tense (the queue comes with M2a), T10 M4 "Docker Desktop: open"; L2 (a stale quote in the dev plan) to Later
S12: gate #712 (merge_ok) approved as recommended (the fix b9ecb907: exactly the three cells; the human's approval of the threat model); L2 already in Later
S12: done, PR #394 merged (56641ed2); S12 review: no release since the last review, no plan change but the State (readiness next); `finish` → readiness
