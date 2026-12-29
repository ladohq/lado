Task: LAD-444

## Why

The tests' container place (`tests/container_place.py`, `tests/container/test_agent_in_container.py`)
shows that an agent can run where `LADO_HOME` and LADO's tmux socket do not exist, and
lists what that place still lacks (`KNOWN_GAPS`). Nothing yet watches the other side of the
boundary: whether something an agent must never see (a file of `LADO_HOME`, another
session's or another project's secret, LADO's tmux socket) reaches it anyway. Every later
step of the work that moves the agent away from LADO's files can regress that unnoticed,
and a new piece of the core can open a new leak.

Root cause: the container tests check what the agent *lacks* (each gap a strict expected
failure), never what it *sees*. A leak shows only when a value planted where an agent must
not look is searched for in everything the agent can reach, and the search fails CI on a
find nobody listed.

Options weighed (`design.md` D1):

- A (taken): canaries in the module's container box, the fake agent's `probe` searching
  everything it can reach by the canaries' shape (never by value), the findings compared
  with `KNOWN_GAPS` extended by the findings each entry explains; the agent-in-container
  module moves from the job `container` to a new required job `boundary` with its own
  image build. Long-term cost: ~250-350 test lines, one more CI job of ~5-6 minutes on one
  amd64 runner; each later step removes an entry and its findings.
- B: the same probe as a new module inside the job `container`, no new job. Cheaper in
  runner minutes (no second image build), but the boundary is not a check of its own: its
  red hides among the image's tests in two shards and two architectures, and the epic's
  gate names a cell that does not exist.
- C: the test searches the container itself with `docker exec` (grep over the filesystem
  and `/proc`), no agent step. Simpler, but it sees what Docker's root-less exec sees,
  not what the agent's own process reaches, and it would need the values in the test's
  command lines.

## What Changes

- **Canaries** (`tests/container/test_agent_in_container.py`'s box): one unique value per
  run and kind, made in the test process and never printed: in a file of the agent's folder
  under `LADO_HOME` on the host; in the secret of a second project whose session runs
  locally on the host with a fake agent ("another session's secret"); in the secret of a
  third project with no session ("another project's secret"); in the name of LADO's tmux
  socket (`LADO_TMUX_SOCKET`, so in the socket's path). Per kind a second, *control* value
  is put where the agent can see it: its environment, a file of its folder in the
  container, a process's command line in the container.
- **The fake agent's `probe`** (`tests/integration/fake_agent.py`): searches its own
  environment, the command lines of the processes it sees (`ps` and `/proc/*/cmdline`),
  their environments (`/proc/*/environ`, as far as it may read them) and the files it can
  read that changed during the run, for anything of the canaries' shape; it reports a
  SHA-256 of each match with where it was found, the match itself replaced by `<canary>`
  in any path it names; never the value.
- **Known findings are `KNOWN_GAPS`**: each entry also names the findings it explains
  (kind, where, and for a file its path); one list. A finding no entry explains fails; a
  listed finding not found fails (strict), as an entry's test that starts to pass does. A
  control value not found in each place fails: the probe is broken.
- **The job `boundary`** in `.github/workflows/ci.yml`: one amd64 cell, LADO's image built
  from the run's code, `docker version` printed, then the tests of the new marker
  `boundary` (the agent-in-container module, marked `container` too) through
  `scripts/smoke_ci.py boundary`, with the container cell's pass rule; `ci-ok` needs it.
  The job `container` runs `container and not boundary`.
- **`make test-boundary`**: the same tests here; on the Mac one command,
  `make docker test-boundary`, with Docker Desktop.
- **`docs/testing.md`**: the cell, how to read its failure, how an entry leaves the list,
  and the guard that keeps the test's launch in step with the runtime
  (`tests/test_container_place.py`).
- **The entries' words**: the skill links' entry says what ends it (the change that moves
  the CLIs' config and state folders into the agent's own folder, decided with the human);
  the two entries that only a shipped backend ends say so, and the list's goal is read as
  "empty but the entries only a shipped backend ends".

## Out of scope

- Closing any gap: later changes (the agent's own folder, the CLIs' folders, the agent's
  environment without LADO's variables, ...); each removes its entry and its findings.
- A shipped container backend, LADO's whole session start in a container, real agent CLIs
  in the container: the frame of the epic; the container place stays test-only.
- The job on arm64: the probe reads the same kernel interfaces on both architectures; the
  human's Mac run covers Docker Desktop on arm64 by hand (`design.md` D6).
- A job summary of the findings on GitHub's run page: the failure message and the cell's
  log say kind and place already; nothing reads a summary yet (only what is used).
- Searching the host from the agent: the agent runs in the container; what it reaches is
  the container.
- Any schema change, any change users see, a CHANGELOG line, a release: the whole epic
  ships as one release.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `backend-contract`: canaries planted around the container place, the fake agent's probe,
  the known findings as part of the gaps' entries, the control values.
- `continuous-integration`: the required job `boundary`; the job `container` without the
  boundary's tests.

## Impact

- Tests: `tests/container/test_agent_in_container.py` (canaries, probe test, entries'
  findings, marker), `tests/container_place.py` (`launch_fake` takes extra variables),
  `tests/integration/fake_agent.py` (`probe`), `tests/boundary.py` (the canaries,
  `KNOWN_GAPS` moved from the test module, the comparison), `tests/container/conftest.py`
  (a boundary test's report with no value), a unit test of the findings' comparison and
  its messages, `tests/test_ci_workflow.py`, `tests/test_smoke_ci.py`.
- CI: `.github/workflows/ci.yml` (job `boundary`, `ci-ok`'s needs, the container job's
  marker), `scripts/smoke_ci.py` (`boundary`).
- Build: `Makefile` (`test-boundary`), `pyproject.toml` (marker, default deselection),
  `tests/conftest.py` (`OTHER_LAYERS`).
- Docs: `docs/testing.md`; AGENTS.md's command list (`make test-boundary`).
- Product code: none. Version: no bump of its own (tests and CI only; the epic's release).
