## MODIFIED Requirements

### Requirement: A list that cannot be read

While a list is read the picker SHALL show the CLI's configured models and `reading the
models…`. When it cannot be read the picker SHALL say why above the configured models, with
`Read again` when reading may help, and offer `Other name…`. With a built-in default the CLI's row SHALL show the same warning under the field with `Check again`. A Check again that finds the list readable SHALL hand the focus to the field, however soon after the warning showed it was pressed.

#### Scenario: kilo models times out
- **WHEN** `kilo models` does not end in time and the human opens Kilo CLI's picker
- **THEN** it says the command timed out, shows Kilo CLI's external models and `Other name…`

#### Scenario: Codex CLI on another provider
- **WHEN** Codex CLI's model provider is not OpenAI
- **THEN** the picker says Codex CLI gives no list for that provider, with no `Read again`, and
  offers `Other name…`

#### Scenario: Check again finds the list readable
- **WHEN** OpenCode's default is built in, its list timed out so the row warns that LADO cannot
  check it, the list now reads, and the human presses Check again right as the warning shows
- **THEN** the warning goes and the focus is on OpenCode's model field
