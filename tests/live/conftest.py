"""Live end-to-end tests: real agent CLIs and real models, short scenarios per provider.

Run them with `make test-live` (`PROVIDER=codex|opencode|kilo|claude`), `make test-live-local`
(scripts/live_run.py), or in CI by live.yml. They never run by default. The endpoint, its key
(or Claude Code's subscription token) and the models come from the environment every LADO
process of the test inherits, each provider set up by its entry in `live_models.SETUPS`;
without them the tests skip and name what to set (docs/testing.md, "Live tests"). After each
test no file of its homes may hold the key or the token (`no_secret_left`).

Claude Code asks whether to trust a new workspace and keeps the answer in its config, here the
test's own (tests/conftest.py's claude_config); no option skips that, so LADO records the
trust of the session's repo there before it starts a Claude agent. If Claude Code asks all
the same, the test fails (see real_clis.answer_dialogs).

A failed test keeps its evidence in a folder under EVIDENCE, named in the failure report.
"""

import os
import shutil

import live_models
import pytest
import real_clis
from agent_helpers import init_repo
from real_clis import (  # noqa: F401 (fixtures, names)
    CLASSES,
    EVIDENCE,
    held_locks,
    isolated,
    opencode_plugin_package,
    server_mode,
)

# The test model of each provider.
MODELS = {p: live_models.endpoint_model(p) for p in live_models.SETUPS}


@pytest.fixture
def evidence_secrets() -> tuple[str, ...]:
    """The endpoint's key and the token, redacted in what `isolated` keeps."""
    return live_models.secrets()


@pytest.fixture(params=sorted(live_models.SETUPS))
def live_provider(request, monkeypatch, codex_home, tmp_path) -> str:
    """The name of a provider whose CLI is installed, set up on the endpoint (Claude Code: or
    its subscription token) with its test model, and with no credential of the machine: the
    setup reads what its CLI needs first, then every other is removed
    (real_clis.clear_credentials)."""
    name = request.param
    if shutil.which(CLASSES[name].command) is None:
        pytest.skip(f"{CLASSES[name].command} not installed")
    if reason := live_models.endpoint_problem(name):
        pytest.skip(reason)
    folder = codex_home if name == "codex" else tmp_path
    folder.mkdir(parents=True, exist_ok=True)
    variables = live_models.SETUPS[name](MODELS[name], folder)
    real_clis.clear_credentials(monkeypatch)
    for variable, value in variables.items():
        monkeypatch.setenv(variable, value)
    # A home of the test's own, as the smoke's: no CLI reads the user's login or config (Kilo's
    # auth.json is in its data folder) or writes its logs and databases there. Kilo's and
    # OpenCode's TUI takes the model an agent used last (<state>/<cli>/model.json) over the
    # config's (Kilo 7.8.8: the user's kilo-auto/free won); they record the model they use in
    # the test's state (test_live.check_models).
    home = real_clis.own_home(monkeypatch, tmp_path / "home")
    if name == "opencode":
        # OpenCode installs @opencode-ai/plugin into its config folder at its first start with
        # a plugin, in a fresh home for about a minute: past the test's wait for an idle
        # supervisor (LAD-346). The smoke's package, given ahead, makes the start take seconds.
        folder = home / ".config" / "opencode"
        folder.mkdir()
        package = request.getfixturevalue("opencode_plugin_package")
        real_clis.give_plugin_package(package, folder)
    return name


@pytest.fixture
def live_model(live_provider) -> str:
    """The test model of the provider, as its CLI gets it."""
    return MODELS[live_provider]


@pytest.fixture
def declared_vision(live_provider) -> None:
    """Skip, before any image is sent, a model that does not declare image input: whether it
    does is LADO_LIVE_IMAGE's to say."""
    declared = os.environ.get("LADO_LIVE_IMAGE")
    if declared is None:
        pytest.skip(
            f"whether {MODELS[live_provider]} takes images is unknown: set LADO_LIVE_IMAGE=1 or 0"
        )
    if declared != "1":
        pytest.skip(f"{MODELS[live_provider]} takes no images (LADO_LIVE_IMAGE={declared})")


@pytest.fixture
def live_repo(live_provider, tmp_path):
    return init_repo(tmp_path / "My Repo")


@pytest.fixture(autouse=True)
def no_secret_left(isolated, lado_home, tmp_path):  # noqa: F811 (after isolated: torn down before it)
    """After each live test, before `isolated`'s teardown removes its home: neither the
    endpoint's key nor the subscription token is in a file of LADO's home, the test's Claude
    config, Codex home, or its folder (the repos, and its CLIs' home with their logs and
    databases)."""
    secrets = live_models.secrets()
    yield
    folders = [lado_home, tmp_path]
    folders += [os.environ.get(v) for v in ("CLAUDE_CONFIG_DIR", "CODEX_HOME")]
    real_clis.check_no_secret(folders, secrets)


TOKEN_LINES = (": no agent token: ", ": agent token refused: ")


@pytest.fixture(autouse=True)
def every_hook_had_its_token(isolated, lado_home):  # noqa: F811 (after isolated, as above)
    """After each live test: every hook and `lado mcp` of its agents ran with the agent's
    token (lado.agent_token). A CLI that stops passing LADO's variables on would otherwise
    pass as an agent of an earlier LADO, which is accepted."""
    yield
    log = lado_home / "hooks.log"
    lines = log.read_text(errors="replace").splitlines() if log.exists() else []
    found = [line.partition(":")[0] for line in lines if any(t in line for t in TOKEN_LINES)]
    assert not found, f"hooks or lado mcp without their agent's token: {sorted(set(found))}"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    real_clis.keep_evidence(item, outcome.get_result(), live_models.secrets())
