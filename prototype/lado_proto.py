"""PROTOTYPE (LAD-339): `lado` with the integration tests' fake agents registered, for the
server, `lado start` and the session loop (their own processes run this file too).

Importing it switches off the GitHub login's takeover (lado.github_takeover) in this
process, as tests/conftest.py does for tests: a trial LADO_HOME never gets the human's
GitHub login. run.sh also unsets GH_TOKEN and its kin and points GH_CONFIG_DIR at an empty
folder, so a `gh` started anyway finds no login."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1] / "tests" / "integration"))
sys.path.insert(0, str(HERE.parents[1] / "tests"))

import fake_provider  # noqa: E402

from lado import cli, github_takeover, providers  # noqa: E402

github_takeover.run = lambda layers=None, make=True: None
github_takeover.gh_token = lambda env: None


def lado_command(*args: str) -> list[str]:
    return [sys.executable, str(HERE), *args]


if __name__ == "__main__":
    fake_provider.register(providers._PROVIDERS)
    providers.lado_command = lado_command
    sys.exit(cli.main())
