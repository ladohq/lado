# Report: Session isolation, M2a — the Agent API in `lado server` (LAD-349)

**Verdict: ready (second visit).** The one gap of the first visit is resolved: S19
(LAD-405, PR #457) split `server` mode's integration tests into six jobs per Python, and the
longest integration job on main's run after the merge is 470 s, within Q-3's bar of about
700 s and far from the job's 15 minutes. Every step of the plan is merged and was checked by
hand on both machines where it changed product code; the local checks on what will be
released are green; the native update from 0.51.0 with running sessions, and its way back,
work as designed. Open until the release, in `docs/releases/0.52.0.md`: the Docker update
from the published 0.51.0 image with sessions running (needs Docker and the human's agent
login; it could not run here), the release itself, and the native update on the RC on macOS.

## Gaps of the previous report

1. **The CI budget (Q-3): RESOLVED.** First visit at 14a0f11e: the longest `server` shard
   860–916 s, `integration (3.10, server, 3)` cut at its 15-minute limit. Now, main's CI run
   50649675673 on 6abb57bc (`gh run view 50649675673 --attempt N --json jobs`): every
   integration job 344–470 s, the longest `integration (3.10, server, 1)` 470 s; attempt 1 red
   on one flake (below), attempt 2 green, `ci-ok` success. PR #457's runs: 511, 467 and 491 s
   (plan S19).

## What changed since the last report

The last report checked origin/main at 14a0f11e. Since then on main (`git log --oneline
14a0f11e..origin/main`): only PR #457 (S19, merge 6abb57bc): `.github/workflows/ci.yml`,
`tests/test_ci_workflow.py`, `docs/testing.md`, `openspec/specs/continuous-integration/spec.md`
and its archived change and review report. No product code, no migration, update, install or
user file: the upgrade and the way back keep their results at 14a0f11e (below). The run's
branch: acff29bb (origin/main merged in), plus `docs/epics/lad-349/` and this report.

Checked: origin/main at 6abb57bc (the branch is the base, no epic branch); the upgrade at
14a0f11e; the run's branch at acff29bb. Date 2026-12-20.

## Results of all steps

| Step | Task | Pull request (merge) | Check | Evidence |
|---|---|---|---|---|
| S1 — the CLIs' hook facts | LAD-350 | #408 (17a99f07) | each "not checked" row of the hook table filled per CLI, Linux and macOS | plan S1 status; live run of the four CLIs ($0.117); no product code, no manual check |
| S2 — the Agent API entry | LAD-351 | #409 (263aa25a) | socket 600/700, 401/404/409/413/400, a foreign `lado-<uid>` refused | manual check passed on macOS and Linux |
| S3 — client transport, light entry | LAD-353 | #411 (c5055ae4) | old hook argv works; baselines | manual check macOS (Claude Code) and `lado-check` (Kilo, OpenCode) both modes; live green; hook 120/108/61 ms Mac |
| S4 — hook events through the server | LAD-356 | #412 (9076617e) | once-only events; schema 46; isolation test starts | manual check Mac and `lado-check`, both modes |
| S5 — integration suite in both modes | LAD-357 | #414 (414b5f4d) | the suite with a server per test; Q-3 measured +2 % | CI; no product code, no manual check |
| S5b — launch's facts, not the server's env | LAD-370 | #416 (c8bf0e12) | schema 47, `sessions.environment` | manual check Mac and `lado-check`, both modes; live green |
| S6 — on-disk queue, receipt apart from answer | LAD-371 | #417 (71937c77) | the queue; crash mid-turn test | manual check both machines, `main` red in `server` mode; live green |
| S7 — no retyping; refused agents | LAD-372 | #418 (db3addc9) | `hooks_refused`, `### Fixed` | manual check both machines, `main` red; live green |
| S8 — automatic start, `lado doctor` | LAD-374, LAD-373 | #419 (28004326) | start on demand; doctor line | manual check both machines (Mac login window not run, Docker skipped); live green |
| S8b — refusals said, not a 500 | LAD-366 | #422 (601605b6) | one rule of refusals | manual check both machines, two `merge_ok` rejections before; live green |
| S9 — passes in the server | LAD-378 | #423 (0f8611e1) | a thread per session | manual check both machines, `main` red; live green |
| S10 — `lado mcp` answers MCP itself | LAD-379 | #424 (5615e11d) | first `tools/list` 41 vs 379 ms (Claude Code, 2026-07-28) | manual check both machines, `main` red; live green |
| S11 — simple tools on the server | LAD-380 | #425 (b82d5d65) | ten tools, one request per call | manual check macOS and `lado-check` on the final head; live twice |
| S12 — `list_models`, recorded environment | LAD-383 | #434 (dc058f35) | the session's record | `lado-check` then Mac (gate #818); one rejection #816 for a checklist |
| S13 — `finish_worker` | LAD-387 | #437 (4676ffff) | on the server | `lado-check` then Mac (gate #831) |
| S14a — long operations | LAD-388 | #438 (f5d954cc) | 120 s deadline | `lado-check` then Mac (gate #834) |
| S14a2 — `spawn_worker` | LAD-389 | #439 (62de0f6e) | on the server | `lado-check` then Mac (gate #841); login window not checked (human's choice) |
| S14b — `flow_start`, `flow_cancel` | LAD-390 | #441 (f392666e) | on the server | `lado-check` 16/16 then Mac 8/8 (gate #854) |
| S15 — `start_session` | LAD-395 | #445 (3cd015df) | on the server; +30 % accepted by the human | `lado-check` and Mac; live 3 of 3 (Claude Code skipped: live token without login) |
| S16 — key rotation | — | — | — | moved to M2b (the human, #867); not a step of this epic |
| S17 — the spec's numbers measured | LAD-397 | #446 (5f641766) | figures in `docs/design/agent-api.md` | `lado-check` 0/40 and Mac 0/23 false notices (gate #869); no live run |
| S18a — server outlives its starter | LAD-403 | #447 (f937ad81) | parent 1, kill and restart 9/9 | `lado-check` and Mac; live green |
| S18a2 — stop, update, uninstall around sessions | LAD-406 | #449 (a0f62aee) | `lado server stop` refuses; `--force` | `lado-check` and Mac; live green |
| S18a3 — recorded tmux socket | LAD-408 | #452 (d5d14f62) | commands follow the socket | `lado-check` and Mac; live green |
| S17b — unreachable vs answered late | LAD-398 | #453 (0892663e) | queue entry `cause` | `lado-check` and Mac; live green |
| S17c — server CPU at rest | LAD-400 | #454 (1706165d) | ≤ 3.05 s/min at 5 sessions, ≤ half of main | `lado-check` and Mac twice; 4–5× less CPU |
| S18a4 — what every user meets after the flip | LAD-411 | #455 (44f868dd) | resume in recorded mode; hints | `lado-check` and Mac |
| S18b — the flip | LAD-412 | #456 (14a0f11e) | default `server`; ways back | `lado-check` twice (defect found, fixed in 8c374d0e), Mac steps 2–6; Docker image and `make test-container` 67 passed on the Mac; Docker update with sessions not run; live green; status "done, checks open until release 0.52.0" |
| S19 — the CI budget of `server` mode | LAD-405 | #457 (6abb57bc) | every integration shard within ≈ 700 s on two PR runs and main's next run, `ci-ok` green | PR runs 511/467/491 s; main 50649675673 longest 470 s, attempt 2 green; CI only, the human waived the live run and manual checks (gate #941) |

Source of each row: the step's Status in `plan.md` and its counter lines in `decisions.md`;
the pull requests' merge commits by `gh pr view <n> --json mergeCommit` (all 28 MERGED).

### The product's checks on what will be released (origin/main, 6abb57bc)

| Check | Result |
|---|---|
| `make lint` | exit 0 |
| `make test` | `7491 passed, 14 skipped, 1 warning in 112.60s`, exit 0 |
| `openspec validate --specs --strict` | `Totals: 100 passed, 0 failed (100 items)` |
| `uv run pytest -n0 tests/test_release_check.py tests/test_rc_check.py` | `101 passed` (first visit, with `docs/releases/0.52.0.md`; unchanged since) |
| Integration, UI, plugin, container, smoke | CI run 50649675673 on 6abb57bc: attempt 1 `integration (3.10, server, 5)` failure, `ci-ok` failure; attempt 2 all green, `ci-ok` success. Longest integration job 470 s |
| `uv run pytest -m ui`, `make test-js`, `make web` | not run locally: no change to `web/`, `tests/ui/` or the plugin; CI's jobs green |

**The flake of attempt 1** (not the work's red check: green on the rerun, a timing failure):
`ERROR at teardown of test_update_to_an_older_schema_restores_the_migrations_copy_and_the_old_lado_sees_its_session`,
`lado.runtime.LadoError: the LADO server (pid 8224) did not end in 10s` (`src/lado/server/run.py:939`).
The server's stop is the epic's code (S18a2), so the lead's question #13349 (a task, linked to
LAD-412) waits for the human.

**First visit, kept for the record:** at 14a0f11e the longest `server` shard took 860–916 s
against 463–467 s for `inprocess` (runs 50609300157 and 50613904695), past Q-3's +50 %; S19
fixed it.

**A finding for `.lado/sdlc.md`** (the human's file): **Checks** says CI runs the integration
tests in "three shards per Python"; since PR #457 `server` mode runs in six.

### The epic's numbering

`git diff <merge>^1 <merge> -- . ':(exclude)docs/epics/'` of each of the 28 merges (6abb57bc: no hit), searched
for `S1`…`S18` (with `a`–`c` and a digit) and `docs/epics/`: none in code, the living docs,
the living specs (`openspec/specs/`), the UI or CHANGELOG. Hits only in the steps' working
records: each step's plan file repeats the rule itself ("No epic numbering, step names or
`docs/epics/` links in code, docs, specs or the UI"); PR #416 (S5b) names S6, S8, S9, S11,
S12 in its archived change (`openspec/changes/archive/2026-12-04-server-half-launch-data/`
`design.md`, `proposal.md`) and its design note
(`docs/superpowers/specs/2026-12-04-server-half-launch-data-design.md`); PR #445's review
report names a finding "S1" (not a step). `git grep` of origin/main over `src`, `web/src`,
`openspec/specs`, `docs` (but `epics`, `superpowers`, `research`, `releases`), README,
CHANGELOG, AGENTS, ROADMAP: only `docs/design/projects.md` links `docs/epics/lad-116/` (another
epic, older). Not a gap: these records are not shipped (the wheel holds `src/lado` only) and
describe history; the human may still want PR #416's archive reworded.

## Checked by hand

Every step with product code was checked by hand on two machines before its merge: the
human's macOS with Claude Code, and the lead's run of the same checklist on `lado-check`
(Linux, Kilo and OpenCode on OpenRouter), the Linux run first from S12 on; both modes where
the step built `server` mode; `main` seen red where the checklist could show it. Sources: the
steps' Status lines in `plan.md`, the gates' counter lines in `decisions.md`.

Never checked by hand:
- S1 and S5: no product code (facts by live and smoke runs; the CI fixture).
- **The Docker update from the published 0.51.0 image to the new image with sessions
  running** (S18b): the image and `make test-container` (67 passed) and the image switch ran
  on the human's Mac, the update with sessions did not (the block lacked a git author,
  `--provider` and the agent's login; fixed in PR #456's body). In the release checklist.
- The macOS login window of an agent started by the server (S8, S14a2, S15: the human's
  choice each time; S18a checked the keychain login of a session the detached server starts).
- WSL2: no machine (open question 4 of the plan).
- The upgrade on macOS at the final code: the human's Mac ran S18b's update from 0.51.0 at
  8c374d0e, which is 14a0f11e's code (14a0f11e adds only the archive commit 8595b230); the RC
  repeats it (release checklist).

## Upgrade from the previous version

Previous release 0.51.0 (PyPI, 2026-12-10). Run in LADO's container (Linux aarch64, Kilo
7.8.40 on OpenRouter, Claude Haiku 5.5) in a folder made for it under `$TMPDIR` (removed
after, by name), by PR #456's checklist steps 4 and 5 (the docs' native install is
`uv tool install lado`; here into its own `UV_TOOL_DIR`/`UV_TOOL_BIN_DIR`, its own
`LADO_HOME` and tmux socket `dlv-u`, `LADO_CONTAINER=` unset so it acts as a native install).
The new version: origin/main at 14a0f11e from `git archive`, web UI built, `uv version
--frozen 0.52.0rc1`, `uv build --wheel`, installed by `lado update` through a local index and
installer script (`LADO_UPDATE_INDEX`, `LADO_UPDATE_INSTALLER`), as an RC from PyPI would be.

