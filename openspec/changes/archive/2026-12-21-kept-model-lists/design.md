## Context

Every caller of a CLI's list of models (`Provider.model_list`) reads it anew today, except the
launch window, which keeps it 60 s in `server/launch.py`. `list_models` reads every installed
CLI's list one after another (`runtime._listing` keeps a list only for one call). In server
mode, LADO's default since 0.52.0, every agent tool and the launch window run in the one
long-lived `lado server` process, which serves every session of a `LADO_HOME`; in `inprocess`
mode the supervisor's tools run in its own `lado mcp`. The proposal has the symptom, the cause
and the options; this file the decisions of option C.

## Decisions

### D1. One store of kept lists, in the process, in a core module

`src/lado/model_lists.py` keeps the lists of the process: `read(provider, env, fresh=False) ->
ModelList`, `forget()` (for tests, as `server_launch.forget_model_lists` today). Every caller
that reads a list for a check or an answer goes through it: `runtime._listing` (so
`list_models`, `spawn_worker`'s and a start's or resume's model check), `server/launch.
model_list` (the launch window and Settings → Agent CLIs' picker, through
`server/model_entries`). The launch window's dictionary, its lock and `MODEL_LIST_KEPT` go;
`forget_model_lists` becomes `model_lists.forget` (or calls it). `lado doctor` keeps calling
`provider.model_list` itself: it checks the CLI, so it reads every time.

Why in the process and not on disk: in server mode the process is long-lived and shared by
all sessions, which is where the calls are; a file would outlive CLI and LADO updates and hold
a project's environment's lists on disk (proposal, option D).

### D2. The key: the CLI and the environment it is read with

A list is kept under `(provider.name, digest)`, the digest a SHA-256 of the sorted items of the
environment the list command gets (`env(provider)`). Two sessions whose agents get the same
environment share a list; another project's layers (a different `PATH`, `HOME`, `XDG_*`, a
provider key) get their own. The digest is held in memory only, never logged: the environment
may hold secrets.

### D3. What a kept list rests on: a stat fingerprint, no CLI run

With each list the store keeps a fingerprint taken just before the read, and gives the list
only while a new fingerprint is the same. The fingerprint is a tuple of, for each path, `(path,
st_ino, st_size, st_mtime_ns, st_ctime_ns)` or `(path, None)` for a missing one:

- the CLI's program: `shutil.which(provider.command, path=env["PATH"])`, resolved
  (`os.path.realpath`), so an update that replaces the file or the link's target shows;
  `st_ctime_ns` and `st_ino` matter because npm installs files with a fixed mtime;
- each path of `provider.model_list_sources(env)`.

`Provider.model_list_sources(env) -> tuple[Path, ...]`, base `()`. A folder in it shows a
file added or removed in it (its own times change), a file its edits. Per provider (the
developer confirms the paths on the installed versions, e.g. `opencode debug paths`, `kilo
debug paths`, and writes the versions in the comment, as `model_list` does):

- OpenCode and Kilo (`opencode_family.py`, the folder name per CLI): the config folder
  (`$XDG_CONFIG_HOME/<cli>`, else `~/.config/<cli>`) and its config files, the data folder's
  `auth.json` (`$XDG_DATA_HOME/<cli>`, else `~/.local/share/<cli>`), the cache folder's list
  file the CLI reads its catalogue from (`~/.cache/<cli>`, e.g. `models.json`), and a config
  file an environment variable names (`OPENCODE_CONFIG` and Kilo's own), when set;
- Codex: `_codex_home(env)`'s `config.toml`, `auth.json` and `models_cache.json`;
- Claude Code: none (its answer is its fixed aliases; the program's fingerprint suffices).

Taking the fingerprint is a few `stat` calls, well under a millisecond; it runs at every call.

### D4. A time limit for what no file shows

A kept list is read again 10 minutes after its read (`model_lists.KEPT = 600`, monotonic
clock), whatever the fingerprint: a CLI's gateway can add a model with no local file
changing (Kilo refreshes its gateway's list inside `kilo models`). 10 minutes: a supervisor's
calls within one task are answered at once, and a new gateway model shows within that time,
or at once when named (D6). The launch window's 60 s becomes the same 10 minutes; its Read
again (`fresh`) stays.

### D5. Only a list that was read is kept

A `ModelList` with `models is None` and not `fixed` (the command failed, timed out, printed
nothing readable, is not on `PATH`) is not kept and does not replace a kept list's entry: the
entry is dropped, so the next call reads again and the caller gets this read's reason, never
an older list. A `fixed` answer (Claude Code's aliases, a Codex of another model provider) is
kept: reading again cannot change it while the fingerprint holds. This keeps the session-model
rule "The server reads again a list of models it could not read" as it is.

### D6. No refusal on a kept list

`read` tells whether it gave a kept list (e.g. the `Listing` callable gets a `fresh` path, or
the store returns `(list, kept)`; the developer picks the shape). Where a check would refuse a
name, or choose another CLI for it, because the list lacks it, the caller asks for that list
`fresh=True` first and decides on the new list:

- `model_settings.check_start` (a session's start and resume, a worker's start): a verdict
  `REFUSED` on a built-in name of a kept list is redone on a fresh one;
- `model_settings.worker_start` / the choice of a CLI for a name (`has(other)`, "in no agent
  CLI's list"): a name none of the kept lists has makes the lists that lacked it fresh before
  the refusal or the choice; a name the session's CLI's kept list has needs no read;
- `model_settings.session_row` likewise, for a name given to a start.

The launch window's checks while the human types (`model_entries.model_choices`,
`check_session_model`) do not read again on a miss: each keystroke would run the CLI; the
start itself checks again (above), and Read again is there.

### D7. Reads at once, one read per key

`runtime.list_models` reads the lists of the chosen CLIs at the same time (a thread per CLI
that has no kept list, e.g. `ThreadPoolExecutor`), then builds the answer in its order
(`model_settings.cli_models`, the session's CLI first) as today. The store reads one key once
at a time: a second caller of the same key waits for the read in flight and takes its result
(a per-key lock or a future), so `list_models` and a `spawn_worker` at once run `kilo models`
once. A read in flight holds no lock of another key. The env functions and `acting_for`
(docs/design/agent-api.md, "list_models in the server") are a context variable: each thread
resolves the CLI's environment before it starts (pass `env(provider)` in, or copy the
context with `contextvars.copy_context().run`), so the thread reads in the session's
environment, never the server's.

### D8. No new field, parameter or schema

`list_models`' answer and parameters stay as they are (worker-model). No `refresh` parameter
(proposal, Out of scope), no "kept since" field: an agent acts the same on either. Version:
patch; CHANGELOG.md under `## 0.52.0 (unreleased)`, Fixed.

## Risks

- A provider's sources miss a file its list depends on (a new CLI version reads another): the
  list stays up to 10 minutes old, and a name missing from it is read anew before any
  refusal (D6). The comment of each `model_list_sources` names the versions checked.
- `kilo models` refreshes its gateway list on every call; keeping it 10 minutes means fewer
  network calls, not more.
- Tests that change a fake provider's list between calls of one process: the key's
  environment digest changes with `FAKE_AGENT_MODELS`, and unit tests forget the store between
  tests (an autouse fixture in `tests/conftest.py`).
