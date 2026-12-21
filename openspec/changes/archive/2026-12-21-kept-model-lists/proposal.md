Task: LAD-399

## Why

Symptom: on the Linux check machine (lado-check, Kilo 7.8.40 and OpenCode 1.19.6) the
supervisor's `list_models` took 7.9 s (median, server and inprocess mode alike), against the
5 s threshold of the server mode's measurements (LAD-397, docs/design/agent-api.md): Kilo's
own list 5.2 s plus OpenCode's 2.6 s. In LADO's container it took 2.3 s, on a Mac with Claude
Code about 3 s.

Cause: `runtime.list_models` builds a fresh `runtime._listing` on every call, and it runs
each installed CLI's list command (`kilo models`, `opencode models`, `codex debug models
--bundled`) one after another, in the calling process, every time. Nothing is kept between
calls. `spawn_worker(model=...)` and a session's start or resume read the same lists the
same way (Kilo's 1.6 s on each `spawn_worker` in the container). The launch window alone
keeps a list, 60 s, in its own dictionary of `server/launch.py` (`MODEL_LIST_KEPT`), which
`list_models` does not use.

Reading the CLIs at the same time alone leaves the slowest one, Kilo's 5.2 s: still over the
threshold. The lists have to be kept between calls.

Options weighed (long-term cost):

- A: read the CLIs in parallel only. Rejected as the whole fix: 5.2 s on lado-check, and
  every call still runs every CLI; it stays as a part of the taken option, for a call with
  nothing kept.
- B: keep each list for a fixed time only (as the launch window's 60 s). Rejected alone: a
  short time is slow again on the next task, a long one shows a list that no longer holds
  after the human updates a CLI or logs in to a new provider, the checklist's "the list is
  read again when the CLI's version or its model settings change" (LAD-397) fails.
- C (taken): one store of kept lists in the core, for every caller (list_models,
  spawn_worker's and a start's model check, the launch window). A kept list is given while
  nothing it rests on changed: the CLI's program and the files of its settings and logins,
  which each provider names and LADO only looks at (no CLI runs for that); a time limit for
  what no local file shows (a new model on a CLI's gateway); the launch window's Read again.
  A list that could not be read is never kept, and no refusal rests on a kept list: a name
  missing from it reads the list anew before LADO refuses. The lists of a call with nothing
  kept are read at the same time. Cost: each provider names the files its list depends on,
  and a new CLI version that reads another file needs that line updated (a missed file
  delays a new list by at most the time limit, never refuses a model).
- D: keep the lists on disk in `LADO_HOME`, shared by every process. Rejected: the server,
  LADO's default mode, is one long-lived process for every session already; a file outlives
  CLI updates and LADO's own, and would hold the lists of a project's environment on disk.

Held against the design principles: neutral core (the store and its rules know no CLI; each
provider names its own files through one method, and all four providers have it: Claude
Code's and a Codex of another model provider give a fixed answer); one source of truth (the
launch window's own dictionary goes, one store serves all); no silent drops (a failed read
shows its reason at every call as today, and a missing name is checked against a list read
now); only what is used (no new tool parameter or field). ROADMAP: the agents' environment
leaving `LADO_HOME` (M2b) keeps the store in the server, where the tools already run.

## What Changes

- A new core module `model_lists.py`: the process's kept lists of models, keyed by the CLI
  and the environment it is read with; `read(provider, env, fresh=False)`; the rules of
  keeping (design.md).
- `Provider.model_list_sources(env)`: the files and folders a CLI's list depends on, by
  provider; base none.
- `runtime._listing`, `runtime.list_models` and `server/launch.model_list` take the lists
  from the store; `list_models` reads the lists it lacks at the same time; the launch
  window's `MODEL_LIST_KEPT` and its dictionary go.
- A model check that would refuse a name (or pick another CLI for it) on a kept list reads
  that list anew first: a session's start and resume, `spawn_worker(model=...)`.
- Docs: docs/design/modules.md, docs/design/agent-api.md (list_models in the server; the
  measurement table's line), AGENTS.md (the module's line), CHANGELOG.md (Fixed).

What the user sees: the supervisor's `list_models` answers at once after its first call
(the first one waits for the slowest CLI, not for all of them in turn), and so does a
worker's start on a model. Updating a CLI, logging in or changing its settings shows the new
list at the next call; a new model of a CLI's gateway shows within 10 minutes, or at once
when named. A list that cannot be read still says so at every call.

## Scope

- `src/lado/model_lists.py` (new), `src/lado/providers/base.py`, `claude.py`, `codex.py`,
  `opencode_family.py` (and `kilo.py`, `opencode.py` if their paths differ),
  `src/lado/runtime.py`, `src/lado/model_settings.py`, `src/lado/server/launch.py`,
  `src/lado/server/model_entries.py`.
- Tests: unit (`tests/test_model_lists.py` new, `tests/test_runtime.py`,
  `tests/test_server_launch.py`, `tests/test_providers.py`), integration
  (`tests/integration/test_worker_model.py`, the fake provider).
- Docs: as above.

## Out of scope

- Reading the lists ahead, at a session's start: it would run every installed CLI's list
  command, Kilo's over the network, at every start, for a call that may never come; the
  first call's wait is the slowest CLI's alone.
- A `refresh` parameter of `list_models`: an agent needs none, as a name missing from a kept
  list is read anew, and the time limit covers the rest; a tool parameter once published
  stays.
- Lists kept on disk or shared between processes (option D). In `inprocess` mode each
  `lado mcp` keeps its own; a CLI command (`lado start`) reads at its start as today.
- `lado doctor`: it checks the CLI, so it reads its list anew every time, as today.
- The list command's own time limit (`MODEL_LIST_TIMEOUT`, 15 s): unchanged.
- The CPU of the server at rest (LAD-400) and the other findings of LAD-397.

## Impact

- Version: patch (a fix; no CLI, MCP tool, kit field or schema change).
- Providers: every provider gets `model_list_sources`; no launch changes.
- Live tests: not needed; the store sits above the providers and runs with the fake agent
  end to end. The supervisor repeats the LAD-397 checklist's step 4 on lado-check after
  the merge (median under 5 s; the list read again after a CLI's update and a change of its
  settings).
- Specs: a new capability `cli-model-lists`; the launch window's existing rule
  (session-model, "The server reads again a list of models it could not read") holds as it
  is.
