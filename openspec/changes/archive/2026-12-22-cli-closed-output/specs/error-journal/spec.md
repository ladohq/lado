## ADDED Requirements

### Requirement: A closed standard output ends a CLI command quietly

When the reader of a CLI command's standard output closes it (`lado log <session> | head`,
`lado ls | grep -q x`), the command SHALL end quietly as standard command-line tools do:
no line in `errors.jsonl`, nothing on stderr, no traceback, exit 141. A `BrokenPipeError`
while the command's standard output is still open (a pipe to a child process, a socket)
SHALL stay an unexpected exception: journaled at `cli:<command>`, with its traceback.

#### Scenario: lado log into a closed pipe
- **WHEN** `lado log <session>` of a session with entries writes to a pipe whose reader has
  closed it
- **THEN** the command exits 141 with empty stderr, and `errors.jsonl` gets no line

#### Scenario: Buffered output into a closed pipe
- **WHEN** `lado ls`, `lado --version` or `lado --help` writes to a pipe whose reader has
  closed it
- **THEN** the command exits 141 with empty stderr, without "Exception ignored", and
  `errors.jsonl` gets no line

#### Scenario: A broken pipe that is not the output's
- **WHEN** a CLI command raises `BrokenPipeError` from a pipe to another process while its
  standard output is open
- **THEN** `errors.jsonl` has a line at `where` `cli:<command>` with type
  `BrokenPipeError`, and the command ends with the traceback as before