1. `uv tool install lado==0.51.0` → `lado 0.51.0`; `lado ui --no-open --port 8693`; two
   sessions `dlu1`, `dlu2` (Kilo), a typed turn: `supervisor → human [delivered] … ok`.
   Before: `dlu1 inprocess, dlu2 inprocess`, a `lado loop` each; lado.db schema 47, sessions
   2, agents 2, messages 5, events 14.
2. `lado update 0.52.0rc1 --yes` from a shell without `LADO_AGENT_API` (`env | grep -c
   '^LADO_AGENT_API='` → 0): exit 0, `lado 0.52.0rc1`. `update.log`: `Resuming on LADO
   0.52.0rc1:`, `lado: started the LADO server for the agents: http://127.0.0.1:8000 (pid
   3455292)`, `Resumed session "dlu1" … 0 open runs, the supervisor is told.`, the same for
   `dlu2`, `lado: restarted the LADO server on 127.0.0.1:8693 (it ran on 127.0.0.1:8000)`,
   `LADO 0.52.0rc1 is ready. Reload open UI tabs.` After: `dlu1 server, dlu2 server`,
   `server.json` `http://127.0.0.1:8693 0.52.0rc1`; both supervisors idle; `server_unreachable
   0, mcp_ready 1` for each after its resume; no `hooks.log`; a typed turn busy → idle; no
   `lado loop`; `lado ls` both running. lado.db: schema 47, sessions 2, agents 2, messages 7,
   events 32 (nothing lost, the new turns added); the session's secret file kept.
3. Way back: `lado update 0.51.0` without `--yes` → exit 1 with the plan `LADO 0.52.0rc1 ->
   0.51.0 (PyPI, released 2026-12-10)` and `The sessions resume in inprocess mode: LADO 0.51.0
   runs its agents so unless LADO_AGENT_API says otherwise.`; with `--yes` exit 0, `lado
   0.51.0`, `Resuming on LADO 0.51.0:`, both `Resumed session` lines, `LADO 0.51.0 is ready.`;
   after: `dlu1 inprocess, dlu2 inprocess`, `server_unreachable 0, mcp_ready 1` each, a `lado
   loop` each, a typed turn busy → idle.
4. `lado stop --all`, `lado server stop`: `Stopped the LADO server at http://127.0.0.1:8693.`;
   no `errors.jsonl`, no `hooks.log`; `server.log` only the four servers' starts and stops.

