"""One cell of LADO's smoke tests in CI: a provider's CLI on one system, no model; or of its
live tests, on a real model.

    python scripts/smoke_ci.py run <provider> <out>
    python scripts/smoke_ci.py live <provider> <out>
    python scripts/smoke_ci.py container <out> [K/N]
    python scripts/smoke_ci.py boundary <out>
    python scripts/smoke_ci.py needed <event> [<base> <head>]

`run` does one (system, provider) cell of ci.yml's job `smoke` or of the Windows probe's WSL
part: it installs the provider's CLI at its pin from npm into ~/.local (first on PATH from
then on) and checks that `<cli> --version` runs, in up to three attempts: npm drops an
optional dependency that failed to install (a CLI's native binary) and still exits 0.
After a failed attempt but the last it prints a GitHub `::warning::` naming the provider
and the attempt, uninstalls the package and installs again; after the third the cell is red
and runs no test. Then it runs `uv run pytest -m smoke -n 3 --dist worksteal -v
--durations=0 -k <provider>`: the tests of `make test-smoke PROVIDER=<provider>`, which runs
them one at a time (`-n0`), on three workers that take each other's queued tests; each test is
isolated and mostly waits on its CLI, so the cell's step is bound by its longest test plus each
worker's cold start of the CLI, not by the sum (docs/testing.md). `--durations=0` puts each
test's own time in the log: a smoke test's time limit is read there, not from the cell's,
which varies on the same code. Its output goes
to the terminal and to `<out>/smoke-<provider>.log`, and pytest writes a JUnit report to
`<out>/smoke-<provider>.xml` with the properties the tests record, green or red (the
`dispose` tests' timings, tests/smoke/test_hook_waits.py). The cell passes only when pytest exits
0 and its last summary line has a `passed` and no `skipped` (a missing CLI skips). A
failing cell copies the test's evidence into `<out>/evidence`.

`live` is a cell of live.yml: `run`'s install and pass rule on `uv run pytest -m live -n0 -v -k
<provider>`, without tests/live/test_codex_login.py (a person's login: its skip would fail
the cell) and ended after LIVE_LIMIT seconds. Its log and evidence are written in a temporary
folder and reach `<out>` and the terminal only after the value of `$LADO_LIVE_API_KEY` is
redacted in them, also where a window wrapped it; a cell killed before that leaves `<out>`
empty. A test ended by the limit keeps no evidence of its own, only the log and what the
tests before it kept.

`container` is a cell of ci.yml's job `container`: it installs nothing (LADO's image, which
`make docker` built before, has its own CLI) and runs `uv run pytest -m "container and not
boundary" -n0 -v` into `<out>/container.log`, with `run`'s pass rule (the container tests
skip without Docker or the image) and evidence. With `K/N` it adds `--shard K/N`
(tests/shard.py): one of the job's cells per architecture; a shard with no test has no pass
and is red. `boundary` is ci.yml's job `boundary`, the same on `uv run pytest -m boundary -n0
-v` into `<out>/boundary.log`: the boundary cell's tests (docs/testing.md), which the
container cells leave out.

`needed` answers ci.yml's job `changes`: whether this run needs the smoke. It prints
`smoke=true` or `smoke=false` (a line for `$GITHUB_OUTPUT`) and, on stderr, the files it
went by. Outside a pull request (`<event>` is GitHub's event name) the smoke always runs.
On a pull request it is skipped only when `git diff --name-only <base>...<head>` names at
least one file and every one is on the skip list, `$SMOKE_SKIP`, one path per line (one
ending in `/` is a folder, another a file); ci.yml holds that list.

Standard library only: it imports nothing of LADO, and tests/test_smoke_ci.py compares it
with LADO.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

# Every provider's CLI: npm package, the version LADO is tested with (its provider's
# TESTED_VERSION; tests/test_smoke_ci.py keeps them the same, and keeps this list LADO's
# providers) and the command it installs. The one place a CLI's version is written for CI.
PINS = {
    "claude": ("@anthropic-ai/claude-code", "2.1.295", "claude"),
    "codex": ("@openai/codex", "0.162.0", "codex"),
    "opencode": ("opencode-ai", "1.18.35", "opencode"),
    "kilo": ("@kilocode/cli", "7.8.8", "kilo"),
}
# A cell's tries at installing its CLI (`install`).
ATTEMPTS = 3
# Seconds a live cell's tests may take: under the job's 30 minutes, so a hang leaves a log.
LIVE_LIMIT = "1500"

# pytest's last line, e.g. `===== 1 failed, 2 passed in 10.00s (0:00:10) =====`.
SUMMARY = re.compile(r"^=+ .* in [0-9.]+s\b.*=+$")
USAGE = (
    "usage: smoke_ci.py run <provider> <out> | live <provider> <out> | container <out> [K/N] "
    "| boundary <out> | needed <event> [<base> <head>]"
)


def summary(log: str) -> str:
    """pytest's last summary line in a log, or ''."""
    lines = [line for line in log.splitlines() if SUMMARY.match(line.strip())]
    return lines[-1].strip() if lines else ""


