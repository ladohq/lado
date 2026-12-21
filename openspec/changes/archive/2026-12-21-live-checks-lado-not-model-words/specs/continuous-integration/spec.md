## ADDED Requirements

### Requirement: A live test checks what LADO did, and of the model's words only the fact asked

A live test SHALL check LADO's state exactly (the agents, windows, worktrees, branches, messages and processes it made or removed), and SHALL check a model's reply only for the fact the test asked it to carry, a name as a word or the start of a word, case aside, waited for among all of that model's replies to the recipient, never as the one exact first reply.

#### Scenario: The model acts before it reads the message
- **WHEN** in the live spawn test a supervisor first spawns a stray worker from the
  notification line and replies about it, then reads the message, spawns `w1` and replies
  naming `w1`
- **THEN** the test passes when the server started `w1` within the limit on the session's
  record and `w1` answered `READY`

#### Scenario: The model misspells its one-word reply
- **WHEN** in a live finish test the supervisor replies `discarted` after the finish removed
  the worker's window, worktree and branch
- **THEN** the test passes

#### Scenario: LADO did not do its part
- **WHEN** the supervisor replies naming `w1` but no agent `w1` was started
- **THEN** the test fails

### Requirement: A live test blocked on one setup is a strict expected failure there

A live test that cannot pass on one setup of the live tests for a known defect SHALL be marked a strict expected failure on that setup only, its reason naming the defect, and SHALL run as any other test on every other setup; it MUST NOT be skipped for it, so that a cell or `make test-live-local` keeps its rule of a pass and no skip.

#### Scenario: Claude Code on the endpoint
- **WHEN** live.yml's claude cell runs on OpenRouter
- **THEN** the supervisor's spawn_worker and start_session tests in `server` mode run for
  Claude Code, and the cell passes only when they pass

#### Scenario: Claude Code on the subscription
- **WHEN** `make test-live-local` runs Claude Code on the subscription token, whose
  supervisor's `lado mcp` gets no login from Claude Code
- **THEN** those two tests run and count as expected failures, and Claude Code is green when
  the rest passed

#### Scenario: The defect is gone
- **WHEN** a test marked as an expected failure passes on its setup
- **THEN** the run is red, naming the test, so that the mark is removed