Works: the update migrates nothing (schema 47 in both), resumes every session, moves them to
`server` mode as the human chose at S18b's design, and keeps the history; the way back
resumes them in `inprocess`. Nothing silently changed or disappeared. Cost ≈ $0.017 (the
OpenRouter account 15.0625 → 15.0790 used; others' use may be in it); the epic ≈ $6.33 of $10 (S19 spent nothing).

**Docker: not run here.** This container has no Docker (`which docker` finds none), and the
block needs an agent's login (0.51.0 makes no session without one). What the human must run:
the item "Your Docker LADO: the image's update from 0.51.0 with sessions running" of
`docs/releases/0.52.0.md` (PR #456's block "Optional: the Docker image" with the RC's tag).
`docker/` is unchanged since v0.51.0 (`git diff v0.51.0 origin/main --stat -- docker/` empty).

## Missing

Against the brief's "done":
- the integration suite green through the server — met (CI's `server` dimension green but the
  cut shard, which failed on time, not a test);
- a server failure mid-turn checked by a test — S6;
- the CI budget kept (Q-3) — S19 (longest job 470 s against ≈ 700 s);
- M2a-11b done — S17 (and S1 for the facts);
- the test that a hung session does not slow another — from S4, grown in S9–S15, in CI;
- the flip released — open until the release 0.52.0 (an event; in the release checklist).

The readiness checklist (`brief.md`), each topic:

| Topic | Covered by |
|---|---|
| Goal and "done" | S1–S19 |
| Users and how they use it | S2, S6, S7, S8, S18a–S18b; docs/install.md, docs/cli.md |
| Scope and what is out | the plan's steps; M2a-13 and S16 to M2b ("Later") |
| Data and migrations | S4 (45 → 46), S5b (46 → 47), no bump after; the way back by `lado update 0.51.0` checked above |
| Secrets and credentials | S2 (token first, 600/700), S5b (launch headers), S12/S14a (recorded environment); key rotation moved to M2b |
| Update and rollback | S3, S12, S18a2, S18a4, S18b; upgrade above; Docker update open (release checklist) |
| Removal | S18a2 (`lado uninstall` stops the server, leaves no socket) |
| Platforms | macOS and Linux every step; Docker image S8, S18a, S18b; WSL2 no machine |
| Observability | S3 (journal), S6/S7/S17b (notices), S8 (`lado doctor`), S18a4 (`server.log` labels) |
| Tests and what only a human can check | S5 and S19 (both modes in CI within the budget), the isolation test, S17 (numbers), the manual checks |
| Documentation | each step's pull request; S18b: docs/install.md, docs/cli.md, design docs, CHANGELOG 0.52.0 |

### Later (moved by the human or the plan, not missing)

From `plan.md` "Later": M2a-13 (removing the in-process path, M2b's first step, Q-1); S16 key
rotation (M2b, after M2b-8); LAD-354; agents' errors in the statistics; message typed into a
starting CLI; two Claude Code sessions started back to back; the "undelivered" wording after a
402; a second journal line of a refused launch; declined findings of S7, S8, S9, S14a, S14b,
S15, S17, S17b, S17c, S18a, S18a2, S18a4, S18b (F5, E2, F6, R1); the UI feed without tmux;
leftovers of S8b; manual checklists on macOS; tool timeouts of the default mode (ended by the
flip); times in two zones; CLI versions on `lado-check` ahead of CI's pins; CI flakes and their
tasks LAD-381, LAD-382, LAD-384, LAD-393, LAD-394, LAD-396, LAD-401, LAD-402, LAD-405,
LAD-407, LAD-409, LAD-410, LAD-413, LAD-414, LAD-415; LAD-399 (`list_models` cache); LAD-404's
fastq exclusion to remove.

## Open checks and where they went

Moved into `docs/releases/0.52.0.md` (new; section `## 0.52.0rc1`), with what to run and what
to expect, in this commit:
1. A native update from 0.51.0 resumes running sessions through the server (on the RC, macOS
   and Linux; seen here at 14a0f11e).
2. The way back by `lado update 0.51.0` resumes `inprocess`.
3. The way back by the variable `LADO_AGENT_API=inprocess`.
4. The Docker update from the published 0.51.0 image with sessions running (never run).
5. The human's own Docker LADO on the RC without the `compose.override.yaml` of 0.51.0's
   checklist.
6. What going back to 0.51.0 loses (the mode only).

The release task completes the RC's section with the other CHANGELOG items (docs/release.md
4.7). Not a checklist item, for the human: the release 0.52.0 itself, an RC first (#13183: one
release with the flip); **LAD-318** still Backlog in the tracker though S18b closed its cause
(`lado mcp` answers in 41 ms on MCP 2026-07-28, S10): closing it is a tracker write on the
human's yes; LAD-405 is done (S19).

## Questions for the human

1. Close LAD-318 in the tracker now (recommended: yes).
2. The lead's open questions: #13301 (a comment in LAD-405 instead of a new task) and #13349
   (a task for the flaky server stop in the teardown above, linked to LAD-412).
3. Fix `.lado/sdlc.md`'s "three shards per Python" (yours to edit).

## Decisions

Recommendations taken: of 14 rows, 10 taken, 2 not taken (Q-12: always `/tmp` against the
recommended `LADO_HOME`; the working rules: as LAD-321 without simplification against
"lighter"), 2 without a recommendation (the goals; the plan critic's findings fixed by the
supervisor). Of the 134 counter lines (with the two of LAD-377 and one note), all approvals as recommended but: the patch release
0.50.1 declined (wait for 0.51.0, LAD-377), the release of 0.52.0 before the flip declined
(#13183: everything with the flip); gate rejections #761, #764, #816, #828 (on the lead's or
the reviewer's recommendation) and #936 (a defect found on `lado-check`, the lead's reason);
the human accepted thresholds past the brief (S10 +4 ms, S11 7 ms, S14a2 +35 ms, S14b +24 %,
S15 +30 %) and set their own bar once (S17c #13055).

| Date | Where (step, gate) | Question | Options | Recommended (by whom) | Decided (by whom) | Taken? |
|---|---|---|---|---|---|---|
| 2026-12-02 | before intake (#9957, #9959) | What is the track's goal after M1? | (a) the cloud first; (b) access to one session first, the cloud far | — | Near goal: a person gets access to ONE session without the rest of LADO; far goal: the panel apart from agent clusters, one panel driving several; the plan was cleaned up around these two goals (PR #406) (human) | — |
| 2026-12-02 | before intake (#9944 brief) | Q-12: the Agent API socket's parent folder | (a) a parent written at the first start into `LADO_HOME`; (b) always `/tmp` | (a) (supervisor, m2-review) | (b): always `/tmp/lado-<uid>/api-<h>.sock`; a `lado-<uid>` made by another user stops the server loudly (human; PR #405) | no |
| 2026-12-02 | before intake (#9952) | Add to M2a: one session never slows or blocks another through the server | add as a requirement and a gate test / leave | add (supervisor) | added to the plan's M2a and its gate (human, PR #406) | yes |
| 2026-12-02 | before intake (answer to question 1) | LAD-318 (`lado mcp` fast start with MCP protocol 2026-07-28): when | (a) inside M2a-7a; (b) a small step first | (a) (supervisor) | (a): it does not bother the human (human) | yes |
| 2026-12-02 | before intake (answer to question 2) | Heavy tools M2a-8…11: one release per tool or one PR per tool | (a) one PR per tool, the human's LADO on `LADO_AGENT_API=server` from M2a-7b; (b) one release per tool; (c) as (a) without dogfooding | (a) (supervisor) | (a) (human) | yes |
| 2026-12-02 | before intake (answer to question 3) | Working rules: as LAD-321 or lighter (macOS check only for default-path and macOS-specific steps; independent steps in parallel) | as LAD-321 / lighter | lighter (supervisor) | as LAD-321, no simplification: one step at a time, a full manual check on macOS and Linux for every product-code step; WSL2 as a third platform if a machine appears (human) | no |
| 2026-12-02 | before intake (answer to question 4) | OpenRouter budget for the epic | $10 as M1 | $10, warn at half (supervisor) | $10, not a hard limit, can be topped up (human) | yes |
| 2026-12-02 | intake, round 1 (all as recommended) | The key and the relation to M1 | a new epic / continue LAD-321 | a new epic, folder `docs/epics/lad-349/` (supervisor) | as recommended (human) | yes |
| 2026-12-02 | intake, round 1 | Branch strategy | every step into `main`, the new path behind `LADO_AGENT_API` / an epic branch | every step into `main` (supervisor) | as recommended (human) | yes |
| 2026-12-02 | intake, round 1 | M2a-13 (removing the in-process path, a minor release after the flip): in this epic or not | in M2a (the epic waits for a release) / first step of M2b | first step of M2b; M2a closes after the flip and its release (supervisor) | as recommended (human) | yes |
| 2026-12-02 | intake, round 1 | How the human's LADO gets `server` mode from M2a-7b | (a) a release (RC) right after M2a-7b; (b) a wheel from `main` on the human's Mac | (a) (supervisor) | as recommended (human) | yes |
| 2026-12-02 | plan | Do the CLIs' unchecked hook facts (M2a-11b's "not checked" rows) first, as an experiment step, rather than at the end | first (S1) / at M2a-11b | first (supervisor) | first; any run the human must make gets a clear checklist; what can run on Linux the supervisor runs itself (human) | yes |
| 2026-12-02 | plan_review 1 | The critic's findings P1-P13 | fix / answer | fix all (supervisor) | fixed in the plan without the human's answer, each within decisions already taken: S1 covers every Claude Code and Codex row but `Stop`, per platform (the spec's own requirement); the fixture moved after S4 (renumbered S5-S8); S14 and S18 split; the session's recorded environment built in S12; LAD-318 stays unfixed in the default mode and closes at the flip, as the human's "it does not bother me" implies (supervisor) | — |

Epic: gate #718 (plan_ok) — approved as recommended, LAD-318 included (the default mode keeps the slow start until the flip, closed at S18b)
S1: gates #719, #720 — approved as recommended
S2: gates #721 (step_ok, with S1's finding 2 fixed in S4 for both modes), #722, #723; questions #10055, #10085 (LAD-352: a task and its own pull request at once) — approved as recommended
S3: gates #725 (step_ok, with LAD-354 created outside the epic), #726 (design_ok), #728 (merge_ok); questions #10118 (SessionEnd timeout 4 s), #10160 (LAD-355 created outside the epic) — approved as recommended
S5: gates #732 (design_ok), #735 (merge_ok); questions #10307 (Q-3: up to +50 % on the longest integration shard while both modes exist, measured +2 %), #10241 (the CI growth judged by the longest shard, both modes on both Pythons, the sum recorded for information) — approved as recommended
S4: gates #730 (design_ok), #731 (merge_ok); question #10201 (full scale, a late turn end ignored in both modes, the CHANGELOG line, no new UI) — approved as recommended
S5b: gates #736 (step_ok, the new step S5b before S6), #737 (design_ok; the hook checks its token too, telemetry by the server's choice, schema 47, no CHANGELOG line), #738 (merge_ok, after the manual checks on macOS and `lado-check`) — approved as recommended
S6: question #10381 (the server outage notice only as an event in `lado log`, no chat line, no message to the lead); gates #740 (design_ok), #741 (merge_ok, after the manual checks on macOS and `lado-check`; F3 accepted as a residual risk for S7; the notice text changed to say what it measures, the lead's call) — approved as recommended
S7: gate #743 (step_ok; S6's F3 and `/errors` carried into S7, new checklist rules) — approved as recommended
S7: question #10436 (all as recommended: the refused agent shown `waiting` with the reason, the notice and the CHANGELOG `### Fixed` wording as the analyst proposed, F3 option (a): not closed, a boundary test, `/errors` to the journal only); gates #744 (design_ok), #746 (merge_ok, after the manual checks on macOS and `lado-check`); question #10458 (yes: the flaky test of S6 as task LAD-373) — approved as recommended
S8: gate #747 (step_ok; LAD-373 and S7's leftover carried into S8) — approved as recommended
| 2026-12-04 | during S8 (the human's message) | LAD-366 (500 instead of the reason) in the epic | a step before S9 / inside S11 / outside the epic | a small step S8b after S8, before S9; S11's check gains the agent's side (supervisor) | as recommended (human) | yes |
S8: question #10554 (the flaky stop: run it under load on main and the PR first; the PR's, fixed in it), the lead's question in chat (H2, 2026-12-07: option A, an agent's stop hook never starts the server, its event waits in the queue) — approved as recommended
LAD-377 (outside the epic, the human's yes 2026-12-04): question #10544 (bound opentelemetry-api, not FastAPI; fix the tracker task), gate #753 (design_ok) — approved as recommended
LAD-377: gate #754 (merge_ok, after the manual checks on macOS and lado-check) — approved as recommended; the patch release 0.50.1 (recommended by the supervisor) — declined: wait for 0.51.0 (human, 2026-12-07)
S8: question #10471 (the analyst's 6 decisions, all as recommended); gates #748 (design_ok), #756 (merge_ok, after the manual checks on macOS and `lado-check` and a second live run; the Mac's login window and Docker accepted as not checked) — approved as recommended
S8 review: LAD-366 written in as step S8b before S9, with S11's check of a core refusal reaching the agent (the human's yes of 2026-12-04); S8's leftovers carried into S12, S14a, S18a and Later — waits at step_ok
S8b: gate #759 (step_ok; LAD-366 as step S8b before S9) — approved as recommended
S8b: questions #10664 (the closed window's reason for everyone: UI and agents' send_message), #10666 (the longer text); gate #760 (design_ok, with the lead's two comments: a live run after all, the refusal's text without "LADO's window check") — approved as recommended
S8b: gate #761 (merge_ok) — rejected on the lead's recommendation after the human's Mac check (finding 1: the UI's feed pass journals TmuxMissing as server:feed); fixed in the same PR, finding 2 to BACKLOG
S8b: gate #764 (merge_ok) — rejected on the lead's recommendation: the feed's silence narrowed to TmuxMissing (R2-1), other refusals in a feed pass journaled
2026-12-07: the label Feature: Cloud for the epic's tasks — the human's wish, but .lado/tracker.yaml maps no such label; the human: leave it unchanged for now (no label set, no PR)
S8b: gate #765 (merge_ok, after the manual checks on macOS and lado-check, part A repeated on the final head) — approved as recommended
S8b review: nothing changed the plan; S9 starts without a gate
S9: question #10744 (who starts a server that fell in silence: on demand, as now); gate #767 (design_ok) — approved as recommended
S9: question #10773 (a task for the flaky stop test: the lead first said yes, then no — it failed 2 of 2 on the PR and 0 of 30 on main, so finding F7 of the PR, fixed in it); gate #769 (merge_ok, after the manual checks on macOS and `lado-check`, F8 found on `lado-check` and fixed; F9–F11 declined) — approved as recommended
S9 review: the leftovers carried into S11 (check_starts/check_turns across tmux), S15 (F10), S17 (idle CPU) and Later (F9, F11, the stop test, macOS checklist traces); nothing carried into S10 — S10 starts without a gate as LAD-379 (relates to LAD-318)
S10: questions #10846 (the SDK in the server builds the MCP answers, the front relays them), #10848 (F7 fixed in both modes); gate #772 (design_ok, with the lead's two comments: the memo of built SDK servers under no shared lock with an isolation test, the Mac check with Claude Code ≥ 2.1.332 and the first tools/list timed) — approved as recommended
S10: question #10875 (the brief's threshold: the first tools/list in server mode 41 ms against main's 37 ms for a handshake client, 41 against 379 ms for Claude Code on 2026-07-28; accept +4 ms, no keep-alive) — approved as recommended
S10: gate #780 (merge_ok, after the manual checks on macOS and `lado-check`; minors F1–F4, F6 declined; the container-resume CI flake left as first seen) — approved as recommended
S10 review: S10 done; S11 changed — a live run with a server-mode case (no live run has seen a real CLI's tool call in server mode before the human switches to it) and S10's declined minors F2, F3 fixed there (F1, F4, F6 where touched); the start throttle note into S18a; the container-resume flake into Later; the OpenRouter account (not the key) as an open check — waits at step_ok
S11: gate #781 (step_ok; a server-mode live run in its check, S10's F2/F3 fixed there, the OpenRouter account topped up before its live runs) — approved as recommended
S11: gate #782 (design_ok, no comments) — approved as recommended
S11: questions #10985 (LAD-381, the flaky stop test seen again), #10997 (LAD-382, the plugin dispose smoke flake seen again, OpenCode after Kilo); gate #791 (merge_ok, after the manual checks on macOS and `lado-check` and a second live run on the final head; a simple call in server mode ≈ 7 ms against 3.6 ms, over the brief's 20 %, accepted; Kilo's tool timeout ≥ 55 s measured) — approved as recommended
S11 review: S11 done; S12 gains S11's route and declined minors (X3, X4 where touched) and the RC freeze rule; S17 gains the simple call's latency and the 60 s START_HOLD seen on the Mac; LAD-381, LAD-382 and two small notes into Later; the release after S11 (RC 0.51.0, the human's LADO on `server` mode) asked — waits at step_ok
S12: gate #796 (step_ok; RC 0.51.0rc1 now, the human's comment: main frozen from the RC to the final, S12 merges after the final) — approved as recommended
S12: gate #811 (design_ok, no comments) — approved as recommended
S12: gate #816 (merge_ok) — rejected as recommended: no macOS zsh + Linux bash checklist on a real agent in PR #434; the developer writes it, runs it in the container, adds the list_models timing before/after on the Mac; the flaky CI jobs (LAD-382 + two new tasks) proposed to the human
S12: gate #818 (merge_ok, after the Linux check on `lado-check` with Kilo and OpenCode, the checklist fixed from it, then the human's Mac check with Claude Code 2.1.341, all passed; list_models 3.51 → 3.19 s Mac, 9.95 → 8.21 s Linux; approved after 0.51.0 was released, the CHANGELOG conflict resolved above the dated 0.51.0) — approved as recommended. The human: the Linux check comes first, the Mac checklist after its fixes. Outside the step: 0.51.0 released (PR #435, tag v0.51.0), ROADMAP PR #436 merged; LAD-382 commented, LAD-384..LAD-386 created on the human's yes
S12 review: S12 done (#434, dc058f35, after the final 0.51.0); S13 gains S12's binding, its checklist traps and a look at LAD-386; S17 the `list_models` time (the CLIs' own lists); S18a the other-socket `update`/`attach`/`start` (F2, the proposal's Out of scope), where it goes asked at S13's `step_ok`; the human's order of manual checks (Linux first) into the State; LAD-384..386 into Later — waits at step_ok
S13: gate #824 (step_ok; the other-socket `update`/`attach`/`start` into S18a, option «а») — approved as recommended
S13: question #11523 (the run's end git in `flow_advance` on the session's environment: here or with `flow_start`/`flow_cancel`) — the latter, as recommended; carried into S14b
S13: gate #827 (design_ok, no comments) — approved as recommended
S13: gate #828 (merge_ok) — rejected as recommended: F1 (`status >= 500`) and F3 (the isolation test waits for a mark of A's hold, not a sleep) in one commit; F2 left; +7 ms (+37 %) of a warm `finish_worker` in `server` mode accepted; the UI's Finish git into S14b; the manual checks after the fix
S13: gate #831 (merge_ok, after `lado-check` with Kilo and OpenCode, the checklist fixed from it, then the human's Mac with Claude Code 2.1.341, all passed) — approved as recommended
S13 review: S13 done (#437, 4676ffff); S14a proposed split into S14a (long operations, on `finish_worker`) and S14a2 (`spawn_worker`), the S12 proposal's launch variables into S14a2; S18a gains the Mac stop and the shutdown line; the checklist trap `find -H /tmp` into the brief; LAD-386's cause to the tracker asked — waits at step_ok
S14a: gate #832 (step_ok; the former S14a split into S14a, long operations on `finish_worker`, and S14a2, `spawn_worker`; LAD-386's cause written into the task) — approved as recommended, no comment
S14a: question #11597 (the long operation's deadline) — 120 s, as recommended; gate #833 (design_ok, no comments) — approved as recommended

S14a: gate #834 (merge_ok, after `lado-check` with Kilo and OpenCode, the checklist fixed from it in 3 places, then the human's Mac with Claude Code 2.1.341, all passed; F1 declined) — approved as recommended
S14a review: S14a done (#438, f5d954cc); S14a2 (LAD-389) next without a gate (the plan unchanged for it: the split approved at #832); S14b gains `lado finish` outside the server's one-finish set; S18a gains the on-demand server ended by a Kilo session's stop; Later: F1, the default mode's 60 s tool timeouts, the container flake's third sighting (LAD-384 comment asked); the checklist traps (OS-guarded lines, `find -H`) into the brief as a pre-review check

S14a2: question #11620 (a start cut by a restart) — option 1, a retry with the same name clears an empty leftover, as recommended; question #11622 (the Mac login window) — option 1, an optional last step decided at the check, as recommended; gate #835 (design_ok, no comments) — approved as recommended
S14a2: the container flake of PR #424 and #438 (`test_a_container_killed_without_its_stop_resumes_its_sessions`) — into LAD-384 as a comment, as recommended (the human: "да", 2026-12-10)
S14a2: gate #841 (merge_ok, after `lado-check` with Kilo and OpenCode, the checklist fixed from it in 3 places, then the human's Mac with Claude Code 2.1.341, all passed; +35 ms of a spawn in `server` mode accepted; the login window not checked, the human's choice) — approved as recommended
S14a2 review: S14a2 done (#439, 62de0f6e); S14b gains a check (the isolation test shown red once) and the checklist rule (kill on a mark of the held part) — `next`, waits at step_ok; S15 gains the optional login window; S17 gains the spawn timings; Later: the live token, ignored files at a finish, E2, `lado log` BrokenPipe (task asked)
S14b: gate #843 (step_ok, S14a2 review; no comment) — approved as recommended
S14b: question #11812 (ignored files at a finish) — leave as is, stays in BACKLOG, as recommended; gate #845 (design_ok, full scale; the UI refuses Finish and a run-ending gate answer for a session without the record in both modes) — approved as recommended
S14b: the CI timing flake (`test_a_session_start_s_wait_for_mcp_ends_within_the_hook_s_deadline`) → LAD-393, `lado log` BrokenPipeError → LAD-394, both outside the epic (the human: "да", 2026-12-11)
S14b: gate #854 (merge_ok, after `lado-check` with Kilo and OpenCode 16/16, the checklist fixed from it in 1 place, then the human's Mac with Claude Code 2.1.341 8/8; `flow_start` in `server` mode +24 % ≈ 5 ms accepted with it; F2, F3, F5, F6 declined) — approved as recommended
S14b review: S14b done (#441, f392666e); S15 gains the S14b leftovers (the helper acting for a session, the "`lado update` starts every session again" wording, the new session's recorded environment) and the zsh word-splitting rule — `next`, waits at step_ok; S17 gains the S14b timings; Later: F2, F3, F5, F6, the UI's git reads on the server's environment, LAD-393, LAD-394
S15: gate #857 (step_ok, S14b review; no comment) — approved as recommended
S15: question #12083 (the new session's environment) — a copy of the calling session's record, as recommended; question #12085 (a half-started session after a crash) — left as is, into BACKLOG, as recommended; gate #861 (design_ok, full scale; only `lado attach` forces a server start, both modes) — approved as recommended
S15 review: the human, 2026-12-11 — `start_session` +16 ms (30 %) in server mode accepted (1a); the spec sentence about `lado mcp`'s process tree narrowed in the PR, the detach of a server started on demand stays in S18a (2a); a local-only round after the LADO_REPOS fix, no third external round (supervisor)
S15: gate #866 (merge_ok) — approved after `lado-check` (Kilo, OpenCode), the human's Mac run (7/7, keychain login; the login window not run) and the live rerun on the final head (3 of 3), as recommended
S15 review: S15 done (#445, 3cd015df); S17 gains `start_session`'s +16 ms; S18a gains the detach of a server `lado mcp` started and the spec's exception; Later: F5, F9, the started session's model, the half-made session, the `test_agent_socket.py` flake; the S17 brief gains the rule "expectations by LADO's records, not the model's words"; questions at step_ok: S16 (key rotation) moved to M2b (recommended: yes), a task for the flake (recommended: yes) — `next`, waits at step_ok with S17
S17: gate #867 (step_ok, S15 review; no comment) — approved as recommended: S16 (key rotation) moved to M2b after M2b-8; S17 next (LAD-397); the flake task LAD-396 created (derived from LAD-395)
S17: question #12246 (findings of the human's server mode since 2026-12-09) — none; question #12248 (the false `server_unreachable` at a start) — fix the measured cause in the step (the SDK loaded at the server's start, suspected), as recommended; question #12250 (Claude Code's hook rows) — rechecked by `hook_waits` on the human's Mac, as recommended
S17: gate #868 (design_ok, full scale; the SDK preload and the server start time to check at review) — approved as recommended
S17: the developer's proposal (a late answer shown as `server_unreachable`) — the task LAD-398 created (derived from LAD-397), to Later before server mode becomes the default, as recommended; the reviewer's question (the SDK loaded at every server start: +0.2–1.2 s, +26 MB, in either mode) — A, keep it as designed with an honest line in the PR, as recommended
S17: thresholds past D6 (`lado-check` and Mac figures) — LAD-399 (cache of `list_models`), LAD-400 (server CPU at rest, low priority), `list_agents` accepted without a task; the CI flake — LAD-401; all derived from LAD-397, as recommended ("1 да, 2 да, 3 принять, 4 да", 2026-12-14)
S17: the notice of a hook that started the server and queued its own event (Mac run, 7a) — added to LAD-398, not to S17, as recommended (the human's yes, 2026-12-14)
S17: Claude Code 2.1.346 defers `.mcp.json` tools (the Elicitation smoke) — LAD-402 (derived from LAD-397); the flake `test_the_server_stops_with_a_stream_open` — added to LAD-401; as recommended ("1 да, 2 да", 2026-12-14)
S17: gate #869 (merge_ok) — approved after `lado-check` (Kilo, OpenCode: 0 of 40 false notices), the human's Mac run (Claude Code: 0 of 23) and the checklist fixed from both, as recommended; no live run (no hook number or timeout changed)
S17 review: S17 done (#446, 5f641766); the former S18a split in three (S18a: the on-demand server outlives its starter, with S17's throttle finding; S18a2: stop, update, uninstall around sessions, Q-2; S18a3: commands follow the recorded tmux socket); LAD-398 and LAD-400 made steps S17b and S17c before S18b; Later: S17's unmeasured 24 h and 10-minute outage, declined F5, F6, E2–E4; LAD-399, LAD-401, LAD-402 stay in Later; the S18a brief gains the traps "a checklist line of one OS" (macOS `ps` split) and "the branch's build with its web UI" (both met before) and "CLI versions at the start and the end of a check" — `next`, waits at step_ok with S18a
S18a: gate #870 (step_ok, S17 review; no comment) — approved as recommended: the former S18a split into S18a, S18a2, S18a3; LAD-398 and LAD-400 made steps S17b and S17c before S18b; S18a next. Gate #871 (the run's visit limit) — continue, as recommended
S18a: gate #872 (design_ok, hotfix, server-outlives-its-starter: a launcher detaches the server, the stamp goes once the server is up) — approved as recommended (the Mac keychain line and the parent per CLI asked for the checklist)
S18a: CI flakes on PR #447, each passed on one rerun — added to LAD-382 (Kilo dispose teardown), LAD-401 (`test_the_server_stops_with_a_stream_open`), LAD-393 (`test_a_session_start_s_wait_for_mcp_ends_within_the_hook_s_deadline`), LAD-384 (`test_a_resume_that_fails_is_not_tried_again`, server mode); the BACKLOG line on `make web`'s minimum Node allowed in the step's branch
S18a: gate #876 (merge_ok) — first "wait" until `lado-check` (Kilo, OpenCode) and the human's Mac run passed (no defects), then approved as recommended
S18a: CI red on the archive commit (fastq@1.20.4 without provenance, mise's trust policy, a container test; main too) — the human chose option 2 (a separate fix first, not a merge past a red `ci-ok`), as recommended: LAD-404 created (derived from LAD-403); gate #879 (design_ok, hotfix: exclude that one version for that one install) and #880 (merge_ok) approved as recommended; merged a9ace076, then S18a merged f937ad81
S18a: question #12488 of LAD-404's developer (the CI shard at the 15-minute limit) — "Да, завести", as recommended: LAD-405 (derived from LAD-404)
S18a2: gate #882 (the epic run's visit limit, after the S18a review's `continue`) — continue, as recommended; LAD-406 created (derived from LAD-349)
S18a2: gate #884 (design_ok, LAD-406 server-stop-with-sessions) — approved as recommended; questions #12534 (refuse only for server-mode sessions, `--force`) and #12536 (`lado ui --host/--port` moves a running server, in this task) answered as recommended
S18a2: CI flakes on PR #449, each passed on one rerun — added to LAD-384 (`test_a_container_killed_without_its_stop_resumes_its_sessions`, server) and LAD-401 (third occurrence; and `test_the_server_stops_with_a_stream_open` again, 2 ms past its 0.8 s bound); lado-check (Kilo, OpenCode) passed, no product defects, three checklist fixes (the `tui.silent` 'no socket; queued' line during a `lado ui` move is a notification hook's one try, allowed as the LAD-398 class)
S18a2: the human's Mac run of PR #449 at 816cc333 (Claude Code 2.1.346 → 2.1.347 auto-updated mid-run) — every step as expected, no product defects (update 21.2 s, no hook waited; the move's message typed once, 0 notices); for the review: the 0.0.0.0 warning written to server.log before the new server's header, `DISABLE_AUTOUPDATER=1` for Claude Code checklists, a block's last `ls` ending with code 1; gate #885 recommended approve
S18a2: gate #885 (merge_ok) — approved after `lado-check` and the human's Mac run, as recommended
S18a2 review: S18a2 done (#449, a0f62aee); no release since f937ad81; S18a3's frame checked against main (the update resumes with a socketless `lado start`, `lado attach` looks on the caller's socket) and unchanged; leftovers into S18b's notes (F4: `lado server` over a running server names `lado server stop`; the 0.0.0.0 warning before the new server's header in `server.log`; F1: CHANGELOG's blank line) and "Later" (E1, E4, F2, F3; the container's image-wide `LADO_CONTAINER=1` met by a trial `server`-mode home; LAD-407; the flakes in LAD-384, LAD-401); the S18a3 brief gains the traps "the CLI updates itself mid-check" (`DISABLE_AUTOUPDATER=1`), "a message around a stop is typed once, before or after", "count notices in a window like a server move", "a block's last command exits 0 on success"; budget ≈ $4.95 of $10, the $5 warning given 2026-12-15 — `continue`, S18a3 next
S18a3: gate #894 (the epic run's visit limit, after the S18a2 review's `continue`) — continue, as recommended; LAD-408 created (derived from LAD-349)
S18a3: question #12764 (`lado start` over a session running on another socket) — refuse naming the socket, with `lado attach`, as recommended; gate #896 (design_ok, hotfix commands-follow-session-socket) — approved as recommended; the resume's Agent API mode (the updater's, not the session's) noted for S18b
S18a3: lado-check (Kilo, OpenCode) of PR #452 passed, no product defects (≈ $0.038); three checklist fixes (`l408idle` prints the final status, `$T/installed` reset between passes, a check that the web bundle exists); the review converged with F1 (the UI plan's resume command lacked the socket) fixed in 89e3caf4; CI green at ab036fca
S18a3: the human's Mac run of PR #452 at ab036fca (Claude Code 2.1.348 → 2.1.351 auto-updated mid-run despite `DISABLE_AUTOUPDATER=1`: the agent takes its environment from the login shell, not the shell of the checklist) — every step as expected, no product defects, no errors.jsonl (server update 4.4 s, default 1.1 s; the message typed once; one server started; the loop back after `attach`); for the review: the checklist's way to stop the CLI's update, the resumed server logged `started by ui`, step 7 leaves Claude Code's trust entries for the trial repos in `~/.claude.json`, the trial server's port 8000 against a working LADO; gate #898 recommended approve
S18a3: gate #898 (merge_ok) — approved after `lado-check` and the human's Mac run, as recommended
S18a3 review: S18a3 done (#452, d5d14f62); no release since a0f62aee (v0.51.0 still the last tag); no epic numbering in the step's diff outside docs/epics; S17b's frame and check unchanged; leftovers into S18b's notes (the update's restarted server logged `started by ui`) and "Later" (the supervisor-ended notice's resume command without the socket, BACKLOG; refuted E1; the resume by hand from another shell; the CI shard at its limit, LAD-405; the LAD-396 flake on PR #452; the checklist's `~/.claude.json` trust entries and trial UI port; Claude Code's auto-update past `DISABLE_AUTOUPDATER=1`, twice, a pattern); the S17b brief gains the traps "set the CLI's auto-update off where the agent reads its environment, or record the versions", "a trial UI port of its own", "the cleanup names what LADO leaves in `~/.claude.json`"; budget ≈ $5.27 of $10 — `continue`, S17b next
S17b: gate #904 (the epic run's visit limit, after the S18a3 review's `continue`) — continue, as recommended; S17b resumes its existing task LAD-398
S17b: questions #12919 (a late answer gives nothing in the feed) and #12921 (the queue entry's optional cause field is part of the step) — answered as recommended; gate #905 (design_ok, hotfix queue-notice-tells-late-from-down) — approved with the comment: events queued as "late" or "starting" for more than a minute still give the notice, with its old text, with a test
S17b: lado-check (Kilo 7.9.0, OpenCode 1.19.6) of PR #453 at 0b9d8aaa passed, no product defects (≈ $0.021; live ≈ $0.235); the server listens ~2.04 s after its start there, past the hook's 2 s budget, so the hook that started it always queued `(starting)` without a notice (as the approved design allows); three checklist fixes sent to the developer; LAD-401 commented (`test_a_finish_past_its_deadline…` in the developer's run)
S17b: review of PR #453 converged (no blockers, four refuted minors for Later), the checklist fixed after lado-check at the same head 0b9d8aaa; gate #907 recommended approve after the human's Mac run
S17b: the human's Mac run of PR #453 at 0b9d8aaa (Claude Code 2.1.351 throughout, not updated) — every step as expected, no product defects, no errors.jsonl (late answer: one `queued (late)`, 0 notices; a hook that started the server answered live in 0.8 s, server.json 0.7 s after its start; a real outage: the notice with its old text, 1 event); for the review: the notice says "tried for 1 s" for a 0.0 s hook (rounded up), `idle after 0 s` after a fast turn worth a line in checklists; gate #907 recommended approve
S17b: gate #907 (merge_ok) — approved after `lado-check` and the human's Mac run, as recommended
S17b: the human, 2026-12-18, after the epic's overview (artifact `epic-overview`: the track's goal, M2a as M2b's base, five of six "done" criteria met, the path five steps longer, S17c offered to move after the flip) — "не менять план, делаем как задумывали": S17c, then S18b
S17b review: S17b done (#453, 0892663e); no release since v0.51.0; S17c's frame checked against main and LAD-400 and unchanged; leftovers into S18b's notes (the server's ~2.04 s cold start on `lado-check`, past a hook's budget) and "Later" (the ledger's declined F1–F4, the died-before-listening case, "tried for 1 s" rounding, `idle after 0 s` in checklists, the new flake `test_no_tmux_is_told_as_its_reason` with question #13015 open, LAD-401 again); S17c's brief gains the trap "judge a turn by `lado log`, not `idle after 0 s`"; budget ≈ $5.53 of $10 (account ≈ $5.80) — `continue`, S17c next
S17c: gate #913 (the epic run's visit limit, after the S17b review's `continue`) — continue, as recommended; S17c resumes its existing task LAD-400
S17c: question #13055 (the CPU bar at rest with 5 sessions) — at most 3.05 s/min on every machine and at most half of main's figure on the same machine, a machine meeting one and not the other stops and asks, as recommended; gate #917 (design_ok, hotfix session-passes-keep-connection: a session's passes keep one database connection, no transaction or read snapshot between calls) — approved as recommended; no live run (no path to a CLI changes)
S17c: `lado-check` run of PR #454 (7de4daf8, Kilo 7.9.0, OpenCode 1.19.6) — passed; the server's CPU at rest with 5 sessions main 3.42/3.70 → branch 0.78/0.76 s/min, both conditions of #13055 met; delivery unchanged in both modes; no `hooks.log` or `errors.jsonl`; ≈ $0.02; checklist fixes to the developer (wait 30–60 s before the first window, `git clone` next to `L=`); gate #918 (merge_ok) recommended "approve only after the human's Mac run"
S17c: the human's Mac run of PR #454 (7de4daf8, Apple M2, Claude Code 2.1.352 → 2.1.353 by its own update mid-step-2, run twice, 2026-12-18 and -19) — passed; the server's CPU at rest main 0.52/1.20/7.38 → branch 0.24/0.54/1.48 s/min with 0/1/5 sessions (run 1: 8.20 → 1.88), both conditions of #13055 met; delivery unchanged in both modes; no `errors.jsonl` or `hooks.log`; notes for later checklists: Claude Code updates itself mid-check, `~/.claude.json` keeps trust only for the repo, not for the sessions' worktrees; gate #918 recommendation updated to "approve now"
S17c: gate #918 (merge_ok) — approved after `lado-check` and the human's Mac run, as recommended
S17c review: S17c done (#454, 1706165d); no release since v0.51.0; S18b split by the signs of a split (parts that merge on their own, each leaving LADO working): S18a4 "before the flip" takes S18b's papercut notes (the `lado server` hint and `server.log` warning order, an update's resume mode and its `server.log` label, the cold start on `lado-check` past a hook's budget, CHANGELOG's blank line), S18b keeps the flip, its docs, CI, the UI notice decision and the release; S18b's update check from the latest release (0.51.0), not 0.50.x; new open question 5 (release 0.52.0 before the flip, recommended after S18a4); leftovers into "Later" (F1 hardening: a nested `connect()` under `kept_connection` must fail loudly; F2; the proposal's out of scope; the `close_viewers` BACKLOG entry; LAD-409 and LAD-410 on the human's yes #13015 and #13070); S18a4's brief gains the traps of the Mac runs (Claude Code updating itself mid-check, `~/.claude.json` trust only for the repo, CPU windows ≥ 60 s after a start); budget ≈ $5.57 of $10 (account ≈ $5.76) — `next`, S18a4 for the human's yes
S18a4: gate #924 (step_ok, the S17c review's `next`: S18a4 split from S18b, S18b's update check from 0.51.0, open question 5) — approved as recommended; gate #926 (the epic run's visit limit) — continue; tracker task LAD-411 created, derived from LAD-349
S18a4: questions #13140 (`lado update` resumes each session in its recorded mode, the server first when any was in server mode), #13142 (the `lado server` hint by situation: `lado ui` or `lado ui --host/--port`, then `lado server stop` or the server-mode sessions and `--force`), #13144 (`started by update` in `server.log`, passed by an environment variable so a rollback is unharmed), #13146 (the cold start only measured and recorded, no code) — as recommended (as the human answers them); gate #927 (design_ok, tweak server-hints-and-resume-mode) recommended approve; no live run (no path to a CLI changes, both modes already live-checked)
S18a4: gate #927 (design_ok) — approved as recommended
S18a4: review converged (PR #455, fa900b16, CI 33/33; the container hint fixed red-first; F "warnings of a server that died before its header" declined); gate #928 (merge_ok) recommended "approve only after the human's Mac run", the cold-start figures of lado-check and the Mac into the PR's docs first; no live run
S18a4: `lado-check` run of PR #455 (fa900b16, Kilo 7.10.0, OpenCode 1.19.6) — passed; hints, `server.log` order, `lado update` each session in its recorded mode with the server first and `started by update`; cold start median of 10 main ≈ branch (Kilo 2.28/2.28 → 2.25/2.29 s, OpenCode 2.34/2.28 → 2.32/2.29 s); no `errors.jsonl`; ≈ $0.045; checklist fixes to the developer (Kilo's `session.idle` in step 4, removing a check-made `~/lado` clone) and the figures into `docs/design/agent-api.md`
S18a4: the human's Mac run of PR #455 (3d25188c, Apple M2, Claude Code 2.1.353, no self-update) — passed every product expectation: hints word for word, `server.log` order, a hook-started server answered live in 0.8 s, `lado update` with the server first, `started by update`, each session in its recorded mode, cold start main 0.546/0.547 ≈ branch 0.546/0.546 s, no `errors.jsonl`; two checklist defects, macOS only (`$2:` in zsh, awk under a decimal-comma locale) to the developer with the Mac figures for the docs; gate #928 recommendation "approve once the figures are in and CI is green"
S18a4: gate #928 (merge_ok) — approved after `lado-check` and the human's Mac run; the Mac figures in the docs at 111b9fb5 before the merge
S18a4 review: S18a4 done (#455, 44f868dd); no release since v0.51.0 (0.52.0 open, now holding S12–S18a4's fixes); S18b's frame and check unchanged but for one design question added from S18a4 (how sessions recorded `inprocess` move after the flip, since an update now keeps each session's mode: a one-time loud move, a restart hint, or as they are until M2a-13) and the UI server's mode after an update noted; open question 5 (0.52.0 before the flip) asked now, recommended: release now, S18b's design and build during the RC, its merge after the final; leftovers into "Later" (F3, the design's out of scope, Kilo's own hook writing `started lado server`, the two macOS checklist defects); S18b's brief gains the traps (`${2}` before a colon inside functions, `LC_ALL=C` on every awk of fractions, the hook label may be the agent's own, a check-made `~/lado` clone removed only by its guard; Claude Code did not update itself this time); budget ≈ $5.63 of $10 (account ≈ $5.69) — `next`, S18b and question 5 for the human's yes
S18b: gate #929 (step_ok, the S18a4 review's `next`: S18b with the old-session question for its design) — approved as recommended; question #13183 (release 0.52.0 before the flip, recommended yes) — the human: "Нет, выпустить всё вместе с включением": one release, 0.52.0, with S12–S18a4's fixes and the flip
S18b: gate #930 (the epic run's visit limit) — continue; tracker task LAD-412 created, derived from LAD-349
S18b: questions #13189 (sessions started before the flip: nothing special, docs only — the update from 0.51.0 resumes them in the updater's env, i.e. server), #13191 (UI notice of unreachable server: none, "reconnecting…" and `lado log` suffice), #13193 (`lado update` to a version before the flip resumes sessions in `inprocess` unless the shell sets the variable), #13195 (CHANGELOG option 1, its two promises checked against `inprocess`) — as recommended; gate #931 (design_ok, full scale, server-mode-by-default; the release after the merge, RC first) recommended approve; a live run of the four CLIs needed
S18b: gate #931 (design_ok) — approved as recommended
S18b: live run of the four CLIs on the branch ($0.244 + $0.093 Codex rerun): Kilo 12, OpenCode 12, Codex 13 passed after a harness fix (the live/smoke fixture did not stop the server `lado start` brought up in its LADO_HOME); Claude Code 11 passed, 2 skipped, 6 teardown errors of the same cause — the lead: one rerun of Claude Code on the subscription, as the harness changed
S18b: Claude Code live rerun — 10 passed, 2 skipped, 1 failed on the model's typo ("discarted" for "discarded" in test_the_supervisor_s_finish_worker_is_made_by_the_server_in_server_mode), no teardown errors; the lead accepted both runs together, no third run; the test's strict word check into BACKLOG; OpenRouter ≈ $0.34 in S18b so far
S18b: CI flakes on PR #456 — questions #13235 (test_the_server_stops_with_a_stream_open, 0.95 s against 0.8 s) and #13243 (the first-run guide's Esc UI test) recommended "create"; integration (3.10, server, 3) cancelled at 15 min twice, a comment in LAD-405; integration shards on the PR no longer than main (longest 13:53 against 14:36–14:42), Q-3 holds; server-mode shards stay near the 15-min limit (LAD-405)
S18b: review converged (PR #456, cdde986e, CI 33/33, 3 local and 2 external rounds; F1–F4, E1 (doctor made an empty lado.db), E3 fixed; F5 (the UI update plan names no mode on a downgrade) and E2 (a mistyped variable printed as a mode) declined); question #13252 (ModelCards vitest timeout) recommended "one task with the BACKLOG entry moved into it"; gate #936 (merge_ok) recommended "approve only after lado-check (with Docker if there) and the human's Mac run"; no live rerun (only docs, doctor and the harness changed after it)
S18b: `lado-check` run of PR #456 (cdde986e, Kilo 7.10.0, OpenCode 1.19.6) — the flip, `inprocess`, the update from the real 0.51.0 (sessions to server), the rollback (sessions to inprocess), doctor in an empty home: passed; DEFECT (OpenCode, step 4): 0.51.0's update resumes sessions, then `lado ui --port` moves the server and keeps it down ~3 s; an agent whose `lado mcp` asked for the tool list in that window got "kept down" and never retried — no tools, `server_unreachable`, no reply; Docker not run (no socket access); checklist fixes (stop l412n's server between passes, count server_unreachable and mcp_ready in step 4); ≈ $0.051; gate #936 recommendation changed to reject with the defect, the developer starts the fix
S18b: the defect's cause (the developer): `lado mcp`'s front gets `KeptDown` (both the update lock of 0.51.0's running update and the server lock of `lado ui`'s move held) on `/mcp/tools`, does not retry it, exits; a hook in the same window queues with cause `unreachable`, hence the false notice; the lead approved the fix: the front retries `KeptDown` within its 10 s, hooks unchanged, a `KeptDown` queue entry gets cause `starting`; red tests first, pushed only after #936 is rejected; live run Kilo, OpenCode, Codex; Claude Code by the Mac check; the Docker update from the 0.51.0 image an optional manual block
S18b: the fix ready locally (82f216f6 red tests, 8c374d0e the fix: the front retries `KeptDown` within MCP_RETRY_FOR, a `KeptDown` queue entry gets cause `starting`); make test, integration in both modes, openspec green; live run Kilo 12, OpenCode 12, Codex 13 passed (≈ $0.23); checklist fixed (stop l412n between passes, l412ready, the Docker block optional for the human's machine); not pushed while #936 waits for the human; S18b ≈ $0.62 so far, the epic ≈ $6.2 of $10
S18b: gate #936 (merge_ok) rejected by the human with the lead's reason (the `lado mcp` KeptDown defect after the update from 0.51.0); the run back in build (visit 5), the developer pushes 82f216f6 and 8c374d0e and the PR body; then review, the lead's `lado-check` rerun on the new head, the human's Mac run
S18b: `lado-check` rerun of PR #456 (8c374d0e, Kilo 7.10.0, OpenCode 1.19.6) — the flip, `inprocess`, the update from the real 0.51.0 with running sessions 5 times (Kilo 2, OpenCode 3) each with a rollback, doctor in an empty home: passed; after every update and rollback both sessions `server_unreachable 0, mcp_ready 1`; the race met in all 3 OpenCode updates (a hook during the move, queued `starting`, the agent got its tools); no `lado mcp` line in hooks.log (no mcp in the window, or a silent retry: not distinguishable); no checklist defects (both earlier fixes work); OpenCode first start 177 s (its own first-run config load) and one 164 s Kilo turn (OpenRouter ECONNRESET) — not LADO; Docker not run (no socket access); ≈ $0.062
S18b: the human's Mac run of PR #456 (8c374d0e, Claude Code 2.1.353, #13292): steps 2–6 passed, step 4 `server_unreachable 0, mcp_ready 1` for both sessions, the move race happened (`queued (starting)`) and the fix held; checklist defects: `db.py` with `mode=ro` cannot open 0.51.0's WAL base on macOS (no -shm), the Docker block lacks git author, `--provider` and the agent login (0.51.0 starts no session without it); Docker: image, `make test-container` 67 passed, the image switch passed, the update with sessions not checked — moved to the readiness check with the fixed block and the human's token; gate #937 recommended approve; the developer fixes the checklist in the PR body only
S18b: gate #937 (merge_ok) approved by the human; the integrator merges PR #456
S18b review: S18b done (#456, 14a0f11e), every step of the plan done → finish (readiness); no release since v0.51.0 (0.52.0 open with S12–S18b); no epic numbering in the step's diff outside docs/epics (one line of the archived tasks.md states the rule itself); base since 44f868dd: only #456; techniques: record the result, leftovers to "Later" (F5, E2, F6, R1, the proposal's "Out of scope", the checklist traps), tasks born into "Later" (LAD-413, LAD-414, LAD-415), a check open until release (the Docker update from the 0.51.0 image with sessions; the release 0.52.0 with its checklist `docs/releases/0.52.0.md`, written by the first RC or by delivery at readiness); found: LAD-318 still Backlog though S18b was to close it (a tracker write on the human's yes); LAD-405 recommended soon after the release; budget ≈ $6.31 of $10 (S18b ≈ $0.68)
Readiness (visit 1, delivery, #13310; report docs/epics/lad-349/report.md and `docs/releases/0.52.0.md`, 90330142): `gaps` — one: the CI budget Q-3 not met since the flip (the longest `server` integration shard 860–916 s against Q-3's ≈ 700 s, +85–96 %; `integration (3.10, server, 3)` cut at its 15-minute limit on main's merge of #456, 890 s on the rerun; three of twelve shards within a minute of the limit; an RC needs a green CI on its commit); the rest ready: 27 pull requests merged, local checks green on 14a0f11e, no epic numbering in the product, the update from the real 0.51.0 and the rollback in a container (Kilo, ≈ $0.017); the Docker update with sessions not run there (no Docker), it is in the release checklist for the human; open for the human: closing LAD-318 (recommended yes) and #13301 (recommended a comment on LAD-405, no new task)
Review after readiness: the gap becomes step S19 (LAD-405, the CI budget of `server` mode: split the `server` integration shards so the longest is within ≈ 700 s, `timeout-minutes` with ≥ 3 min margin; CI and test harness only); the lead recommends keeping Q-3's bar and meeting it by splitting, and proposes no live run and no manual check (no product code); State: Next S19 on the human's yes, then readiness again; budget ≈ $6.33 of $10 — `next`
S19: gate #941 (step_ok) approved by the human with no comment — S19 (LAD-405) as proposed, Q-3's bar kept, no live run and no manual Mac/`lado-check` run (CI only); the loop limit #942 answered continue; LAD-405 linked derived from LAD-349 and to the plan
S19: question #13316 (5 server shards miss 700 s) answered "6 server jobs per Python, hash split" as recommended; gate #943 (design_ok) approved — the change integration-server-shards (f573680f); the developer builds; `.lado/sdlc.md` says "three shards per Python", the human's file, to fix after the merge on their word
S19: gate #945 (merge_ok) approved by the human — PR #457 (cb567628; longest integration job 511/467/491 s on three PR runs against 890 s on main; 39 jobs in ≈ 9 min, no queue; ci-ok needs the whole integration matrix; same 489 tests in both splits); integrator-2 merges; main's next run checked at the step review
S19 review: PR #457 (6abb57bc) — main's run after the merge 50649675673: every integration job 344–470 s (longest (3.10, server, 1) 470 s), attempt 1 red on one flake in (3.10, server, 5) (`lado server` did not end in 10 s; question #13349, recommended create and link to LAD-412), attempt 2 green; S19's check met (Q-3 ≈ 700 s); S19 done, $0; leftovers to Later (`.lado/sdlc.md` three shards, docs/testing.md Python 3.13 vs 3.14, ≈ 190 s margin); no step left — `finish` to the readiness check again
