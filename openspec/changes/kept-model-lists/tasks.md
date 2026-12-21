## 1. The store (unit, red first)

- [ ] 1.1 `tests/test_model_lists.py` (new), a fake provider counting its `model_list` calls,
  `model_list_sources` pointing at files of `tmp_path`, an injected clock: a second `read`
  with nothing changed does not call the provider; a touched or replaced source file, a
  source folder with a file added, a replaced program on `PATH` (new inode, same mtime), and
  10 minutes passing each make the next `read` call it; another environment is another key;
  `fresh=True` reads and keeps the new list. Requirement "A CLI's list of models is kept
  until what it rests on changes". Check: red before 1.4, green after.
- [ ] 1.2 Same file: a read that fails (`models None`, not `fixed`) is not kept and drops the
  kept entry, so the next `read` calls the provider and a failure after an expired list gives
  the failure, not the old list; a `fixed` answer is kept. Requirement "A list that could not
  be read is never kept". Check: as 1.1.
- [ ] 1.3 Same file: two threads reading one key at once call the provider once and both get
  its list; a slow read of one key does not hold a read of another. Requirement
  "list_models reads the lists it lacks at once" (second scenario). Check: as 1.1.
- [ ] 1.4 `src/lado/model_lists.py` (design D1-D5, D7's per-key read): `read`, `forget`,
  `KEPT = 600`, the fingerprint; module docstring with the rules. `Provider.
  model_list_sources(env)` in `providers/base.py` (base `()`). Check: 1.1-1.3 green.

## 2. The providers' sources (unit)

- [ ] 2.1 `opencode_family.py` (and `kilo.py` / `opencode.py` where they differ), `codex.py`:
  `model_list_sources` per design D3, the paths confirmed on the installed CLIs (`<cli> debug
  paths`, `codex` docs or source) and the versions named in the comment; `claude.py` none.
  `tests/test_providers.py`: each provider's sources for a given `HOME`/`XDG_*`/`CODEX_HOME`
  environment. Check: tests green; the versions checked in the build report.

## 3. The callers

- [ ] 3.1 `runtime._listing` takes lists from the store; `runtime.list_models` reads the
  lists it lacks at the same time in the session's environment (design D7, `acting_for`).
  `tests/test_runtime.py`: two `list_models` calls read each CLI once; with two slow fake
  providers (e.g. 0.5 s each) a call with nothing kept takes about the slowest one, not the
  sum. Requirement "list_models reads the lists it lacks at once" (first scenario). Check:
  red first, then green.
- [ ] 3.2 `server/launch.model_list` uses the store; `MODEL_LIST_KEPT`, `_model_lists` and its
  lock go, `forget_model_lists` forgets the store; `server/model_entries` unchanged otherwise.
  `tests/test_server_launch.py`, `tests/test_server_model_settings.py`: the existing tests of
  the kept list and of Read again pass (60 s expectations become the store's rule); an autouse
  fixture in `tests/conftest.py` forgets the store between tests. Check: green.
- [ ] 3.3 No refusal on a kept list (design D6): `model_settings.check_start`, `session_row`
  and the choice of a worker's CLI read a list anew before refusing a name, or choosing
  another CLI for it, that a kept list lacks; the launch window's typing checks do not.
  `tests/test_model_settings.py` / `tests/test_runtime.py`: a name added to a fake list after
  it was kept starts a worker and resumes a session; a name no list has reads the kept lists
  once anew and fails with the same text as today; a typed check in the launch window does
  not read again. Requirement "No refusal rests on a kept list". Check: red first, then green.

## 4. End to end (integration)

- [ ] 4.1 `tests/integration/test_worker_model.py` with the fake provider recording each
  read of its list (e.g. a line to a file under the test's folder): two `list_models` calls
  of the supervisor through the server read the fake CLI's list once; a changed source file
  makes the next call read it; a `spawn_worker(model=...)` of a name added to the list after
  it was kept starts the worker. Check: `uv run pytest -m integration -n auto
  tests/integration/test_worker_model.py` green.

## 5. Docs and the regression run

- [ ] 5.1 docs/design/modules.md (`model_lists.py`, `Provider.model_list_sources`,
  `server/launch.model_list`), docs/design/agent-api.md ("list_models in the server": the
  kept lists and their rules; the measurements paragraph keeps the old numbers and says the
  lists are kept since this change), AGENTS.md's layout line for `model_lists.py`,
  CHANGELOG.md under `## 0.52.0 (unreleased)`, Fixed: the supervisor's list of models
  answers at once after its first call, the first waits for the slowest CLI only, and a CLI
  update, login or settings change shows at the next call. Check: read against the code;
  `tests/test_agents_md.py` green.
- [ ] 5.2 The regression run: `make lint`, `make test`, the integration file of 4.1,
  `openspec validate kept-model-lists --strict` and the trial archive (settings, Checks),
  its copy's placeholder Purpose replaced as in 5.3. Check: the numbers in the build report.
- [ ] 5.3 At archive (integrator): the `## Purpose` of the new
  `openspec/specs/cli-model-lists/spec.md` replaces the placeholder `openspec archive`
  writes: `LADO keeps each agent CLI's list of models between calls, so that list_models and
  a model check answer at once, while a list that may no longer hold is read again and no
  refusal rests on a kept list.` Check: `openspec validate --specs --strict` passes.
