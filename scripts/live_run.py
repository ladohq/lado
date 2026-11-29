"""LADO's live tests run here, one CLI after another, with the cost of each (`make
test-live-local`, docs/testing.md "A live run here before a merge").

    python scripts/live_run.py [<provider>...] [--out DIR]

With no provider it runs claude, codex, kilo and opencode. Each provider's tests are one
pytest run, a live.yml cell's (`smoke_ci.py live`) with `--durations=0`, ended after
LIVE_LIMIT seconds:

- Claude Code on the human's subscription: the token in TOKEN_FILE (mode 600, made by
  `claude setup-token`) as LADO_LIVE_CLAUDE_OAUTH_TOKEN, on CLAUDE_MODEL;
- Codex, Kilo and OpenCode on OpenRouter: `$OPENROUTER_API_KEY` as LADO_LIVE_API_KEY, each on
  its model of live.yml's matrix.

Each pytest gets this process's environment without OPENROUTER_API_KEY,
CLAUDE_CODE_OAUTH_TOKEN or any LADO_LIVE_* of the shell, and a TMPDIR of the run's own, in a
work folder only its owner can read. Its output goes to a log there, not to the terminal:
the key and the token are redacted in the logs and the evidence the tests kept before
anything is printed or kept (smoke_ci.redact), then they move to the output folder (`--out`,
else a new temporary one) and the work folder is removed.

A provider is green only when its pytest exited 0 with a pass and no skip (smoke_ci.passed);
no token file, one others can read, or no key makes it red without running a test, and the
others still run. The cost of an OpenRouter provider is the key's usage (GET /key) after its
tests, read until two reads agree, minus before: other spending on the key meanwhile is in
it; a usage that cannot be read makes it unknown, never the provider red. The report (the
terminal and `<out>/report.md`) gives each provider's result, time and cost, the totals, the
key's limit left and each CLI whose version is not its pin. Exit 0 only when every provider
is green.

Standard library only, and its sibling smoke_ci (on sys.path when run as a script).
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import smoke_ci

ROOT = Path(__file__).resolve().parents[1]
PROVIDERS = ("claude", "codex", "kilo", "opencode")
# The cheapest Claude model the live tests hold on: the subscription's limit is shared with
# the session's own agents.
CLAUDE_MODEL = "claude-haiku-5-5"
OPENROUTER = "https://openrouter.ai/api/v1"
TOKEN_FILE = Path.home() / ".config" / "lado-live" / "claude-oauth-token"
LIVE_YML = ROOT / ".github" / "workflows" / "live.yml"
EVIDENCE = "lado-live-evidence"  # under the tests' TMPDIR (tests/real_clis.py, EVIDENCE)
SETUP = (
    "make one with `claude setup-token`, then save it with "
    "`umask 077; mkdir -p {folder}; cat > {path}` (docs/testing.md)"
)


@dataclass
class Result:
    provider: str
    ok: bool
    line: str  # `passed N`, or `red: ...`
    seconds: float = 0.0
    cost: str = ""
    usage: float | None = None  # the cost in dollars, when known
    remaining: float | None = None  # the key's limit left after its tests, when known


def matrix_models(text: str) -> dict[str, str]:
    """live.yml's matrix: provider -> model."""
    return dict(re.findall(r"\{provider: (\w+), model: ([^}\s]+)\}", text))


def read_token(path: Path) -> tuple[str, str]:
    """(the token, "") or ("", why there is none). A file others can read is not read."""
    setup = SETUP.format(folder=path.parent, path=path)
    try:
        mode = path.stat().st_mode
    except FileNotFoundError:
        return "", f"no token file {path}: {setup}"
    if mode & 0o077:
        return "", f"{path} has mode {mode & 0o777:o}, others may read it: chmod 600 {path}"
    token = path.read_text().strip()
    if not token:
        return "", f"the token file {path} is empty: {setup}"
    return token, ""


