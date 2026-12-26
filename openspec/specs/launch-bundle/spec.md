# launch-bundle Specification

## Purpose
How an agent's launch is made: a provider renders it as a launch bundle (the files, links, command line and variables the agent needs, with LADO's interpreter as a placeholder) without writing anything, and one materialize writes the bundle where the agent runs and settles the agent CLI's own config there.

## Requirements

### Requirement: Rendering a launch changes nothing

A provider that renders its launch (Claude Code and the tests' fake providers) SHALL return the agent's whole launch as a bundle from `render` without writing, removing or linking any file or folder and without starting any process; it MAY read LADO's database.

#### Scenario: Claude Code's launch rendered
- **WHEN** Claude Code's launch of an agent with skills, read folders, a read-only role, the bypass mode and a model server with a key is rendered on a test home
- **THEN** every file under the test's LADO home, the agent's HOME and the temporary parent is as before, no process was started, and the bundle holds the agent's MCP config, settings, prompt, skill links, command line and variables

#### Scenario: Claude Code's global config untouched by render
- **WHEN** Claude Code's launch is rendered for a session's repository Claude Code does not trust yet
- **THEN** Claude Code's global config is not written, nor made when missing

### Requirement: Materializing a bundle writes what the launch wrote before

`materialize` SHALL make the agent's folder, remove the folders the bundle names, write its files and links and put LADO's local interpreter where the bundle has the placeholder `${LADO}`, so that a materialized bundle leaves the same files with the same bytes, the same links and the same command line and variables as the launch before render and materialize existed.

#### Scenario: Claude Code's launch compared with the record
- **WHEN** Claude Code's launch of each recorded case is rendered and materialized on a test home
- **THEN** the files, links, command line and variables equal the record taken before the change, byte for byte once the test home's and the interpreter's paths are put in

#### Scenario: A launch again without skills
- **WHEN** an agent launched with skills is launched again without any
- **THEN** its skills folder is gone, as before

#### Scenario: The placeholder in a hook command
- **WHEN** a bundle's JSON file holds a hook command that starts with `${LADO} ` and LADO's interpreter's path holds a space
- **THEN** the written command starts with the path quoted for the shell, as before

#### Scenario: The placeholder in a variable
- **WHEN** a bundle's variables hold `${LADO}`
- **THEN** materialize refuses the bundle, naming the variable, and writes nothing

### Requirement: The CLI's config is settled at materialize

The edits of an agent CLI's own config that LADO makes before the agent's first hook (Claude Code's trust of the session's repository, its first run and the approval of an API key) SHALL be made by `materialize`, after the bundle's files are written and before the agent's window starts, never by `render`.

#### Scenario: Claude Code's trust recorded at materialize
- **WHEN** an agent of Claude Code is launched in a repository Claude Code does not trust
- **THEN** the trust is absent from Claude Code's config after render and present after materialize, before the agent's window starts, and the session's log says LADO recorded it, as before

### Requirement: Providers that do not render keep their launch

A provider that does not render its launch yet (Codex, OpenCode and Kilo) SHALL be launched through the same entry as one that renders: its `launch_command` writes its files as before, and `materialize` only settles its CLI's config; a test SHALL name exactly the providers that render.

#### Scenario: A Codex agent launched
- **WHEN** an agent of Codex, OpenCode or Kilo is started or spawned
- **THEN** its config files, command line and variables are those of its `launch_command`, as before, and its CLI's config is settled before its window starts, as before

#### Scenario: A provider starts to render
- **WHEN** a provider starts or stops implementing `render`
- **THEN** the test that names the rendering providers fails until its list is changed