def passed(line: str, code: int) -> bool:
    """A cell passes when pytest exited 0 and its summary has a pass and no skip."""
    return code == 0 and " passed" in line and " skipped" not in line


def install_once(install: list[str], command: str, env: dict) -> str:
    """One attempt: `npm install`, then the CLI's `--version`; what failed, or '' when both
    exited 0."""
    print("$", " ".join(install), flush=True)
    if subprocess.run(install, env=env).returncode != 0:
        return f"{install[-1]} did not install"
    cli = shutil.which(command, path=env["PATH"])
    if cli is None or subprocess.run([cli, "--version"], env=env).returncode != 0:
        return f"{command} --version failed after the install"
    return ""


def install(provider: str) -> dict | None:
    """The provider's CLI at its pin in ~/.local, in up to ATTEMPTS tries: the environment
    that has it first on PATH, None when the last try failed."""
    package, version, command = PINS[provider]
    env = dict(os.environ)
    local = Path(env["HOME"]) / ".local"
    env["PATH"] = f"{local / 'bin'}{os.pathsep}{env.get('PATH', '')}"
    command_line = ["npm", "install", "-g", "--prefix", str(local), f"{package}@{version}"]
    uninstall = ["npm", "uninstall", "-g", "--prefix", str(local), package]
    for attempt in range(1, ATTEMPTS + 1):
        failed = install_once(command_line, command, env)
        if not failed:
            return env
        if attempt == ATTEMPTS:
            print(failed, file=sys.stderr)
            return None
        print(f"::warning::{provider}: attempt {attempt} of {ATTEMPTS}: {failed}; reinstalling")
        print("$", " ".join(uninstall), flush=True)
        # Not checked: the install that follows decides.
        subprocess.run(uninstall, env=env)
    return None


def run(provider: str, out: Path) -> int:
    env = install(provider)
    if env is None:
        return 1
    tests = ["uv", "run", "pytest", "-m", "smoke", "-n", "3", "--dist", "worksteal"]
    tests += ["-v", "--durations=0", "--junitxml", str(out / f"smoke-{provider}.xml")]
    tests += ["-k", provider]
    return cell(tests, out / f"smoke-{provider}.log", out, f"smoke {provider}", env)


def redact(folder: Path, secret: str) -> None:
    """Replace `secret` by <redacted> in every file under `folder`: artifacts of a public
    repository can be downloaded by anyone, and GitHub masks only whole values in its logs.
    A window wraps what it shows, so the value is found with anything but a key's characters
    between its own (spaces, line ends, a CLI's frame) and pytest's `E` opening a line."""
    if not secret:
        return
    gap = rb"(?:[^0-9A-Za-z-]|(?<=\n)E)*"
    torn = re.compile(gap.join(re.escape(bytes([c])) for c in secret.encode()))
    for path in folder.rglob("*"):
        if path.is_file() and not path.is_symlink():
            data = path.read_bytes()
            redacted = torn.sub(b"<redacted>", data)
            if redacted != data:
                path.write_bytes(redacted)


def live(provider: str, out: Path) -> int:
    """One cell of live.yml. It works in a folder of its own and moves the files to `out`
    only once redacted: the workflow uploads `out` whatever happened, a killed job too. The
    job's log is public as well, so it gets the test log only then."""
    env = install(provider)
    if env is None:
        return 1
    work = Path(tempfile.mkdtemp(prefix="lado-live-"))
    log = work / f"live-{provider}.log"
    tests = ["timeout", "--kill-after=30", LIVE_LIMIT, "uv", "run", "pytest", "-m", "live"]
    tests += ["-n0", "-v", "-k", provider, "--ignore=tests/live/test_codex_login.py"]
    code = cell(tests, log, work, f"live {provider}", env, echo=False)
    redact(work, os.environ.get("LADO_LIVE_API_KEY", ""))
    print(log.read_text(errors="replace"), flush=True)
    shutil.copytree(work, out, dirs_exist_ok=True)
    shutil.rmtree(work, ignore_errors=True)
    return code


def container(out: Path, shard: str | None = None) -> int:
    """The container tests but the boundary cell's against the image `make docker` built
    (ci.yml's job `container`), or their shard `K/N`: no CLI to install, the image has its
    own."""
    tests = ["uv", "run", "pytest", "-m", "container and not boundary", "-n0", "-v"]
    if shard:
        tests += ["--shard", shard]
    return cell(tests, out / "container.log", out, "container")


