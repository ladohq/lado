"""PROTOTYPE (LAD-339): `lado` with the integration tests' fake agents registered, for the
server, `lado start` and the session loop (their own processes run this file too)."""

import sys
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1] / "tests" / "integration"))
sys.path.insert(0, str(HERE.parents[1] / "tests"))

import fake_provider  # noqa: E402

from lado import cli, providers  # noqa: E402


def lado_command(*args: str) -> list[str]:
    return [sys.executable, str(HERE), *args]


if __name__ == "__main__":
    fake_provider.register(providers._PROVIDERS)
    providers.lado_command = lado_command
    sys.exit(cli.main())
