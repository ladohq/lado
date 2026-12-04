# LAD-368 ask-human-description: review report

Pull request #420 `fix/lad-368-ask-human-description` → `main`. Scale: tweak.
Head reviewed: `c33c59c7`. The `ask_human` tool description now tells agents to ask
several questions with one call each (the human sees them together in one card and
answers in one go, the answers come together) and says what a reply's body holds: the
comment on a choice, the whole own answer when it is longer than the summary's line, or a
dismissal's comment, with attached files as the message's artifacts. No schema change.

## Rounds

1. Local, precision, `origin/main...10cde900`: a manual read against the spec and the
   code (`runtime.answer_question`, `_human_text`, `_files_line`): findings F1, F2.
2. External 1, Claude Code GitHub Action (request 19:20:52Z, finished 19:21:56Z): no
   blockers; agreed with declining F1, advised fixing F2. It did not read the openspec
   change (the local round checked it). Same model family as the kit's agents: "nothing
   found" weighs accordingly.
3. Local, precision, `10cde900..c33c59c7` (after the human's answer at merge_ok): one
   CHANGELOG line; F2 resolved, no new finding.

External rounds used: 1 of 1. Result: converged.

## Findings

- Fixed: F2 (minor), c33c59c7: the CHANGELOG title "as separate cards" contradicted its
  text "in one card"; it now reads "Agents ask each question in its own ask_human call".
- Declined: F1 (minor): the description does not name the summary of a files-only answer
  (`Answer to #<id>: N files: …`, `runtime._files_line`); it already says attached files
  come as the message's artifacts, which an agent understands. The external reviewer
  agreed.

## Checks on c33c59c7

- `make lint`: clean. `make test` (developer): 6918 passed, 14 skipped;
  `tests/test_mcp_server.py` and `tests/test_runtime.py` in review: 426 passed.
- `openspec validate ask-human-description --strict`: valid; trial archive 99 passed.
- CI run 47410719012: every job green but the four `container` cells, which time out on
  every branch since 2026-12-04 17:32 UTC (feature/lad-374 fails the same); the diff does
  not touch `docker/` or the image.

## Residual risk

- The `container` cells were not seen green on this diff; `ci-ok` waits for them.
- Live tests were not run: `src/lado/mcp_server.py` changed in a docstring only.
