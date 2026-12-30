# launch-bundle Specification

## Purpose
How an agent's launch is made: a provider renders it as a launch bundle (the files, links, command line and variables the agent needs, with LADO's interpreter as a placeholder) without writing anything, and one materialize writes the bundle where the agent runs and settles the agent CLI's own config there.

## Requirements

### Requirement: Rendering a launch changes nothing

Every provider (Claude Code, Codex, OpenCode, Kilo and the tests' fake providers) SHALL return the agent's whole launch as a bundle from `render` without writing, removing or linking any file or folder and without starting any process, git and the agent CLI included; it MAY read LADO's database and the user's and the repository's files.

#### Scenario: Claude Code's launch rendered
- **WHEN** Claude Code's launch of an agent with skills, read folders, a read-only role, the bypass mode and a model server with a key is rendered on a test home
- **THEN** every file under the test's LADO home, the agent's HOME and the temporary parent is as before, no process was started, and the bundle holds the agent's MCP config, settings, prompt, skill links, command line and variables

#### Scenario: Claude Code's global config untouched by render
- **WHEN** Claude Code's launch is rendered for a session's repository Claude Code does not trust yet
- **THEN** Claude Code's global config is not written, nor made when missing

#### Scenario: Codex's launch rendered
- **WHEN** Codex's launch of an agent with skills, a user Codex config, a model server and a git repository is rendered on a test home
- **THEN** every file under the test's LADO home, the agent's HOME and the temporary parent is as before, no process was started (neither git nor Codex), and the bundle holds the agent's `config.toml`, `user-codex-home`, skill links, command line and variables

#### Scenario: OpenCode's and Kilo's launch rendered
- **WHEN** OpenCode's or Kilo's launch of an agent with skills, read folders, a read-only role, the bypass mode, a model server and the user's model memory and TUI settings is rendered on a test home
- **THEN** every file under the test's LADO home, the agent's HOME and the temporary parent is as before, the agent's state folder is not made, no process was started, and the bundle holds the agent's role, config file, TUI config, skill links, command line and variables

### Requirement: Materializing a bundle writes what the launch wrote before

`materialize` SHALL make the agent's folder, remove the folders and files the bundle names, write its files with their modes, its empty folders and its links, and put LADO's local interpreter where the bundle lists the placeholder `${LADO}`, so that a materialized bundle leaves the same files with the same bytes and modes, the same links and folders and the same command line and variables as the launch before render and materialize existed.

#### Scenario: Claude Code's launch compared with the record
- **WHEN** Claude Code's launch of each recorded case is rendered and materialized on a test home
- **THEN** the files, links, command line and variables equal the record taken before the change, byte for byte once the test home's and the interpreter's paths are put in

#### Scenario: Codex's launch compared with the record
- **WHEN** Codex's and the fake Codex's launch of each recorded case is rendered and its files materialized on a test home
- **THEN** the files with their modes, links, folders, command line, variables, warnings and model equal the record taken before the change on `main`, byte for byte once the test home's and the interpreter's paths are put in

#### Scenario: OpenCode's and Kilo's launch compared with the record
- **WHEN** OpenCode's and Kilo's launch of each recorded case is rendered and its files materialized on a test home
- **THEN** the files with their modes, links and folders of the agent's config folder and of its state folder, the command line, variables, warnings and model equal the record taken before the change on `main`, byte for byte once the test home's, the interpreter's and the plugins' paths are put in

#### Scenario: A launch again without skills
- **WHEN** an agent launched with skills is launched again without any
- **THEN** its skills folder is gone, as before

#### Scenario: The placeholder in a hook command
- **WHEN** a bundle's JSON file holds a hook command that starts with `${LADO} ` and LADO's interpreter's path holds a space
- **THEN** the written command starts with the path quoted for the shell, as before

#### Scenario: The placeholder in a variable
- **WHEN** a bundle's variables hold `${LADO}`
- **THEN** materialize refuses the bundle, naming the variable, and writes nothing

#### Scenario: A kit's text keeps the placeholder's spelling
- **WHEN** a kit's MCP server has an argument or a variable that is `${LADO}` or starts with `${LADO} `
- **THEN** it is written as the kit gave it, and only the places the provider listed get the interpreter

#### Scenario: A listed place without the placeholder
- **WHEN** a bundle lists a place of the interpreter that holds no `${LADO}`
- **THEN** materialize refuses the bundle, naming the file and the place, and writes nothing

### Requirement: The CLI's config is settled at materialize

The edits of an agent CLI's own config that LADO makes before the agent's first hook (Claude Code's trust of the session's repository, its first run and the approval of an API key) SHALL be made by `materialize`, after the bundle's files are written and before the agent's window starts, never by `render`.

#### Scenario: Claude Code's trust recorded at materialize
- **WHEN** an agent of Claude Code is launched in a repository Claude Code does not trust
- **THEN** the trust is absent from Claude Code's config after render and present after materialize, before the agent's window starts, and the session's log says LADO recorded it, as before

### Requirement: A renderer without a bundle is refused

A provider whose `render` returns no bundle SHALL be refused by name before anything is written, since its spec names the interpreter's placeholder that nothing would put in.

#### Scenario: Render returns nothing
- **WHEN** the launch of an agent of a provider whose `render` returns `None` is prepared
- **THEN** it is refused with an error naming the provider, and nothing is written

### Requirement: Codex's place facts are taken at materialize

What only the place where a Codex agent runs can tell SHALL be taken by Codex's materialize, never by its render: the installed Codex's list of models for a model server's catalogue, whether Codex's sandbox starts there (with the config and command line changed as before when it cannot in LADO's container), and the trust hashes of LADO's hooks over their written commands.

#### Scenario: A Codex agent on a model server
- **WHEN** a Codex agent on a model server is rendered and then materialized
- **THEN** `codex debug models --bundled` runs only at materialize, in the agent's Codex home, and the written `models.json` and `config.toml` are those of the record

#### Scenario: LADO's hooks trusted over the real command
- **WHEN** a Codex agent is materialized with an interpreter whose path holds a space
- **THEN** each of LADO's hooks in `config.toml` has the trust hash of its written command, so Codex asks no review of them

#### Scenario: The sandbox cannot start in LADO's container
- **WHEN** a Codex agent not in the bypass mode is materialized on Linux in LADO's container and `codex sandbox -- true` fails
- **THEN** its `config.toml` has no permission profile, its command line has `--sandbox danger-full-access` before the notice, and the launch warns as before

### Requirement: Every provider renders its launch

Every provider SHALL implement `render`, and its agents SHALL be launched only through `render` and `materialize`; a provider class without `render` SHALL not be made, and a test SHALL name the providers that render.

#### Scenario: The providers that render named
- **WHEN** the registered providers are listed
- **THEN** Claude Code, Codex, OpenCode and Kilo are all of them and each renders, and the test fails when a provider is added or removed until its list is changed

#### Scenario: A provider without render
- **WHEN** a provider class that does not implement `render` is made
- **THEN** it fails with an error naming `render`

### Requirement: A variable can hold a written file's text

A bundle SHALL be able to name a variable whose value is the text of one of its files as written, the interpreter put in at that file's listed places; materialize SHALL refuse, writing nothing, such a variable that the bundle's variables also set or that names a file the bundle lacks.

#### Scenario: OpenCode's and Kilo's config in a variable
- **WHEN** a Kilo or OpenCode agent is materialized with an interpreter whose path holds a space
- **THEN** `KILO_CONFIG_CONTENT` or `OPENCODE_CONFIG_CONTENT` is byte for byte the written config file, whose hooks and LADO's MCP command hold the interpreter's path

#### Scenario: A variable naming a missing file
- **WHEN** a bundle names a variable for a file it does not hold, or for a variable its variables already set
- **THEN** materialize refuses the bundle, naming the variable, and writes nothing

### Requirement: OpenCode's and Kilo's remembered state is seeded at materialize

The copies of the user's model memory (without LADO's model servers) and TUI settings into the agent's own state folder, each only when that folder lacks it, SHALL be made by OpenCode's and Kilo's materialize, after the bundle's files are written, never by `render`; a user's file that cannot be read SHALL give the launch's warning as before.

#### Scenario: A first launch with the user's state
- **WHEN** an OpenCode or Kilo agent is rendered and then materialized for a user whose model memory names a LADO model server and who has TUI settings
- **THEN** after render the agent's state folder does not exist, and after materialize it holds the model memory without LADO's server and the TUI settings as they are, as before

#### Scenario: A launch again
- **WHEN** an agent whose state folder already holds its model memory and TUI settings is materialized again
- **THEN** neither file is changed, as before

#### Scenario: The user's model memory unreadable
- **WHEN** the user's model memory is not valid JSON and the agent has none yet
- **THEN** materialize warns that it cannot be read and the agent starts without it, as before
