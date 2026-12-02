## ADDED Requirements

### Requirement: The live tests give OpenCode its plugin package ahead

Every OpenCode live test SHALL start with its config folder (`<home>/.config/opencode`)
holding `@opencode-ai/plugin` of the installed OpenCode's version, as plain npm installs it
(`package.json`, `package-lock.json`, `node_modules`), from the same fixture as the smoke,
installed at most once per pytest worker and copied into each test's home, and SHALL fail with
npm's output when that install fails.

#### Scenario: The live cell of OpenCode

- **WHEN** the cell `live opencode` runs its 5 tests, each in a home of its own
- **THEN** each test's OpenCode finds the package in its config folder, draws its TUI within
  seconds, and the supervisor is idle within the test's 60 s

#### Scenario: npm cannot install it

- **WHEN** the npm install of the package fails in a live run
- **THEN** the OpenCode live test fails with npm's output, and is neither skipped nor run
  without the package

#### Scenario: Other providers

- **WHEN** a live test of Kilo, Claude Code or Codex starts
- **THEN** its home gets no such folder
