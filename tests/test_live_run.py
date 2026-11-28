"""scripts/live_run.py: the live tests run here, against a fake pytest and a fake of
OpenRouter's key endpoint; no CLI, no model, no network."""

import http.server
import importlib.util
import json
import os
import stat
import subprocess
import sys
import threading
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parents[1]
SCRIPT = ROOT / "scripts" / "live_run.py"
sys.path.insert(0, str(ROOT / "scripts"))  # its `import smoke_ci`, as when run as a script


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


live_run = _load("live_run", SCRIPT)

KEY = "sk-or-v1-0123456789abcdef0123456789abcdef"
TOKEN = "sk-ant-oat01-ABCDEFGHIJKLMNOPQRSTUVWXYZ_abcdefghij"

# A provider's pytest: prints the secret it got, whole and torn as a window wraps it, keeps
# evidence where a failed live test does, and ends as FAKE_SUMMARY and FAKE_CODE say (for the
# provider named FAKE_ONLY, when set).
FAKE_PYTEST = r"""
import os, sys
from pathlib import Path
provider = sys.argv[1]
secret = os.environ.get("LADO_LIVE_API_KEY") or os.environ.get("LADO_LIVE_CLAUDE_OAUTH_TOKEN")
torn = secret[:10] + "\n  " + secret[10:]
print("env has OPENROUTER_API_KEY:", "OPENROUTER_API_KEY" in os.environ)
print("env has CLAUDE_CODE_OAUTH_TOKEN:", "CLAUDE_CODE_OAUTH_TOKEN" in os.environ)
print("secret", secret, "torn", torn)
evidence = Path(os.environ["TMPDIR"], "lado-live-evidence", f"t-{provider}")
evidence.mkdir(parents=True, exist_ok=True)
(evidence / "screen.txt").write_text(torn)
chosen = os.environ.get("FAKE_ONLY", provider) == provider
summary = "===== 3 passed in 1.00s ====="
print(os.environ.get("FAKE_SUMMARY", summary) if chosen else summary)
sys.exit(int(os.environ.get("FAKE_CODE", "0")) if chosen else 0)
"""


class KeyServer:
    """OpenRouter's GET /api/v1/key: `usages` are the successive `usage` answers (the last
    repeats); a `status` other than 200 fails every read. Records each Authorization."""

    def __init__(self, usages, status=200):
        self.usages, self.status, self.seen = list(usages), status, []
        server = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                server.seen.append((self.path, self.headers.get("Authorization")))
                if server.status != 200:
                    self.send_response(server.status)
                    self.end_headers()
                    return
                usage = server.usages.pop(0) if len(server.usages) > 1 else server.usages[0]
                body = json.dumps({"data": {"usage": usage, "limit_remaining": 5 - usage}})
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body.encode())

            def log_message(self, *args):
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}/api/v1"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture(autouse=True)
def at_their_pins(monkeypatch):
    """Each CLI answers `--version` with its pin, unless a test says otherwise."""
    monkeypatch.setattr(live_run, "cli_version", lambda p: live_run.smoke_ci.PINS[p][1])


@pytest.fixture
def token_file(tmp_path, monkeypatch):
    path = tmp_path / "config" / "lado-live" / "claude-oauth-token"
    path.parent.mkdir(parents=True)
    path.write_text(TOKEN + "\n")
    path.chmod(0o600)
    monkeypatch.setattr(live_run, "TOKEN_FILE", path)
    return path


@pytest.fixture
def key_server():
    server = KeyServer([1.0])
    yield server
    server.close()


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """The fake pytest's command, the key in the environment as OpenRouter's."""
    script = tmp_path / "fake_pytest.py"
    script.write_text(FAKE_PYTEST)
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    for name in ("FAKE_SUMMARY", "FAKE_CODE", "FAKE_ONLY"):
        monkeypatch.delenv(name, raising=False)
    return lambda provider: [sys.executable, str(script), provider]


def run(argv, server, command, out):
    return live_run.main([*argv, "--out", str(out)], base=server.base, command=command, wait=0)


def test_the_pytest_command_is_a_live_cell_s_with_durations():
    assert live_run.pytest_command("kilo") == [
        *("timeout", "--kill-after=30", "1500", "uv", "run", "pytest", "-m", "live", "-n0"),
        *("-v", "--durations=0", "-k", "kilo", "--ignore=tests/live/test_codex_login.py"),
    ]


