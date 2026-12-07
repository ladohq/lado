## 1. The description

- [x] 1.1 `src/lado/mcp_server.py`, the `ask_human` docstring: after the sentence on
  `choices` and `free_answer`, say that several questions are one call each, that the human
  sees an agent's open questions together in one card and answers them in one go, and that
  the answers come together; replace "either with the human's comment as its body when they
  wrote one" with what each reply holds: `Answer to #<id>: <the choice, or the first line of
  the own answer>`, its body the comment on a choice or the whole own answer when it is
  longer than that line; `Dismissed #<id>`, its body the human's comment when they wrote
  one; files the human attached come as the message's artifacts (AC-1, AC-2).
- [x] 1.2 `tests/test_mcp_server.py`, unit: a test that reads `ask_human`'s description
  from `mcp_server.build(...).list_tools()` (as
  `test_the_tools_tell_agents_about_the_human`) and checks, on the whitespace-normalised
  text, the phrase on one call per question answered together in one card, and the phrases
  on the body (a choice's comment, the whole own answer, a dismissal's comment); keep the
  existing `"message from human"` check true (AC-3).
- [x] 1.3 `tests/test_runtime.py`, unit (no test checks it today): an own answer of three
  lines to a free-answer question (`runtime.answer_question("s", id, text="a\nb\nc")`)
  gives a message `Answer to #<id>: a` whose body is the three lines whole, and a one-line
  own answer gives an empty body (the scenario "A long own answer").

## 2. Docs

- [x] 2.1 `docs/design/agents.md`, the paragraph on messages to `human` (around "An answer
  (`Answer to #<id>: ...`) or dismissal"): one sentence that several questions are one
  `ask_human` call each, shown to the human in one card and answered together; and the
  answer's body as the tool now says it. `docs/design/ui.md`'s **Questions** item stays.
- [x] 2.2 CHANGELOG.md, `## 0.51.0 (unreleased)`, Improved: a bold title and at most three
  lines in the user's words, e.g. "**Agents ask several questions as separate cards.** The
  ask_human tool now tells agents to ask each question on its own, so the human gets a
  button per question in one card and answers them together."

## 3. Checks

- [x] 3.1 `make lint` and `make test` pass (AC-4).
- [x] 3.2 `openspec validate ask-human-description --strict` and the trial archive pass.
- [ ] 3.3 Before the pull request: `git fetch origin`, check against `origin/main` for
  conflicts; CI green (AC-4). Not checked: no conflicts with `origin/main`, CI green but
  the four `container` cells, which time out on every branch since 2026-12-04 17:32 UTC
  (run 47395684715, two attempts; feature/lad-374 fails the same), a failure outside this
  change; the human decides at merge_ok.
