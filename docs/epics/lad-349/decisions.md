# Decisions: Session isolation, M2a — the Agent API in `lado server` (LAD-349)

Newest last. Session lad-349; questions and answers in `lado log lad-349`.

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
S6: question #10381 (the server outage notice only as an event in `lado log`, no chat line, no message to the lead); gate #740 (design_ok) — approved as recommended