def key_usage(base: str, key: str) -> tuple[float | None, float | None, str]:
    """(usage, limit left, "") of the key, or (None, None, why): never the key nor a body."""
    request = urllib.request.Request(f"{base}/key", headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            data = json.load(response)["data"]
        return float(data["usage"]), data.get("limit_remaining"), ""
    except urllib.error.HTTPError as error:
        return None, None, f"HTTP {error.code}"
    except (OSError, ValueError, KeyError, TypeError) as error:
        return None, None, type(error).__name__


def settled_usage(base: str, key: str, wait: float = 10, tries: int = 6):
    """key_usage, read again every `wait` seconds until two reads agree, at most `tries`
    times: the usage lags behind the last request."""
    found = key_usage(base, key)
    for _ in range(tries - 1):
        if found[2]:
            return found
        time.sleep(wait)
        again = key_usage(base, key)
        if again[0] == found[0]:
            return again
        found = again
    return found


def pytest_command(provider: str) -> list[str]:
    tests = ["timeout", "--kill-after=30", smoke_ci.LIVE_LIMIT, "uv", "run", "pytest"]
    tests += ["-m", "live", "-n0", "-v", "--durations=0", "-k", provider]
    return tests + ["--ignore=tests/live/test_codex_login.py"]


def pytest_env(provider: str, secret: str, model: str, work: Path, base: str = OPENROUTER):
    """The environment of a provider's pytest: only the tests' own names carry its secret."""
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("OPENROUTER_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")
        and not k.startswith("LADO_LIVE_")
    }
    (work / "tmp").mkdir(parents=True, exist_ok=True)
    env["TMPDIR"] = str(work / "tmp")
    env["LADO_LIVE_IMAGE"] = "1"  # every model of the run takes images
    if provider == "claude":
        env["LADO_LIVE_CLAUDE_OAUTH_TOKEN"] = secret
        env["LADO_LIVE_CLAUDE_MODEL"] = model
    else:
        env["LADO_LIVE_ENDPOINT"] = base
        env["LADO_LIVE_API_KEY"] = secret
        env["LADO_LIVE_MODEL"] = model
    return env


def redact(work: Path, secrets) -> None:
    """Both secrets out of the logs and the evidence the tests kept."""
    for folder in (work / "logs", work / "tmp" / EVIDENCE):
        if folder.is_dir():
            for secret in secrets:
                smoke_ci.redact(folder, secret)


def run_provider(
    provider: str,
    work: Path,
    secrets: dict[str, str],
    models: dict[str, str],
    base: str = OPENROUTER,
    command=pytest_command,
    wait: float = 10,
) -> Result:
    """One provider's tests. `secrets`: "claude" the token, "openrouter" the key, "" where
    there is none, "claude_reason" why not."""
    claude = provider == "claude"
    secret = secrets["claude"] if claude else secrets["openrouter"]
    if not secret:
        why = secrets["claude_reason"] if claude else "OPENROUTER_API_KEY is not set"
        return Result(provider, False, f"red: {why}")
    if provider not in models:
        return Result(provider, False, f"red: no model for {provider} in {LIVE_YML}")
    before = (None, None, "") if claude else key_usage(base, secret)
    log = work / "logs" / f"live-{provider}.log"
    log.parent.mkdir(exist_ok=True)
    start = time.monotonic()
    with log.open("w") as out:
        code = subprocess.run(
            command(provider),
            cwd=ROOT,
            env=pytest_env(provider, secret, models[provider], work, base),
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
        ).returncode
    seconds = time.monotonic() - start
    after = (None, None, "") if claude else settled_usage(base, secret, wait)
    redact(work, [s for s in (secrets["claude"], secrets["openrouter"]) if s])
    line = smoke_ci.summary(log.read_text(errors="replace"))
    if smoke_ci.passed(line, code):
        count = re.search(r"(\d+) passed", line)
        result = Result(provider, True, f"passed {count[1]}", seconds)
    else:
        why = line or f"no summary (exit {code})"  # killed by the time limit, or no pytest
        result = Result(provider, False, f"red: {why}", seconds)
    if claude:
        result.cost = "subscription"
    elif before[0] is None or after[0] is None:
        result.cost = f"unknown: {before[2] or after[2]}"
    else:
        result.usage = after[0] - before[0]
        result.cost = f"≈ ${result.usage:.3f}"
    result.remaining = after[1]
    return result


