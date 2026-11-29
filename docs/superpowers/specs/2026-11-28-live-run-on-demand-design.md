# Live runs on demand: design

Task: LAD-323. Change: `openspec/changes/live-run-on-demand/` (its proposal, delta and
`design.md` with decisions D1–D15). This document puts them together for a reader new to
the work: what is built, why so, what it is tested by, and what the human does once.

## 1. The problem

The live tests are the only tests that run a real CLI on a real model through LADO's
whole path: its hooks, `lado mcp`, LADO's tools, the agent's environment. Today they run
only in `live.yml`, on `main`, weekly or by hand. The key's environment `live` admits no
pull request. A change of that path therefore merges with only the smoke (real CLIs, no
model) behind it.

A local run is possible but costly to get right:

- five variables must be set;
- Claude Code must go through OpenRouter, while the maintainers want their subscription;
- the cost is nowhere;
- a secret can end up in the evidence a failed test keeps in the shared `/tmp`.

Root cause of the leftover (a) of the smoke's review: `tests/real_clis.py` removes a
person's logins by a fixed list of five names. Kilo and OpenCode find a login in any
variable a model provider of theirs reads (`OPENROUTER_API_KEY`, `GROQ_API_KEY`, …), so
the list lags behind them. In LADO's container `OPENROUTER_API_KEY` is set, and two smoke
tests fail there.

Root cause of (b): `RUN_MCP` was added to the Anthropic fake and later to the chat
completions fake, and the shared sentence in the docs was written for all three fakes.

## 2. What is built

```
make test-live-local                   # all four CLIs, one after another
make test-live-local PROVIDER=codex    # one
```

`scripts/live_run.py`, per provider:

1. Takes its secret. Claude Code: the token file `~/.config/lado-live/claude-oauth-token`
   (mode 600, or refused). The others: `OPENROUTER_API_KEY`.
2. Reads the OpenRouter key's usage, for the three OpenRouter CLIs.
3. Runs `pytest -m live -k <provider>` as a CI cell does, with an environment of its own:
   - Claude Code: `LADO_LIVE_CLAUDE_OAUTH_TOKEN` and `LADO_LIVE_CLAUDE_MODEL=claude-haiku-5-5`;
   - the others: `LADO_LIVE_ENDPOINT`, `LADO_LIVE_API_KEY`, `LADO_LIVE_MODEL` (from `live.yml`)
     and `LADO_LIVE_IMAGE=1`;
   - in both cases a private `TMPDIR`.
4. Reads the usage again. The cost is the difference.
5. Redacts both secrets in everything it wrote, then prints one line.

At the end it prints a report and writes it to `<out>/report.md`, next to the logs and
the evidence:

```
provider  result         time   cost (OpenRouter)
claude    passed 6       3:12   subscription
codex     passed 6       2:05   ≈ $0.019
kilo      passed 5       2:40   ≈ $0.043
opencode  passed 5       2:31   ≈ $0.027
total     4 of 4 green  10:28   ≈ $0.089   (key: $4.91 left of its limit)
The cost is the key's usage before and after: anything else it spent meanwhile is in it.
Logs and evidence: /tmp/lado-1000/.../lado-live-run-x1y2/
```

(The numbers are an example, not a measurement.) Exit 0 only when every provider passed
with no skip.

Inside the tests (`tests/live_models.py`), Claude Code's setup gains a subscription mode.
When `LADO_LIVE_CLAUDE_OAUTH_TOKEN` is set, the CLI gets it as `CLAUDE_CODE_OAUTH_TOKEN`,
with no base URL. The model check reads the transcripts as before and accepts the dated id
the API answers with. Every live and smoke test clears credential-like variables by a rule
before its setup (D7). After each live test a check fails when either secret is in any file
of the test's LADO home or CLI homes (D11).

## 3. Options and their long-term cost

| Question | Taken | Not taken, and why |
|---|---|---|
| Where the command lives | its own script, reusing `smoke_ci.py`'s redaction and pass rule | a `smoke_ci.py` subcommand: two jobs in one script; `make test-live` reading the files: a hidden fallback in the generic target |
| (a) what a CLI sees | a rule over names, plus the setup's own variables | a longer list: lags again; an allow-list: breaks on each machine's proxies and certificates |
| The cost | the key's usage before and after | per-request usage: the CLIs do not hand it out; OpenRouter's per-generation lookup needs ids the CLIs hide |
| The Claude model | `claude-haiku-5-5` on the subscription | Sonnet or Opus: more of the shared limit for the same proof |
| (b) | the docs follow the code | a `RUN_MCP` branch in `Responses`: no test would use it |

