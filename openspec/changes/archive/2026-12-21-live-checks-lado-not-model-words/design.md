## Context

Two causes keep `live.yml` red (proposal, Why). Both are in the live tests, not in LADO:
a Claude Code skip wider than its reason, and replies checked as the model's exact first
words. The pass rule of a cell (`smoke_ci.passed`: pytest exit 0, a pass, no skip) is right
and stays.

## Decisions

### D1. Narrow the Claude Code skip to the subscription, as a strict expected failure

In the spawn and start_session tests in `server` mode, the unconditional
`if live_provider == "claude": pytest.skip(...)` becomes, for `live_provider == "claude"
and live_models.subscription()` only, `request.applymarker(pytest.mark.xfail(strict=True,
reason=...))`, applied at the top of the test before any session starts. On the endpoint
(OpenRouter, `live.yml`) Claude Code runs both tests as the other CLIs do.

Why an expected failure and not a skip there: the test still runs, so a pass (the defect
fixed) fails the run (`strict`), and pytest's summary says `xfailed`, not `skipped`, so the
pass rule needs no list of allowed skips (one source of truth). Why `applymarker` and not a
`pytest.xfail()` call: the call ends the test at once without running it, which is a skip
under another name.

Fact behind it, checked by hand on Claude Code 2.1.295 (the pin) with a stdio MCP server
that wrote out its environment's variable names: with `CLAUDE_CODE_OAUTH_TOKEN` set, the
server's environment lacked it; with `ANTHROPIC_AUTH_TOKEN` set, it had it. The
supervisor's `lado mcp` is such a server, so only on the subscription has it no login to
give a new Claude agent.

Neutral core: the mark names one provider on one setup of the tests only, in the tests;
nothing above `providers/` changes.

### D2. A reply is checked for the fact asked, among all the replies

The spawn test waits (240 s, as now) until some supervisor → human summary has `w1` as a
word (`re.search(r"\bw1\b", summary, re.IGNORECASE)`); the two finish tests until some
summary has a word starting `discar` (the result's values are `merged` and `discarded`, so
the start tells them apart and takes a misspelling). The failure message lists every
reply. The state checks stay exact and unchanged. A stray worker the model spawned before
reading the message is left alone: the session's stop ends it, and the checks name `w1`
only.

### D3. The proof runs live.yml's cells here, and live.yml on main after the merge

The environment `live` admits only `main` and `v*` (spec "The live key reaches only main
and tags"), so a dispatch on the pull request's branch gets no key and skips everything.
The developer runs `scripts/smoke_ci.py live <provider>` with live.yml's variables
(OpenRouter, `anthropic/claude-haiku-5.5`, `LADO_LIVE_IMAGE=1`): the same script, install
at the pin, tests and pass rule as a cell; and `make test-live-local PROVIDER=claude` for
the subscription's expected failures. After the merge the integrator dispatches `live.yml`
on `main`, which the release candidate needs anyway.

### D4. Test layers

- The pass rule with `xfailed`: unit, `tests/test_smoke_ci.py` (pure string logic).
- The changed live checks: the live layer itself (they are live tests; nothing lower can
  run a real model). Written and then run by tasks 3.x, never claimed from collection.
- No integration test: no LADO behaviour changes.

## Risks

- Claude Code on OpenRouter may still fail the two tests for another cause (the start of a
  new Claude agent by the server on OpenRouter was never run). Then the cause is in LADO or
  the harness, beyond this change: the developer stops and reports.
- A strict expected failure costs the subscription's time on `make test-live-local` (each
  waits up to its limits, about two minutes). Accepted: it is what keeps the mark honest.
