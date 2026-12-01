"""Smoke tests: real agent CLIs, no model. One short scenario per provider shows that LADO and
the CLI work together on this platform: a session starts, the CLI's hooks run, LADO's
messages reach it, a worker starts, and a stop leaves no process.

Run them with `uv run pytest -m smoke` (or `make test-smoke`, `make test-smoke
PROVIDER=kilo`). They need the CLIs installed, never a login or an account: each CLI gets a
home of its own (HOME, XDG_*, CLAUDE_CONFIG_DIR, CODEX_HOME in the test's folder, never the
user's) whose config points it at `fake_endpoint`, a local server that answers every request
with 401. So no model is ever reached, and the turn a message starts ends on that error.

A failed test keeps its evidence as a failed live test does (real_clis.EVIDENCE).
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import real_clis
from agent_helpers import init_repo
from fake_endpoint import Endpoint
from real_clis import CLASSES, isolated, with_model  # noqa: F401 (a fixture)

from lado import providers
from lado.providers import base

KEY = "smoke-fake-key-0123456789abcdefghij"  # no account's key: the endpoint takes none
MODEL = "smoke-model"  # the model the endpoint "serves" to OpenCode, Kilo and Codex
SESSION_MODEL = "smoke-model-2"  # another of its models, for a session's model


@pytest.fixture
def fake_endpoint():
    endpoint = Endpoint()
    yield endpoint
    endpoint.close()


def _openai_compatible(endpoint: Endpoint) -> dict:
    """An OpenCode or Kilo global config with one provider, `smoke`, at the endpoint."""
    return {
        "provider": {
            "smoke": {
                "npm": "@ai-sdk/openai-compatible",
                "name": "smoke",
                "options": {"baseURL": f"{endpoint.url}/v1", "apiKey": KEY},
                "models": {MODEL: {"name": MODEL}, SESSION_MODEL: {"name": SESSION_MODEL}},
            }
        }
    }


@pytest.fixture(scope="session")
def opencode_plugin_package(tmp_path_factory) -> Path:
    """A folder holding `@opencode-ai/plugin` of the installed OpenCode's version as plain npm
    installs it (package.json, package-lock.json, node_modules), made once per pytest worker.
    Fails with npm's output when npm cannot install it."""
    root = tmp_path_factory.mktemp("opencode-plugin")
    home = root / "home"  # `opencode --version` makes its folders here, not in the user's
    env = {**os.environ, "HOME": str(home), "npm_config_cache": str(root / "npm-cache")}
    for variable, folder in [
        ("XDG_CONFIG_HOME", ".config"),
        ("XDG_DATA_HOME", ".local/share"),
        ("XDG_CACHE_HOME", ".cache"),
        ("XDG_STATE_HOME", ".local/state"),
    ]:
        env[variable] = str(home / folder)
    version = subprocess.run(
        ["opencode", "--version"], env=env, capture_output=True, text=True, timeout=60, check=True
    ).stdout.strip()
    package = root / "package"
    package.mkdir()
    command = ["npm", "install", "--no-audit", "--no-fund", f"@opencode-ai/plugin@{version}"]
    try:
        npm = subprocess.run(
            command, cwd=package, env=env, capture_output=True, text=True, timeout=300
        )
    except subprocess.TimeoutExpired as exc:
        pytest.fail(
            f"{' '.join(command)} timed out after 300 s\n{exc.stdout}\n{exc.stderr}",
            pytrace=False,
        )
    if npm.returncode != 0:
        pytest.fail(
            f"{' '.join(command)} exited {npm.returncode}\n{npm.stdout}\n{npm.stderr}",
            pytrace=False,
        )
    return package


