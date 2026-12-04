Task: LAD-368

## Why

Symptom: an agent with several questions for the human (a design round of six) sends them
as one message to `human` or folds them, numbered, into the `details` of one `ask_human`
card, so the human answers them all in one text without a button per question; the human
asked why there are no buttons.

Cause: the web UI already does what the human wants, but the tool's description does not
tell agents so. Since LAD-28 (`waiting-card`) every open question of one agent is a
numbered item of that agent's tab in the one waiting card above the composer, each with its
choices, Other… and Skip, and the tab's one button sends all the replies, which reach the
agent together, in one hand-over (`runtime.answer_questions`, the living specs
`chat-question-card` and `question-answers`). The `ask_human` description in
`src/lado/mcp_server.py` speaks of one question only, so agents (and kits written from it,
such as kit-sdlc's analyst) pack a round into one card.

The same description also says the answer comes "with the human's comment as its body".
That holds for a comment on a choice and for a dismissal's comment, but an own answer
longer than its summary line (several lines, or cut to the summary's limit) has the whole
answer as its body (`runtime._human_text`), not a comment.

Options weighed:

- A (taken): the description says how to ask several questions (one call each; the human
  sees them together in one card and answers in one go; the answers come together) and
  what the body of each reply holds. No schema change; one source of truth stays the
  docstring the MCP server publishes. Long-term cost: none beyond the text; it holds for
  every provider, as every CLI reads the same tool description.
- B: a new parameter, a list of questions in one call. The human sees the same card as with
  A; it changes the MCP tool's schema (a minor), needs a rule for the ids returned and for
  the lead's recommendation per question, and overlaps the epic LAD-349 (the agent's MCP
  moving into `lado server`). Declined by the human.

## What Changes

- The `ask_human` tool description (`src/lado/mcp_server.py`): several questions are one
  call each, shown to the human together in one card and answered in one go, their
  answers coming together; the answer's message is `Answer to #<id>: <the choice, or the
  first line of the own answer>`, its body the comment on a choice or the whole own answer
  when it is longer than that line; a dismissal is `Dismissed #<id>`, its body the human's
  comment when they wrote one; files the human attached come as the message's artifacts.
- `docs/design/agents.md`, the paragraph on messages to `human`: says the same about
  several questions and the answer's body.
- CHANGELOG.md: one line under `## 0.51.0 (unreleased)`, Improved. Patch-sized (a tool's
  text, no schema), but 0.51.0 is already the unreleased minor.

## Scope

- `src/lado/mcp_server.py` (the `ask_human` docstring), `tests/test_mcp_server.py`,
  `docs/design/agents.md`, CHANGELOG.md, the delta of `question-answers`.

## Out of scope

- A list of questions in one `ask_human` call (option B): declined by the human; the card
  already gives the human what they asked for.
- `runtime.ask_human`, `answer_questions`, the waiting card, the server's API: unchanged;
  they already behave as the new text says.
- The kits that tell agents to pack a round into one message or one card: they live in
  their own repositories. The human had LAD-375 (kit-sdlc's analyst) and LAD-376
  (kit-builder's `kit-interview`) created for them; kit-lado-dev's design step allows one
  `ask_human` per question already, and the human chose no task for it; kit-epic,
  kit-design-studio and the tracker kits ask nothing so.
- The lead's recommendation is asked once per worker question (`lead-recommendation`), so
  a round of six asks the lead six times: unchanged, as it is today for six cards.
- `docs/design/ui.md`'s question paragraph: it already states the reply's message
  correctly.

## Acceptance criteria

- AC-1: the `ask_human` description says that several questions are asked with one call
  each, that the human sees them together in one card and answers them in one go, and that
  the answers come together.
- AC-2: the description says what the reply's body holds: the comment on a choice, the
  whole own answer when it is longer than the summary's line, a dismissal's comment; and
  that attached files come as the message's artifacts. It no longer says the body is
  always the human's comment.
- AC-3: a unit test reads the tool's description from `mcp_server.build` and checks both.
- AC-4: `make lint`, `make test` and `openspec validate ask-human-description --strict`
  pass; CI is green.