## 4. Against the roadmap and the design principles

- **Neutral core.** Nothing under `src/` changes. All four CLIs run, by the same command and
  report; only the secret differs per provider.
- **One source of truth.** The OpenRouter models come from `live.yml`'s matrix. The redaction
  and the pass rule are `smoke_ci.py`'s. The secrets check is one helper for every file.
- **No silent drops.** A missing token, a too-wide file mode, a missing key, a skip, a CLI off
  its pin and an unread cost are each named in the report. None passes quietly.
- **Explicit lookup.** The tests take the subscription only from their own variable, never
  from a `CLAUDE_CODE_OAUTH_TOKEN` or a login found on the machine.
- **Only what is used.** No `RUN_MCP` for Codex. No CI change.
- **Roadmap.** The coming steps that change how LADO talks to a CLI each get this run before
  their merge.

## 5. Requirements and their tests

| Requirement (delta) | Layer | Tests |
|---|---|---|
| Every provider's live tests run only on a remote endpoint (modified) | unit | `tests/test_live_models.py`: the subscription setup's variables; endpoint and token both set → a problem; a token without a model → a problem; the machine's `CLAUDE_CODE_OAUTH_TOKEN` alone → the endpoint problem. Live: the run itself; the model check's dated id in `tests/test_live_models.py`'s helper test |
| One command runs the live tests on demand | unit | `tests/test_live_run.py`: the pytest command and environment per provider; green only with a pass and no skip; no token file / mode 644 / no key → red with the reason, others still run; the models from `live.yml` (compared with a YAML parse of the file); the cost from a fake key endpoint, its lag, its failure; the report's table and exit status; an unknown provider |
| The live run's secrets reach only the tests | unit + live | `tests/test_live_run.py`: secrets whole and torn in pytest's output and evidence → `<redacted>` everywhere, seen red first with the redaction switched off; `OPENROUTER_API_KEY` absent from pytest's environment. `tests/test_real_clis.py`: `files_holding`. Live: the after-test check over every file of the test's homes |
| A real CLI gets only the credentials its test gives it | unit + smoke | `tests/test_real_clis.py`: `clear_credentials` removes `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `GH_TOKEN`, `CLAUDE_CODE_SESSION_ID` and the like, and keeps `PATH`, `HOME`, `LANG`, `SSL_CERT_FILE`, `HTTPS_PROXY`, `CODEX_HOME`, `CLAUDE_CONFIG_DIR`. Smoke: `test_each_clis_login_is_read_from_its_own_command[kilo|opencode]` with `OPENROUTER_API_KEY` set, red before the fix, green after |

End to end: `make test-live-local` for all four CLIs from LADO's container on the pull
request's head. Its report goes in the build report and the pull request. Regression:
`make lint`, `make test`, the smoke test files changed, and CI's smoke.

## 6. The human's one-time setup

From the folder that holds LADO's `compose.yaml`:

```
docker compose exec -it lado claude setup-token
#   opens a sign-in link; when it is done it prints a token (sk-ant-oat01-…): copy it
docker compose exec -it lado sh -c 'umask 077; mkdir -p ~/.config/lado-live; cat > ~/.config/lado-live/claude-oauth-token'
#   paste the token, press Enter, then Ctrl-D
docker compose exec lado ls -l .config/lado-live
#   expected: -rw------- … claude-oauth-token
```

The token is valid for a year. To revoke it, the human signs out of it in their Claude
account, and deletes the file. LADO without Docker: the same two commands without
`docker compose exec -it lado`.

## 7. Version and changelog

Only tests, scripts and docs change; nothing a user of LADO sees. No CHANGELOG line and no
version bump: it goes out with the next release as it is.

## 8. Left out and not proved

- Live runs on pull requests in CI (the secrets policy, the human's call).
- A cost exact per request; the run's cost includes other spending on the key at the time.
- `live.yml`'s Claude cell stays on OpenRouter. The subscription mode is local only.
- A real token's yearly expiry is not tested: a failed Claude test shows it.