@pytest.fixture(params=["claude", "codex", "kilo", "opencode"])
def smoke_provider(request, monkeypatch, tmp_path, fake_endpoint, codex_home) -> str:
    """The name of a provider whose CLI is installed, pointed at the fake endpoint in a home
    of its own. A CLI that is missing skips, which CI's pass rule makes red."""
    name = request.param
    if shutil.which(CLASSES[name].command) is None:
        pytest.skip(f"{CLASSES[name].command} not installed")
    # The agents get the test's environment (LADO_AGENT_ENV=inherit): none of the user's
    # config, skills or keys reaches them.
    real_clis.clear_credentials(monkeypatch)
    home = real_clis.own_home(monkeypatch, tmp_path / "home")
    # The users' 15 s is too tight for a CLI's list command in a fresh home beside two other
    # workers on a CI runner (LAD-295); a list that never answers still fails a test.
    monkeypatch.setattr(base, "MODEL_LIST_TIMEOUT", 60)
    # The users' 10 s is too tight for `kilo auth list` beside two other workers on a CI
    # runner (LAD-317); a status command that never answers still fails a test.
    monkeypatch.setattr(base, "LOGIN_TIMEOUT", 60)
    if name == "claude":
        config = tmp_path / "claude-config"
        config.mkdir()
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
        # What a human answers once, ahead: the first-run screens. Not bypass mode's warning
        # (the agent's own settings skip it, LAD-163) nor the trust of the smoke's repo
        # (LADO records it): the tests check that nothing asks them.
        (config / ".claude.json").write_text(json.dumps({"hasCompletedOnboarding": True}))
        monkeypatch.setenv("ANTHROPIC_BASE_URL", fake_endpoint.url)
        # A token, which Claude Code takes without asking (an ANTHROPIC_API_KEY it has not
        # seen is a question). It retries every 401 ten times with backoff (2.1.296), so no
        # retries: the turn ends on the first.
        monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", KEY)
        monkeypatch.setenv("CLAUDE_CODE_MAX_RETRIES", "0")
        monkeypatch.setenv("CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC", "1")
    elif name == "codex":
        codex_home.mkdir(parents=True, exist_ok=True)
        (codex_home / "config.toml").write_text(
            f'model = "{MODEL}"\n'
            'model_provider = "smoke"\n'
            "[model_providers.smoke]\n"
            'name = "smoke"\n'
            f'base_url = "{fake_endpoint.url}/v1"\n'
            'wire_api = "responses"\n'
            'env_key = "SMOKE_API_KEY"\n'
        )
        monkeypatch.setenv("SMOKE_API_KEY", KEY)
        # The user's own Codex logged in, as Codex writes its login file: its agents share it
        # (their model, the endpoint's, takes the key of its env_key).
        codex_login(codex_home, KEY)
    else:
        folder = home / ".config" / name
        folder.mkdir()
        (folder / f"{name}.json").write_text(json.dumps(_openai_compatible(fake_endpoint)))
        if name == "opencode":
            # OpenCode installs @opencode-ai/plugin into this folder at its first start with a
            # plugin, and in a fresh home that takes it about a minute of CPU, three tests at
            # once on a runner: past the 45 s of "no sign" (LAD-343). Plain npm's folder, all
            # three files, makes the start take seconds.
            package = request.getfixturevalue("opencode_plugin_package")
            for part in ["package.json", "package-lock.json"]:
                shutil.copy(package / part, folder / part)
            shutil.copytree(package / "node_modules", folder / "node_modules", symlinks=True)
        provider = with_model(CLASSES[name], f"smoke/{MODEL}")
        monkeypatch.setitem(providers._PROVIDERS, name, provider)
    return name


def codex_login(codex_home, key: str) -> None:
    """`codex login --with-api-key` into `codex_home`'s login file (the key on stdin, which
    must not be a terminal)."""
    subprocess.run(
        ["codex", "login", "--with-api-key", "-c", 'cli_auth_credentials_store="file"'],
        input=key,
        env={**os.environ, "CODEX_HOME": str(codex_home)},
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )


@pytest.fixture
def smoke_repo(smoke_provider, tmp_path):
    return init_repo(tmp_path / "My Repo")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    real_clis.keep_evidence(item, outcome.get_result())