def boundary(out: Path) -> int:
    """The boundary cell's tests against the image `make docker` built (ci.yml's job
    `boundary`)."""
    tests = ["uv", "run", "pytest", "-m", "boundary", "-n0", "-v"]
    return cell(tests, out / "boundary.log", out, "boundary")


def good_shard(value: str) -> bool:
    """`K/N` with 1 <= K <= N, as tests/shard.py takes it."""
    match = re.fullmatch(r"(\d+)/(\d+)", value)
    return bool(match) and 1 <= int(match[1]) <= int(match[2])


def cell(
    tests: list[str], log: Path, out: Path, name: str, env: dict | None = None, echo: bool = True
) -> int:
    """Run one cell's pytest command: its output to `log`, and to the terminal with `echo`; 0
    only by the pass rule; on red, the tests' evidence copied into `<out>/evidence`, each link
    as what it names (a dangling one left out: a Codex agent's auth.json with no login). What
    cannot be copied is named and costs the cell nothing else."""
    # Where a failing test keeps its evidence (tests/real_clis.py, EVIDENCE).
    evidence = Path(tempfile.gettempdir(), "lado-live-evidence")
    shutil.rmtree(evidence, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    print("$", " ".join(tests), flush=True)
    with (
        log.open("w") as kept,
        subprocess.Popen(
            tests, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        ) as pytest,
    ):
        for line in pytest.stdout:
            if echo:
                sys.stdout.write(line)
                sys.stdout.flush()
            kept.write(line)
    code = pytest.returncode
    line = summary(log.read_text())
    if passed(line, code):
        return 0
    print(f"{name}: not passed (exit {code}): {line or 'no summary'}", file=sys.stderr)
    if evidence.is_dir():
        try:
            shutil.copytree(
                evidence, out / "evidence", dirs_exist_ok=True, ignore_dangling_symlinks=True
            )
        except OSError as error:
            print(f"{name}: evidence not all kept: {error}", file=sys.stderr)
    return 1


def skip_list(text: str) -> list[str]:
    """The skip list from `$SMOKE_SKIP`: one path per line; an empty one is refused, as it
    is a broken ci.yml, not a list that skips nothing."""
    paths = [line.strip() for line in text.splitlines() if line.strip()]
    if not paths:
        raise ValueError("empty skip list ($SMOKE_SKIP)")
    return paths


def on_list(path: str, skip: list[str]) -> bool:
    return any(path.startswith(p) if p.endswith("/") else path == p for p in skip)


def needed(event: str, files: list[str], skip: list[str]) -> bool:
    """Whether a run needs the smoke: always but on a pull request whose every changed file
    is on the skip list (none changed: it runs)."""
    if event != "pull_request":
        return True
    return not files or not all(on_list(f, skip) for f in files)


def changed(base: str, head: str) -> list[str]:
    diff = subprocess.run(
        # --no-renames: a file moved from src/ into docs/ names src/ too.
        ["git", "diff", "--name-only", "--no-renames", f"{base}...{head}"],
        capture_output=True,
        text=True,
        check=True,
    )
    return diff.stdout.splitlines()


def main_needed(argv: list[str]) -> int:
    event, refs = argv[0], argv[1:]
    if len(refs) != (2 if event == "pull_request" else 0):
        print(USAGE, file=sys.stderr)
        return 2
    try:
        skip = skip_list(os.environ.get("SMOKE_SKIP", ""))
    except ValueError as e:
        print(e, file=sys.stderr)
        return 1
    files = []
    if refs:
        try:
            files = changed(*refs)
        except subprocess.CalledProcessError as e:
            print(f"git diff failed: {e.stderr.strip()}", file=sys.stderr)
            return 1
        print("changed:", *files or ["nothing"], sep="\n  ", file=sys.stderr)
    print(f"smoke={str(needed(event, files, skip)).lower()}")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) == 3 and argv[0] in ("run", "live"):
        if argv[1] not in PINS:
            print(f"{argv[1]}: no provider (one of {', '.join(PINS)})", file=sys.stderr)
            return 2
        return (run if argv[0] == "run" else live)(argv[1], Path(argv[2]))
    if len(argv) in (2, 3) and argv[0] == "container":
        if len(argv) == 3 and not good_shard(argv[2]):
            print(USAGE, file=sys.stderr)
            return 2
        return container(Path(argv[1]), *argv[2:])
    if len(argv) == 2 and argv[0] == "boundary":
        return boundary(Path(argv[1]))
    if len(argv) >= 2 and argv[0] == "needed":
        return main_needed(argv[1:])
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