def cli_version(provider: str) -> str:
    """The installed CLI's version, or "" when it does not answer."""
    command = smoke_ci.PINS[provider][2]
    try:
        out = subprocess.run(
            [command, "--version"], capture_output=True, text=True, timeout=30
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""
    found = re.search(r"\d+\.\d+\.\d+", out)
    return found[0] if found else ""


def minutes(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def report(results: list[Result], remaining, versions: dict[str, str]) -> str:
    lines = ["| provider | result | time | cost |", "|---|---|---|---|"]
    for r in results:
        lines.append(f"| {r.provider} | {r.line} | {minutes(r.seconds)} | {r.cost or '-'} |")
    known = sum(r.usage for r in results if r.usage is not None)
    unknown = any(r.cost.startswith("unknown") for r in results)
    cost = f"≈ ${known:.3f}" + (" and an unknown part" if unknown else "")
    green = sum(r.ok for r in results)
    lines += [
        "",
        f"Total: {minutes(sum(r.seconds for r in results))}, {green} of {len(results)} green, "
        f"OpenRouter {cost} (the key's usage before and after each CLI's tests: anything "
        "else the key spent meanwhile is in it).",
    ]
    if remaining is not None:
        lines.append(f"The OpenRouter key's limit left: ${float(remaining):.3f}.")
    for provider, version in versions.items():
        pin = smoke_ci.PINS[provider][1]
        if version != pin:
            lines.append(f"{provider} {version or 'gives no version'}, CI's pin {pin}")
    return "\n".join(lines) + "\n"


def keep(work: Path, out: Path) -> None:
    """The redacted logs and evidence into `out`."""
    out.mkdir(parents=True, exist_ok=True)
    if (work / "logs").is_dir():
        shutil.copytree(work / "logs", out, dirs_exist_ok=True)
    evidence = work / "tmp" / EVIDENCE
    if evidence.is_dir():
        shutil.copytree(evidence, out / "evidence", dirs_exist_ok=True, symlinks=True)


def main(argv: list[str], base: str = OPENROUTER, command=pytest_command, wait: float = 10) -> int:
    parser = argparse.ArgumentParser(prog="live_run.py", description=__doc__.split("\n")[0])
    parser.add_argument("providers", nargs="*")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    providers = args.providers or list(PROVIDERS)
    if unknown := [p for p in providers if p not in PROVIDERS]:
        print(f"{', '.join(unknown)}: no provider (one of {', '.join(PROVIDERS)})", file=sys.stderr)
        return 2
    secrets = {"claude": "", "claude_reason": "", "openrouter": ""}
    if "claude" in providers:
        secrets["claude"], secrets["claude_reason"] = read_token(TOKEN_FILE)
    if any(p != "claude" for p in providers):
        secrets["openrouter"] = os.environ.get("OPENROUTER_API_KEY", "")
    models = {**matrix_models(LIVE_YML.read_text()), "claude": CLAUDE_MODEL}
    out = Path(args.out) if args.out else Path(tempfile.mkdtemp(prefix="lado-live-run-"))
    work = Path(tempfile.mkdtemp(prefix="lado-live-work-"))  # mode 700
    results, remaining = [], None
    try:
        for provider in providers:
            print(f"{provider}: running…", flush=True)
            result = run_provider(provider, work, secrets, models, base, command, wait)
            print(f"{provider}: {result.line} in {minutes(result.seconds)}", flush=True)
            results.append(result)
            if result.remaining is not None:
                remaining = result.remaining
        redact(work, [s for s in (secrets["claude"], secrets["openrouter"]) if s])
        keep(work, out)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    text = report(results, remaining, {p: cli_version(p) for p in providers})
    (out / "report.md").write_text(text)
    print("\n" + text + f"\nLogs, evidence and this report: {out}", flush=True)
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
