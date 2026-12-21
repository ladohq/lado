# LAD-402 kit-mcp-tools-up-front: review report

Pull request #471 `hotfix/lad-402-kit-mcp-tools-up-front` → `main`. Scale: hotfix. Head
reviewed: `ecb928d6`. Claude Code 2.1.346 and later defer the tools of `--mcp-config`
servers behind its tool search unless a server is marked `alwaysLoad`; LADO marked only
its own server. `providers/claude.py` now marks every server of a Claude Code agent's
`--mcp-config` file `alwaysLoad` (the `timeout` stays LADO's alone), so a kit's tools reach
the model from the first turn. The repository's `.mcp.json` and Codex, Kilo and OpenCode
configs are unchanged. The Elicitation smoke now gives its form server as a kit's server.

## Rounds

1. Local, precision, over `origin/main...ecb928d6`: checked against the spec
   `kit-mcp-tools` and tasks.md (1.1-4.2 done, 4.3 left to the archive) and AGENTS.md's
   architecture (the change stays inside `providers/claude.py`, no second source of truth,
   no new kit.yaml field). No findings.
   External round 1 (Claude Code GitHub Action, read `claude.py`, `test_hook_waits.py`,
   `test_providers.py`, `agents.md`, CHANGELOG.md; not the openspec files, read locally):
   two minor remarks and one question.

External rounds used: 1 of 1. Result: converged; CI on `ecb928d6` green (39/39, `ci-ok`).

## Findings

- Declined, minor: a long dict comprehension line in `claude.py` (lint green, cosmetic);
  the last assert `s.get("alwaysLoad", True) is True` in `tests/test_providers.py` called
  redundant (harmless, and it catches `alwaysLoad: false`, which the other check does not).
- Refuted: the kit lead's window might not be named `supervisor`, so the smoke would type
  into the wrong one (`runtime.py`: `SUPERVISOR = "supervisor"` names the lead whatever its
  role; the smoke passed in CI on ubuntu and macOS).

## Checks

`make lint` green; `uv run pytest -n auto tests/test_providers.py` 421 passed. Red run: a
copy of HEAD with `claude.py` from `origin/main` gave 2 failed
(`test_claude_gets_skills_and_kit_mcp`,
`test_only_claude_code_loads_every_server_up_front_and_never_the_repository_s[claude]`), 5
passed. `openspec validate kit-mcp-tools-up-front --strict` valid; the trial archive 101
passed, 1 failed on the placeholder Purpose, replaced at archive (102 passed). PR CI 39/39
green, smoke of every provider on ubuntu and macOS.

## Residual risk

- CI runs the smoke only on the pinned Claude Code 2.1.295; on 2.1.346 the fix was checked
  by the developer by hand (passed with it, failed without).
- A kit's server that connects after the first turn has started stays behind the tool
  search: Claude Code's behaviour, documented in docs/design/agents.md.
- Every kit server now takes context up front (the trade-off taken in the design).
- `providers/` changed; live tests were not run.
