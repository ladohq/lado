## ADDED Requirements

### Requirement: The ask_human description tells agents how several questions go and what a reply holds

The description of the MCP tool `ask_human` SHALL say that several questions are asked
with one call each, that the human sees an agent's open questions together in one card and
answers them in one go, and that the answers come together; and SHALL say that a reply's
body is the comment on a chosen choice, the whole own answer when it is longer than the
summary's line, or a dismissal's comment, and that files the human attached come as the
message's artifacts.

#### Scenario: An agent reads the tool
- **WHEN** an agent lists LADO's MCP tools
- **THEN** the description of `ask_human` says to ask several questions with one call each,
  answered together in one card, and names what the body of an answer and of a dismissal
  holds

#### Scenario: A long own answer
- **WHEN** the human answers question #13 in their own words, in three lines
- **THEN** the agent gets `Answer to #13: <the first line>` with the three lines whole as
  its body, as the description says
