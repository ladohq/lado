## ADDED Requirements

### Requirement: The smoke gives OpenCode its plugin package ahead

Every OpenCode smoke test SHALL start with its config folder (`<home>/.config/opencode`)
holding `@opencode-ai/plugin` of the installed OpenCode's version, as plain npm installs it
(`package.json`, `package-lock.json`, `node_modules`), installed at most once per pytest worker
and copied into each test's home, and SHALL fail with npm's output when that install fails.

#### Scenario: Three OpenCode tests at once on a runner

- **WHEN** the cell `smoke ubuntu-latest opencode` runs its tests on three workers
- **THEN** each test's OpenCode finds the package in its config folder, draws its TUI within
  seconds, and the supervisor gives its first sign within LADO's 45 s

#### Scenario: The package of the installed version

- **WHEN** the installed OpenCode is 1.18.35
- **THEN** the copied folder holds `@opencode-ai/plugin` 1.18.35

#### Scenario: npm cannot install it

- **WHEN** the npm install of the package fails
- **THEN** the OpenCode smoke test fails with npm's output, and is neither skipped nor run
  without the package

#### Scenario: Other providers

- **WHEN** a smoke test of Kilo, Claude Code or Codex starts
- **THEN** its home gets no such folder