def test_claude_s_environment_has_the_token_and_no_endpoint(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    monkeypatch.setenv("CLAUDE_CODE_OAUTH_TOKEN", "the-machine-s")
    monkeypatch.setenv("LADO_LIVE_ENDPOINT", "https://elsewhere/v1")
    env = live_run.pytest_env("claude", TOKEN, live_run.CLAUDE_MODEL, tmp_path)
    assert env["LADO_LIVE_CLAUDE_OAUTH_TOKEN"] == TOKEN
    assert env["LADO_LIVE_CLAUDE_MODEL"] == "claude-haiku-5-5"
    assert env["LADO_LIVE_IMAGE"] == "1"
    assert Path(env["TMPDIR"]).parent == tmp_path and Path(env["TMPDIR"]).is_dir()
    for name in ("OPENROUTER_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "LADO_LIVE_ENDPOINT"):
        assert name not in env, name
    assert KEY not in env.values()


@pytest.mark.parametrize("provider", ["codex", "kilo", "opencode"])
def test_an_openrouter_cli_s_environment(monkeypatch, tmp_path, provider):
    monkeypatch.setenv("OPENROUTER_API_KEY", KEY)
    monkeypatch.setenv("LADO_LIVE_CLAUDE_OAUTH_TOKEN", TOKEN)
    env = live_run.pytest_env(provider, KEY, "anthropic/claude-haiku-5.5", tmp_path)
    assert env["LADO_LIVE_ENDPOINT"] == "https://openrouter.ai/api/v1"
    assert env["LADO_LIVE_API_KEY"] == KEY
    assert env["LADO_LIVE_MODEL"] == "anthropic/claude-haiku-5.5"
    assert env["LADO_LIVE_IMAGE"] == "1"
    assert "OPENROUTER_API_KEY" not in env and "LADO_LIVE_CLAUDE_OAUTH_TOKEN" not in env


def test_the_models_are_live_yml_s():
    text = (ROOT / ".github" / "workflows" / "live.yml").read_text()
    include = yaml.safe_load(text)["jobs"]["live"]["strategy"]["matrix"]["include"]
    assert live_run.matrix_models(text) == {e["provider"]: e["model"] for e in include}


def test_a_token_file_others_can_read_is_not_read(token_file):
    token_file.chmod(0o644)
    token, reason = live_run.read_token(token_file)
    assert token == ""
    assert "644" in reason and f"chmod 600 {token_file}" in reason


@pytest.mark.parametrize("content", [None, "", " \n"])
def test_a_missing_or_empty_token_file_names_the_setup(token_file, content):
    if content is None:
        token_file.unlink()
    else:
        token_file.write_text(content)
    token, reason = live_run.read_token(token_file)
    assert token == ""
    assert "claude setup-token" in reason and str(token_file) in reason


def test_a_pasted_token_loses_its_line_end(token_file):
    token_file.write_text(TOKEN + "\r\n")
    assert live_run.read_token(token_file) == (TOKEN, "")


def test_the_cost_is_the_usage_s_difference_once_it_settles(fake, tmp_path, capsys):
    server = KeyServer([1.000, 1.020, 1.027, 1.027])
    try:
        assert run(["codex"], server, fake, tmp_path / "out") == 0
    finally:
        server.close()
    report = (tmp_path / "out" / "report.md").read_text()
    assert "| codex | passed 3 |" in report and "≈ $0.027" in report
    assert "$3.973" in report  # the key's limit left
    assert {auth for _, auth in server.seen} == {f"Bearer {KEY}"}
    assert {path for path, _ in server.seen} == {"/api/v1/key"}
    assert KEY not in capsys.readouterr().out


def test_an_unread_cost_is_unknown_and_the_result_stays(fake, tmp_path, capsys):
    server = KeyServer([], status=500)
    try:
        assert run(["kilo"], server, fake, tmp_path / "out") == 0
    finally:
        server.close()
    report = (tmp_path / "out" / "report.md").read_text()
    assert "| kilo | passed 3 |" in report and "unknown: HTTP 500" in report
    assert KEY not in report and KEY not in capsys.readouterr().out


def test_both_secrets_are_redacted_everywhere(fake, token_file, key_server, tmp_path, capfd):
    out = tmp_path / "out"
    assert run(["claude", "codex"], key_server, fake, out) == 0
    printed = capfd.readouterr()
    kept = {p: p.read_text() for p in out.rglob("*") if p.is_file()}
    assert set(kept) >= {
        out / "report.md",
        out / "live-claude.log",
        out / "live-codex.log",
        out / "evidence" / "t-claude" / "screen.txt",
        out / "evidence" / "t-codex" / "screen.txt",
    }
    for where, text in [("stdout", printed.out), ("stderr", printed.err), *kept.items()]:
        for secret in (KEY, TOKEN):
            assert secret[10:] not in text, (where, "a secret, whole or torn")
    assert "<redacted>" in kept[out / "live-codex.log"]
    assert "<redacted>" in kept[out / "evidence" / "t-claude" / "screen.txt"]
    for name in ("live-claude.log", "live-codex.log"):
        assert "env has OPENROUTER_API_KEY: False" in kept[out / name]
        assert "env has CLAUDE_CODE_OAUTH_TOKEN: False" in kept[out / name]
    assert str(out) == printed.out.strip().splitlines()[-1].split()[-1]


def test_the_work_folder_is_the_owner_s_alone_and_gone_after(fake, key_server, tmp_path):
    seen = []
    real = live_run.run_provider

    def spy(provider, work, *args, **kwargs):
        seen.append(stat.S_IMODE(work.stat().st_mode))
        result = real(provider, work, *args, **kwargs)
        seen.append(work)
        return result

    live_run.run_provider = spy
    try:
        assert run(["opencode"], key_server, fake, tmp_path / "out") == 0
    finally:
        live_run.run_provider = real
    assert seen[0] == 0o700
    assert not seen[1].exists()


def test_a_skip_is_red(fake, key_server, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_SUMMARY", "=== 2 passed, 1 skipped in 1.00s ===")
    assert run(["codex"], key_server, fake, tmp_path / "out") == 1
    report = (tmp_path / "out" / "report.md").read_text()
    assert "| codex | red: === 2 passed, 1 skipped in 1.00s === |" in report
    assert "0 of 1 green" in report


def test_a_killed_run_is_red_and_the_next_still_runs(fake, key_server, tmp_path, monkeypatch):
    monkeypatch.setenv("FAKE_ONLY", "codex")
    monkeypatch.setenv("FAKE_CODE", "124")
    monkeypatch.setenv("FAKE_SUMMARY", "")
    assert run(["codex", "kilo"], key_server, fake, tmp_path / "out") == 1
    report = (tmp_path / "out" / "report.md").read_text()
    assert "| codex | red: no summary (exit 124) |" in report
    assert "| kilo | passed 3 |" in report
    assert "<redacted>" in (tmp_path / "out" / "live-codex.log").read_text()


def test_without_a_token_claude_is_red_and_the_others_run(fake, key_server, tmp_path, monkeypatch):
    monkeypatch.setattr(live_run, "TOKEN_FILE", tmp_path / "none" / "claude-oauth-token")
    assert run(["claude", "codex"], key_server, fake, tmp_path / "out") == 1
    report = (tmp_path / "out" / "report.md").read_text()
    claude = next(line for line in report.splitlines() if line.startswith("| claude |"))
    assert "red:" in claude and "claude setup-token" in claude
    assert "| codex | passed 3 |" in report
    assert not (tmp_path / "out" / "live-claude.log").exists()  # no pytest ran for it


def test_claude_alone_needs_no_openrouter_key(fake, token_file, key_server, tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert run(["claude"], key_server, fake, tmp_path / "out") == 0
    assert "| claude | passed 3 |" in (tmp_path / "out" / "report.md").read_text()
    assert "subscription" in (tmp_path / "out" / "report.md").read_text()
    assert key_server.seen == []


def test_without_the_key_an_openrouter_cli_is_red(fake, key_server, tmp_path, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY")
    assert run(["kilo"], key_server, fake, tmp_path / "out") == 1
    report = (tmp_path / "out" / "report.md").read_text()
    assert "| kilo | red: OPENROUTER_API_KEY is not set |" in report
    assert not (tmp_path / "out" / "live-kilo.log").exists()


def test_an_unknown_provider_is_refused(capsys):
    assert live_run.main(["gemini"]) == 2
    assert "claude, codex, kilo, opencode" in capsys.readouterr().err


def test_a_cli_off_its_pin_is_named(fake, key_server, tmp_path, monkeypatch):
    monkeypatch.setattr(live_run, "cli_version", lambda p: "9.9.9")
    assert run(["codex"], key_server, fake, tmp_path / "out") == 0
    pin = live_run.smoke_ci.PINS["codex"][1]
    assert f"codex 9.9.9, CI's pin {pin}" in (tmp_path / "out" / "report.md").read_text()


def test_the_script_imports_only_the_standard_library_and_smoke_ci():
    code = (
        "import sys; sys.path.insert(0, 'scripts'); before = set(sys.modules); "
        "import live_run; "
        "print('\\n'.join(sorted(m for m in set(sys.modules) - before)))"
    )
    loaded = subprocess.run(
        [sys.executable, "-I", "-c", code], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.split()
    stdlib = sys.stdlib_module_names
    assert [
        m for m in loaded if m.split(".")[0] not in stdlib and m not in ("live_run", "smoke_ci")
    ] == []


def test_the_command_runs_from_the_makefile():
    text = (ROOT / "Makefile").read_text()
    assert "test-live-local:" in text and "scripts/live_run.py $(PROVIDER)" in text
    assert os.access(SCRIPT, os.R_OK)
