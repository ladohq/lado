# cli-model-lists Specification

## Purpose
LADO keeps each agent CLI's list of models between calls, so that list_models and a model check answer at once, while a list that may no longer hold is read again and no refusal rests on a kept list.

## Requirements

### Requirement: A CLI's list of models is kept until what it rests on changes

LADO SHALL keep an agent CLI's list of models once read and give it to `list_models`, a model check and the launch window without running the CLI's list command again, until the CLI's program or a file of its settings or logins changes, 10 minutes pass since the read, or the launch window's Read again reads it anew. A list SHALL be kept per CLI and per environment it was read with.

#### Scenario: A second call
- **WHEN** the supervisor calls `list_models` twice, a minute apart, and nothing changed
- **THEN** the second call runs no CLI's list command and gives the same lists

#### Scenario: A CLI updated
- **WHEN** Kilo CLI is updated between two calls of `list_models`
- **THEN** the second call runs `kilo models` again, and OpenCode's list stays kept

#### Scenario: A login added
- **WHEN** the human logs OpenCode in to another provider between two calls
- **THEN** the second call runs `opencode models` again and shows the new provider's models

#### Scenario: Ten minutes
- **WHEN** 10 minutes have passed since OpenCode's list was read
- **THEN** the next call reads it again

#### Scenario: Another project's environment
- **WHEN** the supervisors of two sessions whose agents get different environments call `list_models`
- **THEN** each list is read in its session's environment and kept apart

#### Scenario: Read again in the launch window
- **WHEN** the human presses Read again under the Model field
- **THEN** the CLI's list is read now, and the next `list_models` gives that list

### Requirement: A list that could not be read is never kept

A list command that failed, ran over its time or printed nothing LADO can read SHALL NOT be kept: the next call SHALL read it again and show the reason of its own read. A kept list SHALL NOT stand in for a read that failed.

#### Scenario: A failed read, then a good one
- **WHEN** `kilo models` fails at one call of `list_models` and answers at the next
- **THEN** the first call gives Kilo CLI's `note` with the failure, and the second gives its list

#### Scenario: A failed read after a kept list
- **WHEN** Kilo CLI's kept list is past its 10 minutes and the new read fails
- **THEN** `list_models` gives the failure in Kilo CLI's `note` and no models, not the old list

### Requirement: No refusal rests on a kept list

Before a session's start or resume refuses a model, and before `spawn_worker` refuses a name or picks another CLI for it, because a kept list lacks the name, LADO SHALL read that list anew and decide on it. The launch window's checks while the human types SHALL use the kept list.

#### Scenario: A model new on the gateway
- **WHEN** OpenCode's gateway added `opencode/new-model` after its list was kept, and the supervisor calls `spawn_worker(model="opencode/new-model")`
- **THEN** OpenCode's list is read anew and the worker starts on `opencode/new-model`

#### Scenario: A name no list has
- **WHEN** the supervisor calls `spawn_worker(model="gpt-9")` with every list kept and no CLI has it
- **THEN** the lists lacking it are read anew, and the call fails as before with `gpt-9 is in no agent CLI's list of models; list_models shows them`

#### Scenario: A resume of a model just added
- **WHEN** a session resumes on a model its CLI's kept list lacks and the CLI's list now has
- **THEN** the session resumes on it with no refusal

### Requirement: list_models reads the lists it lacks at once

`list_models` SHALL read the lists it does not keep at the same time, so that a call with no list kept waits for the slowest CLI, not for the sum of them. Two calls that need the same list at once SHALL run its command once.

#### Scenario: Nothing kept
- **WHEN** nothing is kept, Kilo CLI's list takes 5 s and OpenCode's 2.6 s
- **THEN** `list_models` answers in about 5 s, not 7.6 s

#### Scenario: Two calls at once
- **WHEN** `list_models` and `spawn_worker(model="kilo/x")` of two sessions with the same environment need Kilo CLI's list at the same moment
- **THEN** `kilo models` runs once and both get its list
