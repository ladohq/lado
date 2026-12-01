# LAD-343 smoke-opencode-plugin-package: review report

Pull request #392 `hotfix/lad-343-opencode-smoke-plugin-package` → `main`. Scale: hotfix,
review precision. Head reviewed: `3c07b2a4`. Since 2026-12-01 the OpenCode smoke cells were
red: OpenCode 1.18.35 installs `@opencode-ai/plugin` into its config folder before it draws
its TUI, and in a fresh home that install now takes about 60 s, mostly CPU after the
downloads. Each smoke test has a home of its own, three at a time per runner, so the
supervisor gave no sign within LADO's 45 s. A session-scoped fixture of
`tests/smoke/conftest.py` now installs the package of the installed OpenCode's version with
plain npm once per pytest worker and copies it into each OpenCode test's config folder; a
failed install fails the test with npm's output. `src/lado/providers/opencode.py` changed
only in a comment; the users' side is a P2 entry of `BACKLOG.md`.

## Rounds

1. Local, precision, the whole diff: the fixture is made once per worker, with its own
   home, XDG folders and npm cache, and the environment is restored before `pytest.fail`;
   the copy is made only for `opencode` (`copytree(symlinks=True)`); a failed or timed-out
   npm install fails the test with npm's output (AC-3); `PLUGIN_PACKAGE` of
   `providers/opencode.py` matches the copy's path, so the `NPM_SWITCHES` branch of a
   server's agent stays consistent. All four scenarios of the spec are covered, all tasks
   of `tasks.md` checked, nothing out of scope done; `hooks.py`, `mcp_server.py`,
   `mcp_stdio.py` untouched. No provider detail above `providers/`, no second source of
   truth (the version comes from `opencode --version`), no silent drop.

External 1, Claude Code GitHub Action (request 11:49:44Z, comment 7310204794; "Claude
finished" 11:50:32Z, comment 7310212219): no blockers; five minor notes, merged into F1-F4.
It read every risky file; the openspec files, which it did not read, were checked locally.

External rounds used: 1 of 1.

## Findings

- F1 (minor, declined): `opencode --version` runs with `check=True` and a timeout and
  surfaces a bare `CalledProcessError`/`TimeoutExpired` without OpenCode's stderr. The test
  still fails loudly at setup, and the spec names only npm's failure.
- F2 (refuted): extra output of `opencode --version` would break `npm install`; its output
  is exactly `1.18.35`, and other output would fail npm loudly.
- F3 (refuted): new sentences inside a paragraph of `docs/testing.md`; that layout was
  already on `main`.
- F4 (refuted): `node_modules` copied into every OpenCode test; a decision of the design
  (each test owns its home), measured cheap (a test takes 17 s).

Found on the way: nothing.

Metrics: 1 local round, 1 external, 0 substitute; 1 finding confirmed (minor, declined),
3 refuted; 0 findings in code changed by the developer's clean-up.

## Checks at `3c07b2a4`

- `make lint`: exit 0
- `openspec validate smoke-opencode-plugin-package --strict`: valid
- trial archive, then `openspec validate --specs --strict`: 99 passed, 0 failed
- `make test` (developer): 6502 passed, 14 skipped; CI's unit jobs green
- CI run 46639977973: all jobs pass, `smoke ubuntu-latest opencode` and
  `smoke macos-latest opencode` on their first attempt, `ci-ok` pass, `mergeStateStatus`
  CLEAN

## Not checked, residual risk

- The smoke was not run locally by the reviewer: it rests on CI and the developer's
  measurements (AC-2: about 60 s to the first sign without the copy, about 3 s with it).
- AC-2 and AC-3 were reproduced by the developer only; the probes are not committed.
- The users' side (the first OpenCode agent on a machine is `blocked` for about a minute)
  is not fixed, by the human's decision; it is a P2 entry of `BACKLOG.md`.
- The smoke no longer covers OpenCode's first start in a fresh home; only the live tests,
  outside `ci-ok`, do.
- The external reviewer is the same model family; its "nothing found" weighs accordingly.
